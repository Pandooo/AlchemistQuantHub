#!/usr/bin/env python3
""".data/factor/code/<cat>/<name>/v{N}/ 契约校验 (SKILL §8).

入口: 独立调用 (audit) 或 standardize.py 内部 Step 11.

用法:
    .venv/bin/python3 agent/skills/factor/standard/scripts/verify_standard.py \\
        .data/factor/code/value/bp_mrq/v1/

退出码: 0 = PASS; 1 = 任一 FAIL (报告写到 stderr).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[5]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REQUIRED_FILES = ("factor.py",)
VALID_ORIGINS = ("research_replication", "matrix_derived", "self_built", "third_party_score")
VALID_VALIDATION_STATUSES = ("pending", "provisional_pass", "strategy_validated", "accepted_with_residual")
P11_BAN = ("AlchemistAutoQuant", "cyberquant", "from cyberquant", "from alchemist")
RESEARCH_IMPORT_BAN = (
    "from factor.research",
    "import factor.research",
    "from factor.research.",
    # ops/<user> 个人算子必须已由 ops_inline 内联 (P5 standalone)
    "from ops.",
    "import ops.",
)


def factor_cache_root() -> Path:
    """standard 因子结果根 (settings paths.factor.result 派生)."""
    import sys as _sys
    if str(ROOT) not in _sys.path:
        _sys.path.insert(0, str(ROOT))
    from quant_core.runtime.paths import factor_result_root
    return factor_result_root()


def cache_dir_for_registry_entry(entry: dict) -> Path:
    category = entry.get("style") or entry.get("category") or "other"
    name = str(entry.get("factor_code") or entry.get("name") or "").lower()
    return factor_cache_root() / category / name


def _extract_factor_code(std_dir: Path) -> str:
    """从 factor.py AST 提取 factor_code 类属性."""
    import ast
    src = (std_dir / "factor.py").read_text(encoding="utf-8")
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return ""
    from quant_core.factor.ast_decorator import find_factor_code, find_factor_def_call

    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            # function 形态: @factor_def(factor_code="...")
            call = find_factor_def_call(node)
            if call is not None:
                code = find_factor_code(call)
                if code:
                    return code
            continue
        for stmt in node.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                t = stmt.targets[0]
                if isinstance(t, ast.Name) and t.id == "factor_code":
                    try:
                        return ast.literal_eval(stmt.value)
                    except (ValueError, TypeError):
                        pass
    return ""


def check_required_files(std_dir: Path) -> tuple[bool, str]:
    missing = [f for f in REQUIRED_FILES if not (std_dir / f).exists()]
    if missing:
        return False, f"必需文件缺失: {missing}"
    return True, "factor.py 齐"


def check_p11(std_dir: Path) -> tuple[bool, str]:
    factor_py = (std_dir / "factor.py").read_text(encoding="utf-8")
    # ★ P0 铁律: standard 禁止引用 research (standalone 隔离)
    research_hits = [s for s in RESEARCH_IMPORT_BAN if s in factor_py]
    if research_hits:
        return False, (
            f"★ P0 违规: standard factor.py 引用了 research 代码 ({research_hits}). "
            f"standard 必须 standalone, 禁止对 factor/ 有运行时依赖. "
            f"请用 ast_extractor 重新拆散为完整独立代码"
        )
    hits = [s for s in P11_BAN if s.lower() in factor_py.lower()]
    if hits:
        return False, f"P11 违规: {hits}"
    allowed_imports = (
        "from quant_core.factor import",
        "from quant_core.factor.base import",
    )
    if not any(s in factor_py for s in allowed_imports):
        return False, "factor.py 未通过 quant_core.factor 导入 BaseFactor/Dependency"
    return True, "P11 合规 (standalone + BaseFactor import)"


def check_entity_meta(std_dir: Path) -> tuple[bool, str]:
    """检查 factor.py 类属性中的必要元数据 + StateIndex 一致性."""
    factor_code = _extract_factor_code(std_dir)
    if not factor_code:
        return False, "factor.py 中无 factor_code 类属性"
    import ast
    src = (std_dir / "factor.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    from quant_core.factor.ast_decorator import factor_def_keywords, find_factor_def_call

    attrs: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            # function 形态: 从装饰器 keyword 字面量取元数据
            call = find_factor_def_call(node)
            if call is not None:
                for name, expr in factor_def_keywords(call).items():
                    try:
                        attrs[name] = ast.literal_eval(expr)
                    except (ValueError, TypeError):
                        pass
            continue
        for stmt in node.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                t = stmt.targets[0]
                if isinstance(t, ast.Name):
                    try:
                        attrs[t.id] = ast.literal_eval(stmt.value)
                    except (ValueError, TypeError):
                        pass
    origin = attrs.get("origin", "")
    if origin and origin not in VALID_ORIGINS:
        return False, f"origin 非法: {origin!r} (允许 {VALID_ORIGINS})"
    if not attrs.get("category"):
        return False, "factor.py 缺 category 类属性"
    return True, f"factor.py 元数据 OK (origin={origin or 'matrix_derived'})"


def check_model_artifacts(std_dir: Path) -> tuple[bool, str]:
    factor_code = _extract_factor_code(std_dir)
    if not factor_code:
        return True, "无 factor_code, 跳过"
    payload = None
    try:
        from quant_core.state_index import query
        entity = query.get_entity("factor_standard", factor_code, active_only=True)
        if entity and entity.get("model_artifacts"):
            payload = json.loads(entity["model_artifacts"]) if isinstance(entity["model_artifacts"], str) else entity["model_artifacts"]
    except Exception:
        pass
    if not payload:
        return True, "无 model_artifacts, 跳过"
    if not isinstance(payload, dict):
        return False, "model_artifacts 必须是 object"
    kind = payload.get("type")
    if kind == "composite_factor":
        upstream = payload.get("upstream_factor_codes") or []
        if not upstream:
            return False, "composite_factor model_artifacts 缺 upstream_factor_codes"
        return True, f"composite_factor 依赖上游权重 ({len(upstream)} upstream)"
    if kind != "torch_checkpoints":
        return False, f"未知 model_artifacts.type={kind!r}"

    storage = payload.get("storage") or "package"
    if storage not in {"cache", "package"}:
        return False, f"model_artifacts.storage 非法: {storage!r}"
    rel_root = payload.get("cache_relative_path") if storage == "cache" else payload.get("relative_path")
    registry_rel = payload.get("registry")
    if not rel_root or not registry_rel:
        return False, "torch_checkpoints 缺 cache_relative_path/relative_path 或 registry"
    rel_root_path = Path(str(rel_root))
    registry_path = Path(str(registry_rel))
    if rel_root_path.is_absolute() or registry_path.is_absolute():
        return False, "model_artifacts 路径必须为 package/cache 内相对路径, 禁止绝对路径"
    if storage == "cache":
        style = std_dir.parent.parent.name
        name = std_dir.parent.name
        artifact_base = factor_cache_root() / style / name
    else:
        artifact_base = std_dir
    root = artifact_base / rel_root_path
    registry = artifact_base / registry_path
    if not root.exists():
        return False, f"checkpoint 目录不存在: {rel_root}"
    if not registry.exists():
        return False, f"checkpoint registry 不存在: {registry_rel}"
    reg = json.loads(registry.read_text(encoding="utf-8"))
    if reg.get("status") != "PASS":
        return False, f"checkpoint registry status != PASS: {reg.get('status')}"
    if reg.get("missing"):
        return False, f"checkpoint registry 存在 missing: {reg.get('missing')}"
    records = reg.get("records") or []
    if not records:
        return False, "checkpoint registry records 为空"
    required_version = payload.get("required_checkpoint_version")
    if required_version not in (None, ""):
        stale = []
        for rec in records:
            metadata = rec.get("metadata") or {}
            if metadata.get("checkpoint_version") != required_version:
                stale.append(f"{rec.get('dataset')}/{rec.get('mode')} year={rec.get('year')} seed={rec.get('seed')}")
        if stale:
            return False, (
                f"checkpoint_version 不满足 required_checkpoint_version={required_version}: "
                f"{stale[:5]}{' ...' if len(stale) > 5 else ''}"
            )
    required_metadata_keys = payload.get("required_metadata_keys") or []
    if required_metadata_keys:
        missing_meta = []
        for rec in records:
            metadata = rec.get("metadata") or {}
            absent = [key for key in required_metadata_keys if metadata.get(key) in (None, "")]
            if absent:
                missing_meta.append(
                    f"{rec.get('dataset')}/{rec.get('mode')} year={rec.get('year')} seed={rec.get('seed')} missing={absent}"
                )
        if missing_meta:
            return False, (
                f"checkpoint metadata 不满足 required_metadata_keys={required_metadata_keys}: "
                f"{missing_meta[:5]}{' ...' if len(missing_meta) > 5 else ''}"
            )
    missing_files = []
    absolute_refs = []
    for rec in records:
        for key in ("path", "manifest_path"):
            rel = Path(str(rec.get(key) or ""))
            if rel.is_absolute():
                absolute_refs.append(str(rel))
                continue
            if not (artifact_base / rel).exists():
                missing_files.append(str(rel))
    if absolute_refs:
        return False, f"checkpoint registry 含绝对路径: {absolute_refs[:3]}"
    if missing_files:
        return False, f"checkpoint registry 引用文件缺失: {missing_files[:5]}"
    expected = int(reg.get("expected_seed_count") or payload.get("expected_seed_count") or 0)
    if expected:
        from collections import Counter
        counts = Counter((r.get("dataset"), r.get("mode"), r.get("year")) for r in records)
        bad = [k for k, v in counts.items() if v != expected]
        if bad:
            return False, f"checkpoint seed 数不完整: {bad[:5]} expected={expected}"
    return True, (
        f"model_artifacts OK ({len(records)} records, "
        f"{payload.get('file_count', '?')} files, {payload.get('total_bytes', '?')} bytes)"
    )


def check_model_update_policy(std_dir: Path) -> tuple[bool, str]:
    factor_code = _extract_factor_code(std_dir)
    if not factor_code:
        return True, "无 factor_code, 跳过"
    policy = None
    try:
        from quant_core.state_index import query
        entity = query.get_entity("factor_standard", factor_code, active_only=True)
        if entity and entity.get("model_update_policy"):
            policy = json.loads(entity["model_update_policy"]) if isinstance(entity["model_update_policy"], str) else entity["model_update_policy"]
    except Exception:
        pass
    if not policy:
        return True, "无 model_update_policy, 跳过"
    if not isinstance(policy, dict):
        return False, "model_update_policy 必须是 object"
    if policy.get("kind") not in {"annual_checkpoint"}:
        return False, f"model_update_policy.kind 非法: {policy.get('kind')!r}"
    if policy.get("inference_policy") not in {"exact_year", "latest_available_until_retrain_start"}:
        return False, f"model_update_policy.inference_policy 非法: {policy.get('inference_policy')!r}"
    entrypoint = policy.get("train_entrypoint")
    if entrypoint:
        rel = Path(str(entrypoint))
        if rel.is_absolute() or ".." in rel.parts:
            return False, "model_update_policy.train_entrypoint 必须是 standard 包内相对脚本"
        if not (std_dir / rel).exists():
            return False, f"model_update_policy.train_entrypoint 不存在: {entrypoint}"
    return True, f"model_update_policy OK ({policy.get('inference_policy')})"


def check_incremental_ready(std_dir: Path) -> tuple[bool, str]:
    """★ 2026-05-12 修订: BaseFactor 范式天生参数化时间 (FactorRunner.run(start, end) 接管), 跳过环境变量检查.

    旧约定: factor.py 含 AQH_FACTOR_START_YEAR/END_YEAR/EVAL_START/EVAL_END 4 个环境变量, 走 main() 自跑.
    新约定 (CLAUDE.md P1 + construct §4.1): factor.py 只定义 Factor(BaseFactor) 子类, 不写 main(),
        时间由 FactorRunner.run / gateway cron 调用方传入, 因子天生 incremental_ready.
    """
    factor_py_path = std_dir / "factor.py"
    factor_py = factor_py_path.read_text(encoding="utf-8")
    try:
        import importlib.util
        from quant_core.factor import BaseFactor

        spec = importlib.util.spec_from_file_location("std_factor_incremental_ready", factor_py_path)
        if spec is not None and spec.loader is not None:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            cls = getattr(mod, "Factor", None)
            if (
                isinstance(cls, type)
                and getattr(cls, "origin", "") == "third_party_score"
                and getattr(cls, "incremental_ready", True) is False
            ):
                return True, (
                    "incremental_ready=false "
                    "(third_party_score 为外部 score-only 因子, 不走 FactorRunner 重算)"
                )
            if isinstance(cls, type) and issubclass(cls, BaseFactor):
                return True, (
                    "incremental_ready=true "
                    "(Factor 是 BaseFactor 子类, FactorRunner.run(start,end) 接管)"
                )
    except Exception:
        pass
    if "BaseFactor" in factor_py and "(BaseFactor)" in factor_py:
        return True, "incremental_ready=true (BaseFactor 文本范式, FactorRunner.run(start,end) 接管)"
    env_vars = ("AQH_FACTOR_START_YEAR", "AQH_FACTOR_END_YEAR", "AQH_FACTOR_EVAL_START", "AQH_FACTOR_EVAL_END")
    found = [v for v in env_vars if v in factor_py]
    if len(found) < 4:
        return False, f"factor.py 既非 BaseFactor 子类, 也未参数化时间范围 (含 {len(found)} / 4 环境变量)"
    return True, "incremental_ready=true (4 环境变量齐, 老 main() 范式)"


def check_dep_graph(std_dir: Path) -> tuple[bool, str]:
    """通过 import factor.py 跑 FactorDependencyGraph 校验 (cache_outputs 不冲突 / 不自环)."""
    try:
        import importlib.util
        from quant_core.factor.dependency_graph import (
            FactorDependencyGraph,
        )
    except ImportError as e:
        return False, f"无法导入 dependency_graph: {e}"
    factor_py = std_dir / "factor.py"
    spec = importlib.util.spec_from_file_location("std_factor", factor_py)
    if spec is None or spec.loader is None:
        return False, "无法加载 factor.py"
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as e:
        return False, f"factor.py exec 失败: {e}"
    if not hasattr(mod, "Factor"):
        return False, "factor.py 缺 Factor 类"
    cls = mod.Factor
    factor_code = getattr(cls, "factor_code", "")
    if not factor_code:
        return False, "Factor.factor_code 为空"
    matrix_inputs = []
    for d in getattr(cls, "dependencies", ()):
        field = getattr(d, "field", None) or (d if isinstance(d, str) else None)
        if field:
            matrix_inputs.append(field)
    cache_inputs = list(getattr(cls, "cache_inputs", ()))
    # 标准包 cache_outputs: <user>_factor_<name>/score 等. 这里跳过精确 user (调用方传).
    cache_outputs = [(("system", factor_code.lower(), "score"))]
    g = FactorDependencyGraph()
    try:
        g.add_factor(
            factor_code,
            matrix_inputs=matrix_inputs,
            cache_inputs=cache_inputs,
            cache_outputs=cache_outputs,
        )
        g.assert_no_cycle()
    except Exception as e:
        return False, f"FactorDependencyGraph 校验失败: {e}"
    return True, "FactorDependencyGraph 校验 OK (无自环 / 无循环 / 无输出冲突)"


def check_cache_third_layer(std_dir: Path) -> tuple[bool, str]:
    """★ result 域校验: raw score 存在 + meta.md 锚定与 code 版本一致 (由 factor_standard pipeline 落).

    result 根路径从 settings paths.factor.result 读取; 实体信息从 StateIndex 查询.
    """
    factor_code = _extract_factor_code(std_dir)
    if not factor_code:
        return False, "factor.py 中无 factor_code 类属性"

    entry: dict | None = None
    try:
        from quant_core.state_index import query
        e = query.get_entity("factor_standard", factor_code, active_only=True)
        if e:
            entry = {"factor_code": factor_code, "style": e.get("category", ""), "category": e.get("category", "")}
    except Exception:  # noqa: BLE001
        pass

    if not entry:
        return False, f"StateIndex 中无 factor_code={factor_code!r}"
    cache_dir = cache_dir_for_registry_entry(entry)
    if not cache_dir.exists():
        return False, f"result 域目录不存在: {cache_dir.relative_to(ROOT)} (factor_standard pipeline init 未跑)"

    score_top = cache_dir / "score.parquet"
    if score_top.exists():
        required = ["score.parquet", "meta.md"]
    else:
        subs = [p for p in cache_dir.iterdir() if p.is_dir() and (p / "score.parquet").exists()]
        if not subs:
            return False, "result 域既无顶层 score.parquet 也无子目录 score (factor_standard init 未完成)"
        required = []

    missing = [f for f in required if not (cache_dir / f).exists()]
    if missing:
        return False, f"result 域缺 {missing}"

    # meta 锚定校验: code_version 必须与当前 std_dir 版本一致 (防 result↔code 漂移)
    meta_path = cache_dir / "meta.md"
    if meta_path.exists():
        import re as _re
        meta_text = meta_path.read_text(encoding="utf-8")
        m = _re.search(r"^- code_version: (\S+)$", meta_text, _re.M)
        if not m:
            return False, f"result meta.md 缺 code_version 锚定字段: {meta_path.relative_to(ROOT)}"
        if m.group(1) != std_dir.name:
            return False, (
                f"result meta 锚定 code_version={m.group(1)} 与校验版本 {std_dir.name} 不一致 "
                "(result 来自其他版本, 需 pipeline 重算或确认)"
            )
    return True, f"result 域 OK ({cache_dir.relative_to(ROOT)})"


def check_dependency_projection(std_dir: Path) -> tuple[bool, str]:
    """检查 StateIndex 里的依赖投影与 factor.py 标准化解析结果一致."""
    factor_code = _extract_factor_code(std_dir)
    if not factor_code:
        return False, "factor.py 中无 factor_code 类属性"

    try:
        from quant_core.state_index import query
        all_entities = query.list_entities("factor_standard", with_deps=True, active_only=True)
    except Exception:
        return False, "StateIndex 不可用"

    matched = [e for e in all_entities if e.get("entity_code", e.get("factor_code", "")) == factor_code]
    if not matched:
        return False, f"StateIndex 中无 factor_code={factor_code!r}"

    known_codes = {
        str(e.get("entity_code", e.get("factor_code", ""))).upper()
        for e in all_entities
        if e.get("entity_code") or e.get("factor_code")
    }

    try:
        from quant_core.factor.standard_register import normalize_standard_dependency_spec
        expected = normalize_standard_dependency_spec(
            std_dir / "factor.py",
            factor_code=factor_code,
            known_factor_codes=known_codes,
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"依赖标准化失败: {type(exc).__name__}: {exc}"

    entry = matched[0]
    deps = entry.get("dependencies", entry.get("matrix_inputs", []))
    actual_matrix = []
    actual_upstream = []
    for d in (deps or []):
        if isinstance(d, dict):
            dep_type = d.get("dep_type", "matrix")
            if dep_type == "matrix" and d.get("dep_code", d.get("field")):
                actual_matrix.append(str(d.get("dep_code", d.get("field"))))
            elif dep_type == "factor" and d.get("dep_code"):
                actual_upstream.append(str(d["dep_code"]).upper())

    if not actual_upstream:
        actual_upstream = [str(c).upper() for c in (entry.get("upstream_factor_codes") or [])]

    expected_matrix = [str(item.get("field")) for item in expected["matrix_inputs"] if item.get("field")]
    expected_upstream = [str(c).upper() for c in (expected["upstream_factor_codes"] or [])]

    if actual_matrix != expected_matrix or actual_upstream != expected_upstream:
        return False, (
            "StateIndex 依赖投影与 factor.py 不一致: "
            f"matrix {actual_matrix} != {expected_matrix}; "
            f"upstream {actual_upstream} != {expected_upstream}"
        )
    return True, (
        f"依赖投影 OK (matrix={len(actual_matrix)}, upstream_factor={len(actual_upstream)})"
    )


def check_catalog_entry(std_dir: Path) -> tuple[bool, str]:
    """检查 StateIndex 含本因子 entry."""
    factor_code = _extract_factor_code(std_dir)
    if not factor_code:
        return False, "factor.py 中无 factor_code"

    try:
        from quant_core.state_index import query
        entity = query.get_entity("factor_standard", factor_code, active_only=True)
        if not entity:
            return False, f"StateIndex 中未找到 factor_code={factor_code!r} (scan 未刷新)"
        total = len(query.list_entities("factor_standard", active_only=True))
        return True, f"StateIndex 含 {factor_code} entity ({total} 个标准因子总数)"
    except Exception:
        return False, "StateIndex 不可用"


def check_cache_path_consistency(std_dir: Path) -> tuple[bool, str]:
    """检查 cache 路径与 settings.yaml 配置的根路径一致。"""
    fc = _extract_factor_code(std_dir)
    if not fc:
        return True, "无 factor_code, 跳过"
    style = std_dir.parent.parent.name
    expected_cache = factor_cache_root() / style / fc.lower()
    if expected_cache.exists():
        if not str(expected_cache).startswith(str(factor_cache_root())):
            return False, (
                f"cache 路径 {expected_cache} 不在 settings.yaml 配置的根路径 "
                f"{factor_cache_root()} 下 (可能是 settings 修改后未迁移)"
            )
        return True, f"cache 路径一致: {expected_cache.relative_to(ROOT)}"
    return True, f"cache 目录尚未初始化 ({expected_cache.relative_to(ROOT)}), init_factor 后生成"


CHECKS = [
    ("1. 必需文件齐", check_required_files),
    ("2. factor.py P11 合规", check_p11),
    ("3. factor.py 元数据", check_entity_meta),
    ("4. model_artifacts (可选)", check_model_artifacts),
    ("5. model_update_policy (可选)", check_model_update_policy),
    ("6. incremental_ready", check_incremental_ready),
    ("7. FactorDependencyGraph", check_dep_graph),
    ("8. StateIndex 依赖投影", check_dependency_projection),
    ("9. result 域 raw score + meta 锚定", check_cache_third_layer),
    ("10. StateIndex 编目", check_catalog_entry),
    ("11. cache 路径一致性 (settings.yaml 同步)", check_cache_path_consistency),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="标准包契约校验")
    parser.add_argument("standard_path", type=Path, help=".data/factor/code/<cat>/<name>/v{N}/ 路径")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args()
    std_dir = args.standard_path
    if not std_dir.is_dir():
        print(f"❌ 路径不存在或不是目录: {std_dir}", file=sys.stderr)
        return 1

    results = []
    all_pass = True
    for label, fn in CHECKS:
        try:
            ok, msg = fn(std_dir)
        except Exception as e:
            ok, msg = False, f"异常: {e}"
        results.append((label, ok, msg))
        if not ok:
            all_pass = False

    if args.json:
        print(json.dumps(
            {"standard_path": str(std_dir), "all_pass": all_pass,
             "checks": [{"label": l, "ok": o, "msg": m} for l, o, m in results]},
            ensure_ascii=False, indent=2,
        ))
    else:
        print(f"\n=== 标准包校验: {std_dir} ===")
        for label, ok, msg in results:
            mark = "✅" if ok else "❌"
            print(f"  {mark} {label}: {msg}")
        passed = sum(1 for _, o, _ in results if o)
        print(f"\n  汇总: {passed} / {len(results)} {'PASS' if all_pass else 'FAIL'}")

    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
