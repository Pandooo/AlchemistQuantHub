"""统一文件系统扫描器 — 按 entity_type 扫描文件系统, 写入 entity 表."""

from __future__ import annotations

import ast
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from quant_core.runtime.paths import factor_code_root, factor_result_root, strategy_code_root
from quant_core.state_index.db import ensure_db, get_session, rel_to_project
from quant_core.state_index.models import (
    CacheSnapshot, Entity, EntityArtifact, EntityDependency,
)
from quant_core.state_index.type_registry import get_type, instantiate_artifacts, list_types

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_NOW = lambda: datetime.now(timezone.utc).isoformat()


# ── public API ─────────────────────────────────────────────────────────────


def scan_all(*, full: bool = False) -> dict[str, int]:
    """全量扫描所有实体类型. 返回 {type: upsert_count}."""
    ensure_db()
    results: dict[str, int] = {}
    scanners = {
        "factor_standard": scan_factor_standard,
        "factor_research": scan_factor_research,
        "strategy_standard": scan_strategy_standard,
        "strategy_research": scan_strategy_research,
        "matrix": scan_matrix,
        "raw_dataset": scan_raw,
    }
    for type_name in list_types():
        fn = scanners.get(type_name, _scan_stub)
        try:
            count = fn()
            results[type_name] = count
        except Exception:
            logger.exception("scan %s failed", type_name)
            results[type_name] = -1

    # cache scan
    try:
        results["cache"] = scan_cache()
    except Exception:
        logger.exception("scan_cache failed")
        results["cache"] = -1

    # research evolution ledgers (研究试验记录, 只读文件 → 汇总表)
    try:
        results["research_evolution"] = scan_research_evolution()
    except Exception:
        logger.exception("scan_research_evolution failed")
        results["research_evolution"] = -1

    # rebuild path index
    try:
        from quant_core.state_index.path_index import rebuild_path_index
        rebuild_path_index()
    except Exception:
        logger.exception("rebuild_path_index failed")

    # drift detection
    try:
        from quant_core.state_index.drift import detect_all
        drift_events = detect_all()
        results["drift_new"] = len(drift_events)
    except Exception:
        logger.exception("drift detection failed")
        results["drift_new"] = -1

    return results


def scan_entity(entity_code: str) -> None:
    """扫描单个实体, 更新其在 SQLite 中的记录."""
    ensure_db()
    session = get_session()
    try:
        row = session.query(Entity).filter_by(entity_code=entity_code).first()
        if row and row.source_path:
            code_path = _PROJECT_ROOT / row.source_path / "factor.py"
            if code_path.exists():
                meta = _extract_factor_meta(code_path)
                _upsert_factor_entity(session, row.entity_type, meta, code_path)
                session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# ── factor_standard scanner ────────────────────────────────────────────────


def _build_research_path_map() -> dict[str, str]:
    """Scan factor/<project>/**/factor.py → {FACTOR_CODE: 'factor/<project>'}.

    class 形态读类体 factor_code 字面量; function 形态读 @factor_def keyword。
    """
    from quant_core.factor import ast_decorator  # 延迟导入 (helper 本身纯 stdlib)

    research_root = _PROJECT_ROOT / "factor"
    mapping: dict[str, str] = {}
    if not research_root.exists():
        return mapping
    for proj_dir in sorted(research_root.iterdir()):
        if not proj_dir.is_dir() or proj_dir.name.startswith((".", "_")):
            continue
        rel = rel_to_project(proj_dir)
        for fp in proj_dir.rglob("factor.py"):
            if "rounds" in fp.parts or "cloud_deploy" in fp.parts:
                continue
            try:
                src = fp.read_text(encoding="utf-8")
                tree = ast.parse(src)
            except Exception:
                continue
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    for stmt in node.body:
                        if (isinstance(stmt, ast.Assign)
                                and len(stmt.targets) == 1
                                and isinstance(stmt.targets[0], ast.Name)
                                and stmt.targets[0].id == "factor_code"):
                            val = _eval_literal(stmt.value)
                            if isinstance(val, str) and val:
                                mapping[val] = rel
                    continue
                # function 形态: @factor_def(factor_code="...", ...)
                call = ast_decorator.find_factor_def_call(node)
                if call is not None:
                    val = ast_decorator.find_factor_code(call)
                    if val:
                        mapping[val] = rel
    return mapping


