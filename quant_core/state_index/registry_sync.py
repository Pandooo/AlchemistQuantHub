"""registry_sync — 统一状态库的注册声明 import / export。

注册文件退役后 (2026-06-10), 状态库是 raw_registry / matrix_contract 的**唯一事实源**:
- 编辑流: 写临时/草稿 yaml → `registry-import <file|dir>` 增量 upsert 入库
- 审计/灾备: `registry-export [--out DIR]` 导出 yaml 快照; 每日 pg_dump 兜底 (bin/backup_state_db.sh)
- 研究员草稿: `registry-import matrix <yaml> --stage draft` 入本地库即写即用; push-registry 库导出上收

CLI: `python -m quant_core.state_index {registry-import,registry-export}`
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from quant_core.state_index.db import ensure_db, get_session
from quant_core.state_index.models import MatrixContract, RawRegistry

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def import_raw_datasets(path: Path) -> int:
    """yaml (含 datasets: 节或顶层平铺) → raw_registry 增量 upsert。"""
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    datasets: dict = payload.get("datasets") or {
        k: v for k, v in payload.items() if isinstance(v, dict)
    }

    ensure_db()
    session = get_session()
    now = _now()
    count = 0
    try:
        existing = {r.dataset: r for r in session.query(RawRegistry).all()}
        for name, spec in sorted(datasets.items()):
            spec = spec or {}
            if name in existing:
                row = existing[name]
                row.payload_json = json.dumps(spec, ensure_ascii=False, default=str)
                row.source = str(spec.get("source") or row.source or "")
                row.cache_dir = str(spec.get("cache_dir") or row.cache_dir or "")
                row.date_col = str(spec.get("date_col") or row.date_col or "")
                row.asset_col = str(spec.get("asset_col") or row.asset_col or "")
                row.backend = str(spec.get("backend") or row.backend or "")
                row.synced_at = now
                count += 1
                continue
            count += 1
            session.add(RawRegistry(
                dataset=str(name),
                source=str(spec.get("source") or ""),
                cache_dir=str(spec.get("cache_dir") or ""),
                date_col=str(spec.get("date_col") or ""),
                asset_col=str(spec.get("asset_col") or ""),
                backend=str(spec.get("backend") or ""),
                partition_pattern=str(spec.get("partition_pattern") or ""),
                table_name=str(spec.get("table") or ""),
                description=str(spec.get("description") or ""),
                payload_json=json.dumps(spec, ensure_ascii=False, default=str),
                synced_at=now,
            ))
        session.commit()
        return count
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def upsert_raw_dataset(dataset: str, spec: dict, *, preserve_existing: bool = True) -> str:
    """单 dataset 声明 upsert (生产管线落地后的自动注册入口)。

    preserve_existing: 已有条目的人工标注字段 (tags/description/exchange 等) 不被
    生产侧推导值覆盖 — 只补缺失键与生产侧权威键 (cache_dir/date_col/asset_col/unique_key)。
    返回 'created' / 'updated'。
    """
    ensure_db()
    session = get_session()
    now = _now()
    AUTHORITATIVE = {"cache_dir", "date_col", "asset_col", "unique_key", "backend", "source", "table"}
    try:
        row = session.query(RawRegistry).filter(RawRegistry.dataset == dataset).first()
        if row is None:
            session.add(RawRegistry(
                dataset=dataset, source=str(spec.get("source") or ""),
                cache_dir=str(spec.get("cache_dir") or ""), date_col=str(spec.get("date_col") or ""),
                asset_col=str(spec.get("asset_col") or ""), backend=str(spec.get("backend") or ""),
                partition_pattern=str(spec.get("partition_pattern") or ""),
                table_name=str(spec.get("table") or ""), description=str(spec.get("description") or ""),
                payload_json=json.dumps(spec, ensure_ascii=False, default=str), synced_at=now,
            ))
            session.commit()
            return "created"
        payload = json.loads(row.payload_json)
        for k, v in spec.items():
            if not preserve_existing or k in AUTHORITATIVE or k not in payload or payload[k] in (None, "", []):
                payload[k] = v
        row.payload_json = json.dumps(payload, ensure_ascii=False, default=str)
        row.cache_dir = str(payload.get("cache_dir") or row.cache_dir or "")
        row.date_col = str(payload.get("date_col") or row.date_col or "")
        row.asset_col = str(payload.get("asset_col") or row.asset_col or "")
        row.synced_at = now
        session.commit()
        return "updated"
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def import_matrix_contracts(path: Path, *, shard_name: str | None = None, stage: str = "published") -> int:
    """contracts yaml (单文件或目录分片) → matrix_contract 增量 upsert。

    stage: published=正式 (池侧/管理员); draft=研究员本地草稿 (即写即用, push 上收后转正)。
    同 id 重导 = 覆盖更新 (draft 被 published import 覆盖 = 上收转正的自然收敛)。
    """
    files = (
        sorted(p for p in path.glob("*.yaml") if p.name != "_schema.yaml")
        if path.is_dir() else [path]
    )
    ensure_db()
    session = get_session()
    now = _now()
    count = 0
    try:
        existing = {r.contract_id: r for r in session.query(MatrixContract).all()}
        for shard in files:
            data = yaml.safe_load(shard.read_text(encoding="utf-8")) or {}
            sname = shard_name or shard.name
            for contract in data.get("contracts", []) or []:
                cid = str(contract.get("id") or "")
                if not cid:
                    continue
                payload = json.dumps(contract, ensure_ascii=False, default=str)
                if cid in existing:
                    row = existing[cid]
                    row.shard = sname
                    row.stage = stage
                    row.status = str(contract.get("status") or "")
                    row.matrix_class = str(contract.get("matrix_class") or "")
                    row.matrix_regex_json = json.dumps(contract.get("matrix_regex") or [], ensure_ascii=False)
                    row.payload_json = payload
                    row.synced_at = now
                else:
                    session.add(MatrixContract(
                        contract_id=cid, shard=sname, stage=stage,
                        status=str(contract.get("status") or ""),
                        matrix_class=str(contract.get("matrix_class") or ""),
                        matrix_regex_json=json.dumps(contract.get("matrix_regex") or [], ensure_ascii=False),
                        payload_json=payload, synced_at=now,
                    ))
                count += 1
        session.commit()
        return count
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def project_class_contracts(*, stage: str = "published", shard: str = "class_projection.yaml") -> dict:
    """matrix/ class 注册 → matrix_contract 投影契约 (class = 唯一事实源, contract 降级为投影)。

    每个 BaseMatrix 类 upsert 一条 ``class__<matrix_name>`` 契约:
    - raw_direct (声明式): 附完整 build 节 (raw_dataset/loader/form/fields_spec/md_meta),
      池侧无 class 环境也可凭契约回放 (handoff 轻交付)
    - build() 覆盖类 (raw_state/source_normalized/factor): 无 build 节, runner 落点 =
      ``python -m quant_core.matrix build <name>``, 回放依赖 class 代码
    - raw_path_regex 从 raw 依赖投影 (data-pipeline-update ``affected-by-matrix`` 反查消费)

    幂等 (再跑 = updated); matrix/ 目录不存在时返回空统计。
    """
    import re as _re

    try:
        from quant_core.matrix.matrix_class_registry import REPO_ROOT as _REPO, MatrixClassRegistry
        from quant_core.matrix.meta_sync import md_meta_from_matrix_class
    except Exception as exc:  # noqa: BLE001
        return {"error": f"class 层不可用: {exc}", "projected": 0}

    registry = MatrixClassRegistry()
    if not registry.root.exists():
        return {"projected": 0, "note": "matrix/ 不存在"}
    registry.discover(strict=True)

    stats = {"inserted": 0, "updated": 0, "skipped_published": 0, "projected": 0}
    for entry in registry.list_matrices():
        cls = entry.matrix_cls
        defn = cls.definition()
        raw_paths: list[str] = []
        for dep in defn.dependencies:
            if dep.ref_type != "raw":
                continue
            ref = dep.ref.strip().rstrip("/")
            if not ref.startswith(".data/raw"):
                ref = f".data/raw/{ref}" if "/" in ref else ref
            raw_paths.append(f"^{_re.escape(ref)}$")
        try:
            class_path = str(Path(entry.path).resolve().relative_to(_REPO))
        except ValueError:
            class_path = entry.path
        # 多产出类: matrix_regex 覆盖主名 + 全部 outputs 产出名 (plan 血缘 / handoff 反查按名命中)
        all_names = [entry.matrix_name]
        all_names.extend(
            out.matrix_name for out in cls.outputs if out.matrix_name != entry.matrix_name
        )
        contract: dict = {
            "id": f"class__{entry.matrix_name}",
            "status": "auto_ready",
            "action": "matrix_rebuild",
            "matrix_class": entry.matrix_class,
            "matrix_regex": [f"^{_re.escape(name)}$" for name in all_names],
            "derived_from_class": True,
            "class_path": class_path,
            "runner": f".venv/bin/python3 -m quant_core.matrix build {entry.matrix_name}",
            "notes": "class 投影契约 (project_class_contracts 自动生成); 事实源 = class_path, 手工编辑会被下次投影覆盖。",
        }
        if raw_paths:
            contract["raw_path_regex"] = raw_paths
        if entry.matrix_cls.build is _base_build_method():  # 声明式 raw_direct: 附可回放 build 节
            contract["build"] = {
                "raw_dataset": cls.raw_dataset,
                "raw_cache_dir": cls.raw_cache_dir,
                "date_col": cls.date_col,
                "unique_key": list(cls.unique_key),
                "loader": dict(cls.loader),
                "form": cls.form,
                "fields_spec": dict(cls.fields_spec),
                "md_meta": md_meta_from_matrix_class(cls),
            }
        result = upsert_matrix_contract(contract, stage=stage, shard=shard)
        stats[result] = stats.get(result, 0) + 1
        stats["projected"] += 1

    # prune: 类已删除 (退役/改名) 的投影契约残留清理 (仅投影 shard 内, 不碰手工契约)
    ensure_db()
    session = get_session()
    try:
        valid_ids = {f"class__{e.matrix_name}" for e in registry.list_matrices()}
        stale_rows = (
            session.query(MatrixContract)
            .filter(MatrixContract.shard == shard)
            .filter(~MatrixContract.contract_id.in_(valid_ids))
            .all()
        )
        for row in stale_rows:
            session.delete(row)
        if stale_rows:
            session.commit()
        stats["pruned"] = len(stale_rows)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return stats


def _base_build_method():
    """BaseMatrix.build 原始函数 (判断子类是否覆盖 build — 未覆盖 = 声明式)。"""
    from quant_core.matrix.base import BaseMatrix

    return BaseMatrix.build


def export_registry(out_dir: Path) -> dict:
    """状态库 → yaml 快照导出 (审计/灾备/迁移)。导出前先从 class 投影刷新契约。"""
    projection = project_class_contracts()
    out_dir.mkdir(parents=True, exist_ok=True)
    ensure_db()
    session = get_session()
    try:
        datasets = {
            r.dataset: json.loads(r.payload_json)
            for r in session.query(RawRegistry).order_by(RawRegistry.dataset).all()
        }
        (out_dir / "raw_registry.yaml").write_text(
            "# 状态库 raw_registry 导出快照 (registry-export)\n"
            + yaml.safe_dump({"datasets": datasets}, allow_unicode=True, sort_keys=True, width=120),
            encoding="utf-8",
        )
        shards: dict[str, list] = {}
        rows = session.query(MatrixContract).filter(
            MatrixContract.stage == "published"
        ).order_by(MatrixContract.id).all()
        for r in rows:
            shards.setdefault(r.shard, []).append(json.loads(r.payload_json))
        contracts_dir = out_dir / "matrix_contracts"
        contracts_dir.mkdir(exist_ok=True)
        for shard, contracts in shards.items():
            (contracts_dir / shard).write_text(
                "# 状态库 matrix_contract 导出快照 (registry-export)\n"
                + yaml.safe_dump({"contracts": contracts}, allow_unicode=True, sort_keys=False, width=120),
                encoding="utf-8",
            )
        return {"raw_datasets": len(datasets), "matrix_contracts": sum(len(v) for v in shards.values()),
                "class_projection": projection, "out": str(out_dir)}
    finally:
        session.close()


def load_matrix_contracts_from_db() -> list[dict]:
    """matrix_contract 表 → contracts 列表 (MatrixBuildRegistry 消费)。"""
    ensure_db()
    session = get_session()
    try:
        rows = session.query(MatrixContract).order_by(MatrixContract.id).all()
        return [json.loads(r.payload_json) for r in rows]
    finally:
        session.close()


def load_raw_registry_from_db() -> dict[str, dict]:
    """raw_registry 表 → datasets dict (RawCatalog 消费)。"""
    ensure_db()
    session = get_session()
    try:
        rows = session.query(RawRegistry).order_by(RawRegistry.dataset).all()
        return {r.dataset: json.loads(r.payload_json) for r in rows}
    finally:
        session.close()


def export_draft_contracts(out_file: Path) -> int:
    """本地库 draft contracts → 单 yaml (push-registry 上收介质, 瞬时文件)。"""
    ensure_db()
    session = get_session()
    try:
        rows = session.query(MatrixContract).filter(
            MatrixContract.stage == "draft"
        ).order_by(MatrixContract.id).all()
        if not rows:
            return 0
        contracts = [json.loads(r.payload_json) for r in rows]
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(
            "# 研究员草稿 contracts 上收 (export_draft_contracts)\n"
            + yaml.safe_dump({"contracts": contracts}, allow_unicode=True, sort_keys=False, width=120),
            encoding="utf-8",
        )
        return len(rows)
    finally:
        session.close()


def registry_sync_all() -> dict:
    """rebuild 联动 (legacy 兼容): 旧声明文件仍存在则增量 import; 正常环境为 no-op。"""
    n_raw = 0
    legacy_yaml = _PROJECT_ROOT / "data" / "registry.yaml"
    if legacy_yaml.exists():
        n_raw = import_raw_datasets(legacy_yaml)
    return {"raw_datasets": n_raw, "matrix_contracts": 0}


def upsert_matrix_contract(
    contract: dict,
    *,
    stage: str = "draft",
    shard: str = "auto_registered.yaml",
) -> str:
    """单契约程序化 upsert (build 即登记入口)。

    返回: inserted / updated / skipped_published。
    已存在且 stage=published 的契约不被 draft 覆盖 (转正后人工口径优先)。
    """
    cid = str(contract.get("id") or "")
    if not cid:
        raise ValueError("contract.id 必填")
    ensure_db()
    session = get_session()
    now = _now()
    try:
        row = session.query(MatrixContract).filter(MatrixContract.contract_id == cid).one_or_none()
        payload = json.dumps(contract, ensure_ascii=False, default=str)
        if row is not None:
            if row.stage == "published" and stage != "published":
                return "skipped_published"
            row.shard = shard
            row.stage = stage
            row.status = str(contract.get("status") or "")
            row.matrix_class = str(contract.get("matrix_class") or "")
            row.matrix_regex_json = json.dumps(contract.get("matrix_regex") or [], ensure_ascii=False)
            row.payload_json = payload
            row.synced_at = now
            session.commit()
            return "updated"
        session.add(MatrixContract(
            contract_id=cid, shard=shard, stage=stage,
            status=str(contract.get("status") or ""),
            matrix_class=str(contract.get("matrix_class") or ""),
            matrix_regex_json=json.dumps(contract.get("matrix_regex") or [], ensure_ascii=False),
            payload_json=payload, synced_at=now,
        ))
        session.commit()
        return "inserted"
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def find_contract_for_matrix(matrix_name: str) -> dict | None:
    """按 matrix_regex 匹配查找已登记契约 (build 即登记的防重入口)。"""
    import re as _re
    for contract in load_matrix_contracts_from_db():
        for rx in contract.get("matrix_regex") or []:
            try:
                if _re.match(rx, matrix_name):
                    return contract
            except _re.error:
                continue
    return None