def scan_factor_standard() -> int:
    """扫描 {paths.factor.code} 下所有 factor.py, 写入 entity + entity_artifact + entity_dependency."""
    standard_root = factor_code_root()
    if not standard_root.exists():
        return 0

    research_map = _build_research_path_map()

    session = get_session()
    count = 0
    try:
        for factor_py in _iter_active_standard_factor_files(standard_root):
            try:
                meta = _extract_factor_meta(factor_py)
                if not meta.get("factor_code"):
                    continue
                fc = meta["factor_code"]
                if fc in research_map:
                    meta["_research_path"] = research_map[fc]
                _upsert_factor_entity(session, "factor_standard", meta, factor_py)
                count += 1
            except Exception:
                logger.exception("scan factor %s failed", factor_py)

        # prune entities whose files no longer exist
        _prune_missing(session, "factor_standard", standard_root)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    return count


def _iter_active_standard_factor_files(standard_root: Path) -> list[Path]:
    """Return only the active standard factor.py per factor directory.

    standard code 域 keeps historical vN directories. StateIndex is an execution
    registry, so scanning every historical version can let an older vN overwrite
    the active package depending on filesystem traversal order. Prefer the
    latest symlink; if absent, use the highest numeric vN directory.

    Layout since 2026-09-18 is flat: ``{paths.factor.code}/<factor_code>/v{N}/``
    (the barra category level was removed).
    """
    files: list[Path] = []
    for factor_dir in sorted(p for p in standard_root.iterdir() if p.is_dir()):
        if factor_dir.name.startswith("_"):
            continue
        active_dir: Path | None = None
        latest = factor_dir / "latest"
        if latest.exists() or latest.is_symlink():
            try:
                active_dir = latest.resolve()
            except OSError:
                active_dir = None
        if active_dir is None:
            versions = []
            for child in factor_dir.iterdir():
                if not child.is_dir() or not child.name.startswith("v"):
                    continue
                try:
                    versions.append((int(child.name[1:]), child))
                except ValueError:
                    continue
            if versions:
                active_dir = sorted(versions)[-1][1]
        if active_dir is None:
            continue
        factor_py = active_dir / "factor.py"
        if factor_py.exists():
            files.append(factor_py)
    return files


def _extract_factor_meta(factor_py: Path) -> dict[str, Any]:
    """从 factor.py 用 AST 提取元数据 + dependencies (class / function 双形态)."""
    return _extract_factor_meta_from_source(factor_py.read_text(encoding="utf-8"))


def _extract_factor_meta_from_source(src: str) -> dict[str, Any]:
    """source 级双形态元数据提取 (validators 的 AST/runtime 对拍也复用本口径).

    class 形态读 ``class Factor(BaseFactor)`` 类体字面量;
    function 形态读 ``@factor_def(...)`` 装饰器 keyword 字面量 (共享 helper
    quant_core.factor.ast_decorator 统一识别)。meta["_form"] 记录形态。
    """
    from quant_core.factor import ast_decorator  # 延迟导入 (helper 本身纯 stdlib)

    meta: dict[str, Any] = {}
    deps: list[dict] = []

    try:
        tree = ast.parse(src)
    except SyntaxError:
        return meta

    # collect module-level constants (e.g. MAT = "ricequant_cn_eq_...")
    module_consts: dict[str, Any] = {}
    module_dependency_consts: dict[str, list[dict]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            t = node.targets[0]
            if isinstance(t, ast.Name):
                val = _eval_literal(node.value)
                if val is not None:
                    module_consts[t.id] = val
                parsed_deps = _parse_dependencies_ast(node.value, module_consts)
                if parsed_deps:
                    module_dependency_consts[t.id] = parsed_deps

    def _parse_deps_expr(expr: ast.expr) -> list[dict]:
        if isinstance(expr, ast.Name) and expr.id in module_dependency_consts:
            return module_dependency_consts[expr.id]
        return _parse_dependencies_ast(expr, module_consts)

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if not ast_decorator.is_factor_class(node):
                continue
            for stmt in node.body:
                if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                    target = stmt.targets[0]
                    if isinstance(target, ast.Name):
                        name = target.id
                        value = _eval_literal(stmt.value)
                        if name == "dependencies":
                            deps = _parse_deps_expr(stmt.value)
                        elif value is not None:
                            meta[name] = value
            meta["_form"] = "class"
            continue

        # function 形态: @factor_def(factor_code="...", dependencies=(...), ...)
        call = ast_decorator.find_factor_def_call(node)
        if call is None:
            continue
        for name, expr in ast_decorator.factor_def_keywords(call).items():
            if name == "dependencies":
                deps = _parse_deps_expr(expr)
                continue
            value = _eval_literal(expr)
            if value is None and isinstance(expr, ast.Name):
                value = module_consts.get(expr.id)
            if value is not None:
                meta[name] = value
        # 与 functional.factor_def 的 runtime 默认对齐: factor_name/description 缺省回填
        if not meta.get("factor_name"):
            meta["factor_name"] = node.name
        if not meta.get("description"):
            doc_line = ast_decorator.first_docstring_line(node)
            if doc_line:
                meta["description"] = doc_line
        meta["_form"] = "function"

    meta["_dependencies"] = deps
    return meta


def _eval_literal(node: ast.expr) -> Any:
    """安全提取 AST 字面量值."""
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError):
        return None


def _parse_dependencies_ast(node: ast.expr, module_consts: dict | None = None) -> list[dict]:
    """从 AST 解析 dependencies tuple 中的 Dependency(...)."""
    deps = []
    items = []
    if isinstance(node, ast.Tuple):
        items = node.elts
    elif isinstance(node, ast.List):
        items = node.elts

    for item in items:
        if isinstance(item, ast.Call):
            dep = _parse_single_dependency(item, module_consts or {})
            if dep:
                deps.append(dep)
    return deps


def _parse_single_dependency(call: ast.Call, module_consts: dict) -> dict | None:
    """解析单个 Dependency(...) 调用."""
    dep: dict[str, Any] = {}
    if call.args:
        val = _eval_literal(call.args[0])
        if val is None and isinstance(call.args[0], ast.Name):
            val = module_consts.get(call.args[0].id)
        if val:
            dep["field"] = val
    for kw in call.keywords:
        if kw.arg:
            val = _eval_literal(kw.value)
            if val is None and isinstance(kw.value, ast.Name):
                val = module_consts.get(kw.value.id)
            if val is not None:
                dep[kw.arg] = val
    if "field" not in dep:
        return None
    return dep


def _upsert_factor_entity(
    session: Session,
    entity_type: str,
    meta: dict[str, Any],
    factor_py: Path,
) -> Entity:
    """Upsert entity + artifacts + dependencies."""
    code = meta.get("factor_code", "")
    now = _NOW()
    stat = factor_py.stat()

    # relative source_path (directory, not file)
    rel_dir = rel_to_project(factor_py.parent)

    # upsert entity
    entity = session.query(Entity).filter_by(
        entity_type=entity_type, entity_code=code,
    ).first()

    if entity is None:
        entity = Entity(
            entity_type=entity_type,
            entity_code=code,
            registered_at=now,
            scanned_at=now,
        )
        session.add(entity)

    # update fields from factor.py class attributes
    entity.display_name = meta.get("factor_name", "")
    entity.category = meta.get("category", "")
    entity.version = meta.get("version", "")
    entity.source_path = rel_dir
    entity.author = meta.get("author", "")
    entity.origin = meta.get("origin", "matrix_derived")
    entity.form = meta.get("_form", "class")
    if "audit_status" in meta:
        entity.audit_status = meta.get("audit_status")
    if "validation_status" in meta:
        entity.validation_status = meta.get("validation_status")
    if "model_artifacts" in meta and isinstance(meta.get("model_artifacts"), dict):
        entity.model_artifacts = json.dumps(meta["model_artifacts"], ensure_ascii=False)
        entity.has_model_artifacts = 1
    if "model_update_policy" in meta and isinstance(meta.get("model_update_policy"), dict):
        entity.model_update_policy = json.dumps(meta["model_update_policy"], ensure_ascii=False)
        entity.has_model_update_policy = 1
    entity.schedule = meta.get("schedule", "0 21 * * *")
    entity.incremental_ready = 1 if meta.get("incremental_ready", True) else 0
    if "_research_path" in meta:
        entity.research_path = meta["_research_path"]
    indicators = meta.get("indicators")
    if indicators:
        entity.indicators = json.dumps(list(indicators), ensure_ascii=False)
    else:
        entity.indicators = json.dumps(["score", "ic", "groups"])
    entity.code_file_mtime = stat.st_mtime
    entity.scanned_at = now

    session.flush()  # get entity.id

    # rebuild artifacts
    session.query(EntityArtifact).filter_by(entity_id=entity.id).delete()

    # code source artifact
    code_rel = rel_to_project(factor_py)
    session.add(EntityArtifact(
        entity_id=entity.id,
        artifact_type="code_source",
        path_pattern=code_rel,
        file_mtime=stat.st_mtime,
        file_exists=1,
        scanned_at=now,
    ))

    # type-defined artifacts
    category = meta.get("category", "")
    name_lower = code.lower()
    try:
        arts = instantiate_artifacts(
            entity_type, category=category, name=name_lower,
            version=factor_py.parent.name,  # v1, v2, ...
        )
        for art_type, art_path in arts.items():
            full_path = _PROJECT_ROOT / art_path
            exists = full_path.exists()
            mtime = full_path.stat().st_mtime if exists else None
            session.add(EntityArtifact(
                entity_id=entity.id,
                artifact_type=art_type,
                path_pattern=art_path,
                file_mtime=mtime,
                file_exists=1 if exists else 0,
                scanned_at=now,
            ))
    except Exception:
        pass

    # rebuild dependencies
    session.query(EntityDependency).filter_by(entity_id=entity.id).delete()
    seen_deps: set[tuple[str, str]] = set()
    for dep in meta.get("_dependencies", []):
        field = str(dep.get("field", ""))
        dep_type = _standard_dependency_type(field)
        seen_deps.add((dep_type, field))
        session.add(EntityDependency(
            entity_id=entity.id,
            dep_type=dep_type,
            dep_code=field,
            window=dep.get("window"),
            pit_anchor=dep.get("pit_anchor"),
            as_industry_dummy=1 if dep.get("as_industry_dummy") else 0,
            sparse_ffill=1 if dep.get("sparse_ffill") else 0,
            intraday_1min=1 if dep.get("intraday_1min") else 0,
        ))
    for upstream in meta.get("upstream_factor_codes") or []:
        dep_code = str(upstream).upper()
        key = ("factor", dep_code)
        if dep_code and key not in seen_deps:
            session.add(EntityDependency(
                entity_id=entity.id,
                dep_type="factor",
                dep_code=dep_code,
            ))
            seen_deps.add(key)

    return entity


def _standard_dependency_type(field: str) -> str:
    """Classify standard factor dependencies for DAG scheduling.

    Matrix unique names are lowercase snake-case in AQH. Standard factor codes
    are uppercase codes (e.g. RNN_DAY_UNI).  The scanner cannot import each
    factor at query time, so this lightweight convention keeps composite
    factors connected without a MANIFEST/catalog side channel.
    """
    if str(field).startswith("temp_"):
        return "matrix"
    if field and field == field.upper() and any(ch.isalpha() for ch in field):
        return "factor"
    return "matrix"


def _prune_missing(session: Session, entity_type: str, root: Path) -> int:
    """删除 entity 表中文件已不存在的记录."""
    pruned = 0
    entities = session.query(Entity).filter_by(entity_type=entity_type).all()
    for ent in entities:
        if ent.source_path:
            code_file = _PROJECT_ROOT / ent.source_path / "factor.py"
            if not code_file.exists():
                session.delete(ent)
                pruned += 1
    return pruned


# ── cache scanner ──────────────────────────────────────────────────────────


def scan_cache() -> int:
    """扫描 {paths.factor.result} 下的结果状态, 更新 entity 运行时字段 + cache_snapshot."""
    cache_root = factor_result_root()
    if not cache_root.exists():
        return 0

    session = get_session()
    count = 0
    now = _NOW()

    try:
        for factor_dir in cache_root.iterdir():
            if not factor_dir.is_dir() or factor_dir.name == "research":
                continue  # research/ 是探索期临时结果保留字, 不属于 standard 实体
            try:
                _scan_single_cache(session, factor_dir, now)
                count += 1
            except Exception:
                logger.exception("scan cache %s failed", factor_dir)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    return count


def _scan_single_cache(session: Session, factor_dir: Path, now: str) -> None:
    """扫描单个因子的 cache 目录, 更新 entity 运行时状态 + cache_snapshot."""
    # try to find matching entity by directory structure
    # result path: {paths.factor.result}/<factor_code>/
    parts = factor_dir.relative_to(factor_result_root()).parts
    if not parts:
        return

    factor_name = parts[-1].upper()

    # find entity by code (try uppercase name)
    entity = session.query(Entity).filter(
        Entity.entity_type == "factor_standard",
        Entity.entity_code == factor_name,
    ).first()

    # fall back to a case-insensitive directory-name match
    if entity is None:
        entities = session.query(Entity).filter_by(entity_type="factor_standard").all()
        for e in entities:
            if e.entity_code and e.entity_code.lower() == parts[-1]:
                entity = e
                break

    if entity is None:
        return

    # scan parquet indicators
    session.query(CacheSnapshot).filter_by(entity_id=entity.id).delete()

    today = datetime.now().strftime("%Y-%m-%d")
    for parquet_file in factor_dir.glob("*.parquet"):
        indicator = parquet_file.stem  # score, ic, groups
        stat = parquet_file.stat()

        # compute gap_days from entity.last_date
        gap = None
        if entity.last_date:
            try:
                ld = str(entity.last_date).split(" ")[0]
                from datetime import date
                last = date.fromisoformat(ld)
                gap = (date.fromisoformat(today) - last).days
            except (ValueError, TypeError):
                pass

        session.add(CacheSnapshot(
            entity_id=entity.id,
            indicator=indicator,
            file_size_bytes=stat.st_size,
            file_mtime=stat.st_mtime,
            gap_days=gap,
            scanned_at=now,
        ))

    entity.scanned_at = now


# ── factor_research scanner ───────────────────────────────────────────────


def scan_factor_research() -> int:
    """扫描 factor/<name>/manifest.json (已去掉 <author> 层)."""
    from quant_core.runtime.paths import current_user

    root = _PROJECT_ROOT / "factor"
    if not root.exists():
        return 0

    default_author = current_user() or "panyue"
    session = get_session()
    count = 0
    seen_codes: set[str] = set()
    now = _NOW()
    try:
        for manifest in root.rglob("manifest.json"):
            parts = manifest.relative_to(root).parts
            # 标准路径: <name>/manifest.json (len == 2); 忽略 rounds/cloud_deploy 子目录内的 manifest.json
            if len(parts) != 2:
                continue
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                code = data.get("factor_code", "")
                if not code:
                    continue
                seen_codes.add(code)
                rel_dir = rel_to_project(manifest.parent)
                entity = session.query(Entity).filter_by(
                    entity_type="factor_research", entity_code=code,
                ).first()
                if entity is None:
                    entity = Entity(
                        entity_type="factor_research",
                        entity_code=code,
                        registered_at=now,
                        scanned_at=now,
                    )
                    session.add(entity)
                entity.display_name = data.get("factor_name", "")
                entity.author = data.get("author") or data.get("user") or default_author
                entity.source_path = rel_dir
                entity.origin = "research"
                pm = data.get("pipeline_method")
                if pm:
                    entity.pipeline_method = json.dumps(pm, ensure_ascii=False)
                entity.spec_version = data.get("spec_version")
                entity.scanned_at = now
                count += 1
            except Exception:
                logger.exception("scan factor research %s failed", manifest)

        # 清理文件系统已不存在的孤儿 factor_research 实体
        for stale in session.query(Entity).filter_by(entity_type="factor_research").all():
            if stale.entity_code not in seen_codes:
                session.delete(stale)

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return count


# ── strategy_standard scanner ─────────────────────────────────────────────


def _extract_strategy_meta(strategy_py: Path) -> dict[str, Any]:
    """从 strategy.py 用 AST 提取类属性 + matrix 依赖 (模块级字符串常量)."""
    src = strategy_py.read_text(encoding="utf-8")
    meta: dict[str, Any] = {}
    matrix_deps: list[str] = []

    try:
        tree = ast.parse(src)
    except SyntaxError:
        return meta

    module_consts: dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            t = node.targets[0]
            if isinstance(t, ast.Name):
                val = _eval_literal(node.value)
                if val is not None:
                    module_consts[t.id] = val
                    if isinstance(val, str) and val.count("_") >= 3:
                        matrix_deps.append(val)

    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        is_strategy = node.name == "Strategy" or any(
            (isinstance(b, ast.Name) and b.id in ("StrategyBase", "BaseStrategy"))
            or (isinstance(b, ast.Attribute) and b.attr in ("StrategyBase", "BaseStrategy"))
            for b in node.bases
        )
        if not is_strategy:
            continue
        for stmt in node.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                target = stmt.targets[0]
                if isinstance(target, ast.Name):
                    val = _eval_literal(stmt.value)
                    if val is not None:
                        meta[target.id] = val

    meta["_matrix_deps"] = matrix_deps
    return meta


def scan_strategy_standard() -> int:
    """扫描 {paths.strategy.code}/<cat>/<name>/v<N>/strategy.py 类属性."""
    root = strategy_code_root()
    if not root.exists():
        return 0

    session = get_session()
    count = 0
    now = _NOW()
    try:
        for strategy_py in root.rglob("strategy.py"):
            parts = strategy_py.relative_to(root).parts
            if len(parts) < 4:
                continue
            try:
                meta = _extract_strategy_meta(strategy_py)
                code = meta.get("strategy_code", "")
                if not code:
                    continue
                rel_dir = rel_to_project(strategy_py.parent)
                stat = strategy_py.stat()

                entity = session.query(Entity).filter_by(
                    entity_type="strategy_standard", entity_code=code,
                ).first()
                if entity is None:
                    entity = Entity(
                        entity_type="strategy_standard",
                        entity_code=code,
                        registered_at=now,
                        scanned_at=now,
                    )
                    session.add(entity)

                entity.display_name = meta.get("strategy_name", "")
                entity.category = meta.get("category", parts[0])
                entity.version = meta.get("version", parts[-2])
                entity.source_path = rel_dir
                entity.author = meta.get("author", "")
                entity.origin = meta.get("origin", "")
                entity.engine = "rqalpha"
                entity.code_file_mtime = stat.st_mtime
                entity.scanned_at = now

                # tags.yaml 补充字段
                tags_path = strategy_py.parent / "tags.yaml"
                if tags_path.exists():
                    try:
                        import yaml
                        tags = yaml.safe_load(tags_path.read_text(encoding="utf-8")) or {}
                        entity.source_report = tags.get("source", "")
                    except Exception:
                        pass

                # matrix 依赖: 从模块级字符串常量提取
                session.flush()
                session.query(EntityDependency).filter_by(entity_id=entity.id).delete()
                for dep_name in meta.get("_matrix_deps", []):
                    session.add(EntityDependency(
                        entity_id=entity.id,
                        dep_type="matrix",
                        dep_code=dep_name,
                    ))

                count += 1
            except Exception:
                logger.exception("scan strategy standard %s failed", strategy_py)

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return count


# ── strategy_research scanner ─────────────────────────────────────────────


def scan_strategy_research() -> int:
    """扫描 strategy/<cat>/<name>/manifest.json (已去掉 <author> 层, 保留 <cat>)."""
    from quant_core.runtime.paths import current_user

    root = _PROJECT_ROOT / "strategy"
    if not root.exists():
        return 0

    default_author = current_user() or "panyue"
    session = get_session()
    count = 0
    seen_codes: set[str] = set()
    now = _NOW()
    try:
        for manifest in root.rglob("manifest.json"):
            parts = manifest.relative_to(root).parts
            # 标准路径: <cat>/<name>/manifest.json (len == 3)
            if len(parts) != 3:
                continue
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                code = data.get("strategy_code", "")
                if not code:
                    continue
                seen_codes.add(code)
                rel_dir = rel_to_project(manifest.parent)
                entity = session.query(Entity).filter_by(
                    entity_type="strategy_research", entity_code=code,
                ).first()
                if entity is None:
                    entity = Entity(
                        entity_type="strategy_research",
                        entity_code=code,
                        registered_at=now,
                        scanned_at=now,
                    )
                    session.add(entity)
                entity.display_name = data.get("strategy_name", "")
                entity.author = data.get("author") or data.get("user") or default_author
                entity.category = data.get("category") or parts[0]
                entity.source_path = rel_dir
                entity.origin = "research"
                pm = data.get("pipeline_method")
                if pm:
                    entity.pipeline_method = json.dumps(pm, ensure_ascii=False)
                entity.scanned_at = now
                count += 1
            except Exception:
                logger.exception("scan strategy research %s failed", manifest)

        # 清理文件系统已不存在的孤儿 strategy_research 实体
        for stale in session.query(Entity).filter_by(entity_type="strategy_research").all():
            if stale.entity_code not in seen_codes:
                session.delete(stale)

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return count


# ── matrix scanner ────────────────────────────────────────────────────────


def scan_research_evolution() -> int:
    """扫描各研究目录的试验记录 EVOLUTION.jsonl → research_ledger / research_node.

    事实源是文件 (quant_core.evolution), 本表可随时重建; 文件消失的研究从表里删除。
    单个研究记录损坏只跳过该研究并记日志, 不影响其他研究。
    """
    from quant_core.evolution import analyze, board_payload, discover_ledgers, load_ledger, read_manifest
    from quant_core.evolution.analysis import project_summary
    from quant_core.state_index.models import ResearchLedger, ResearchNode

    ensure_db()
    session = get_session()
    now = _NOW()
    count = 0
    seen: set[str] = set()
    try:
        for project_dir in discover_ledgers(_PROJECT_ROOT):
            rel = rel_to_project(project_dir)
            try:
                state = load_ledger(project_dir)
                an = analyze(state, project_dir)
                manifest = read_manifest(project_dir)
                summ = project_summary(state, an, manifest)
                board = board_payload(state, an, manifest)
            except Exception:
                logger.exception("scan research evolution %s failed", rel)
                seen.add(rel)  # 损坏时保留旧快照, 不当作文件消失
                continue
            seen.add(rel)
            row = session.query(ResearchLedger).filter_by(project_path=rel).first()
            if row is None:
                row = ResearchLedger(project_path=rel, scanned_at=now)
                session.add(row)
            for key in ("domain", "author", "name", "entity_code", "display_name", "node_count",
                        "open_count", "mainline_head", "goal_changes", "hint_count", "last_event_at"):
                setattr(row, key, summ.get(key))
            row.state_json = json.dumps(state.to_dict(), ensure_ascii=False)
            row.board_json = json.dumps(board, ensure_ascii=False)
            ledger_file = project_dir / "EVOLUTION.jsonl"
            row.file_mtime = ledger_file.stat().st_mtime if ledger_file.exists() else None
            row.scanned_at = now

            session.query(ResearchNode).filter_by(project_path=rel).delete()
            for nid, nd in state.nodes.items():
                meta = an["nodes"][nid]
                payload = {k: v for k, v in nd.items() if k != "history"}
                payload.update({f"_{k}": v for k, v in meta.items()})
                session.add(ResearchNode(
                    project_path=rel, node_id=nid, title=nd.get("title"), kind=nd.get("kind"),
                    status=nd.get("status"), verdict=nd.get("verdict"),
                    parents_json=json.dumps(nd.get("parents") or [], ensure_ascii=False),
                    caliber=nd.get("caliber"), batch=nd.get("batch"),
                    decided_by=nd.get("decided_by"), node_date=nd.get("date"),
                    depth=meta["depth"], on_mainline=int(bool(meta["on_mainline"])),
                    hint_count=len(meta["hints"]), conclusion=nd.get("conclusion"),
                    payload_json=json.dumps(payload, ensure_ascii=False), scanned_at=now,
                ))
            count += 1
        for row in session.query(ResearchLedger).all():
            if row.project_path not in seen:
                session.query(ResearchNode).filter_by(project_path=row.project_path).delete()
                session.delete(row)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return count


def scan_matrix(root: Path | None = None) -> int:
    """扫描 .data/matrix parquet, 注册 matrix 实体."""
    project_root = Path(root).resolve() if root is not None else _PROJECT_ROOT
    matrix_root = project_root / ".data" / "matrix"
    if not matrix_root.exists():
        return 0

    session = get_session()
    count = 0
    now = _NOW()
    class_paths = _matrix_class_paths(project_root)
    try:
        count += _scan_matrix_root(
            session=session,
            root=matrix_root,
            entity_type="matrix",
            source_prefix=".data/matrix",
            now=now,
            class_paths=class_paths,
        )

        _prune_missing_type(session, "matrix", matrix_root, ".parquet")
        _prune_missing_type(session, "temp_matrix", project_root / ".data" / "temp_matrix", ".parquet")
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return count


def _read_matrix_md_meta(md_path: Path) -> dict[str, Any]:
    """从 matrix .md §1/§2 解析 owner_code / upstream (轻量行扫描; matrix 无类型区分)。"""
    out: dict[str, Any] = {"owner_code": "", "upstream_matrices": []}
    if not md_path.exists():
        return out
    try:
        text = md_path.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001
        return out
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("- owner_code:") and not out["owner_code"]:
            out["owner_code"] = s.split(":", 1)[1].strip()
        elif s.startswith("- 上游 matrix:") and not out["upstream_matrices"]:
            names = s.split(":", 1)[1].strip()
            out["upstream_matrices"] = [n.strip() for n in names.split(",") if n.strip()]
    return out


def _matrix_class_paths(project_root: Path) -> dict[str, str]:
    """best-effort: matrix_name → data/matrix/<source>/*.py 代码路径 (class 事实源关联)。

    data/matrix/ 目录不存在 / 发现出错时返回空 dict (不阻塞 scan)。
    """
    matrix_root = project_root / "data" / "matrix"
    if not matrix_root.exists():
        return {}
    try:
        from quant_core.matrix.matrix_class_registry import MatrixClassRegistry

        reg = MatrixClassRegistry(root=matrix_root).discover(strict=False)
        return {e.matrix_name: rel_to_project(Path(e.path)) for e in reg.list_matrices()}
    except Exception:  # noqa: BLE001
        return {}


def _scan_matrix_root(
    *,
    session: Session,
    root: Path,
    entity_type: str,
    source_prefix: str,
    now: str,
    class_paths: dict[str, str] | None = None,
) -> int:
    if not root.exists():
        return 0
    from quant_core.matrix import store

    class_paths = class_paths or {}
    count = 0

    # 目录式 (新布局): source_path 用目录相对路径, mtime 从日文件聚合 (max)
    records: dict[str, tuple[str, float]] = {}
    for name in store.list_matrices(root):
        data_files = store.list_data_files(store.matrix_dir(root, name))
        mtime = max(f.stat().st_mtime for f in data_files)
        records[name] = (f"{source_prefix}/{name}", mtime)
    # 迁移窗口 legacy 单文件 (目录式优先, 并存时以目录为准)
    for pq in root.glob("*.parquet"):
        records.setdefault(pq.stem, (f"{source_prefix}/{pq.name}", pq.stat().st_mtime))

    for name, (data_pattern, data_mtime) in sorted(records.items()):
        try:
            entity = session.query(Entity).filter_by(
                entity_type=entity_type,
                entity_code=name,
            ).first()
            if entity is None:
                entity = Entity(
                    entity_type=entity_type,
                    entity_code=name,
                    registered_at=now,
                    scanned_at=now,
                )
                session.add(entity)

            entity.display_name = name
            entity.source_path = data_pattern
            entity.code_file_mtime = data_mtime
            entity.scanned_at = now

            # ★ 富化: 解析 .md 拿 owner_code/upstream + 关联 class 代码事实源 (matrix 无类型区分)
            md_path = root / f"{name}.md"
            md_meta = _read_matrix_md_meta(md_path)
            if md_meta.get("owner_code"):
                entity.author = md_meta["owner_code"]
            code_path = class_paths.get(name)
            entity.results_json = json.dumps(
                {
                    "owner_code": md_meta.get("owner_code", ""),
                    "upstream_matrices": md_meta.get("upstream_matrices", []),
                    "code_path": code_path or "",
                },
                ensure_ascii=False,
            )

            session.flush()
            session.query(EntityArtifact).filter_by(
                entity_id=entity.id,
                artifact_type="data",
            ).delete()
            session.add(EntityArtifact(
                entity_id=entity.id,
                artifact_type="data",
                path_pattern=data_pattern,
                file_mtime=data_mtime,
                file_exists=1,
                scanned_at=now,
            ))
            session.query(EntityArtifact).filter_by(
                entity_id=entity.id,
                artifact_type="metadata",
            ).delete()
            session.add(EntityArtifact(
                entity_id=entity.id,
                artifact_type="metadata",
                path_pattern=f"{source_prefix}/{md_path.name}",
                file_mtime=md_path.stat().st_mtime if md_path.exists() else None,
                file_exists=1 if md_path.exists() else 0,
                scanned_at=now,
            ))
            count += 1
        except Exception:
            logger.exception("scan %s %s failed", entity_type, name)
    return count


# ── raw_dataset scanner ──────────────────────────────────────────────────


def scan_raw() -> int:
    """扫描 .data/raw/<source>/<dataset>/ 目录."""
    raw_root = _PROJECT_ROOT / ".data" / "raw"
    if not raw_root.exists():
        return 0

    session = get_session()
    count = 0
    now = _NOW()
    try:
        for source_dir in raw_root.iterdir():
            if not source_dir.is_dir() or source_dir.name.startswith("."):
                continue
            for dataset_dir in source_dir.iterdir():
                # `_` 开头的是运维辅助目录 (如 gild 的 _failures 失败日志), 不是数据集
                if not dataset_dir.is_dir() or dataset_dir.name.startswith((".", "_")):
                    continue
                code = f"{source_dir.name}/{dataset_dir.name}"
                try:
                    entity = session.query(Entity).filter_by(
                        entity_type="raw_dataset", entity_code=code,
                    ).first()
                    if entity is None:
                        entity = Entity(
                            entity_type="raw_dataset",
                            entity_code=code,
                            registered_at=now,
                            scanned_at=now,
                        )
                        session.add(entity)
                    entity.display_name = dataset_dir.name
                    entity.category = source_dir.name
                    entity.source_path = rel_to_project(dataset_dir)
                    entity.scanned_at = now
                    count += 1
                except Exception:
                    logger.exception("scan raw %s failed", dataset_dir)

        # 目录已不存在的 raw 实体要清掉 —— raw 源改结构/改名 (如 gild 从业务宽表
        # 换成原表镜像) 后, 旧 dataset 目录整批消失。不清的话 query.list_entities()
        # 会一直返回这些幽灵条目, 盘点数据可用性时当成"有", 实际路径早就没了。
        pruned = 0
        for ent in session.query(Entity).filter_by(entity_type="raw_dataset").all():
            gone = ent.source_path and not (_PROJECT_ROOT / ent.source_path).exists()
            # 之前扫进来的运维目录也一并退役, 否则改了跳过规则老条目仍留着
            aux = ent.entity_code and ent.entity_code.rsplit("/", 1)[-1].startswith("_")
            if gone or aux:
                session.delete(ent)
                pruned += 1
        if pruned:
            logger.info("raw_dataset 清理已消失的 %d 条", pruned)

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return count


def _prune_missing_type(session, entity_type: str, root: Path, suffix: str) -> int:
    """删除文件已不存在的实体 (matrix 目录式 + 迁移窗口旧单文件双读判断)."""
    from quant_core.matrix import store

    pruned = 0
    entities = session.query(Entity).filter_by(entity_type=entity_type).all()
    for ent in entities:
        if not ent.source_path:
            continue
        full = _PROJECT_ROOT / ent.source_path
        if full.exists():
            continue
        # source_path 记录的布局不存在时, 按 matrix 名做目录式/旧单文件双读兜底,
        # 避免布局迁移瞬间误清仍存在的实体
        name = Path(ent.source_path).name.removesuffix(suffix)
        if store.exists(store.matrix_dir(root, name)) or (root / f"{name}{suffix}").exists():
            continue
        session.delete(ent)
        pruned += 1
    return pruned


# ── stub (fallback) ──────────────────────────────────────────────────────


def _scan_stub() -> int:
    return 0
