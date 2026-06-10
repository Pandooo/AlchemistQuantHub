"""registry_sync — 统一状态库的注册声明 import / export。

注册文件退役后 (2026-06-10), 状态库是 raw_registry / matrix_contract 的**唯一事实源**:
- 编辑流: 写临时/草稿 yaml → `registry-import <file|dir>` 增量 upsert 入库
- 审计/灾备: `registry-export [--out DIR]` 导出 yaml 快照; 每日 pg_dump 兜底 (bin/backup_state_db.sh)
- 研究员草稿: .data/matrix_registry/<author>__*.yaml 未入库分片在读取层自动叠加 (MatrixBuildRegistry)

CLI: `python -m quant_core.state_index {registry-import,registry-export}`
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from quant_core.runtime.paths import matrix_registry_root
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


def import_matrix_contracts(path: Path, *, shard_name: str | None = None) -> int:
    """contracts yaml (单文件或目录分片) → matrix_contract 增量 upsert。

    分片即作者命名空间; 同 id 重导 = 覆盖更新 (来源分片记录在 shard 列)。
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
                    row.status = str(contract.get("status") or "")
                    row.matrix_class = str(contract.get("matrix_class") or "")
                    row.matrix_regex_json = json.dumps(contract.get("matrix_regex") or [], ensure_ascii=False)
                    row.payload_json = payload
                    row.synced_at = now
                else:
                    session.add(MatrixContract(
                        contract_id=cid, shard=sname,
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


def export_registry(out_dir: Path) -> dict:
    """状态库 → yaml 快照导出 (审计/灾备/迁移)。"""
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
        for r in session.query(MatrixContract).order_by(MatrixContract.id).all():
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
                "out": str(out_dir)}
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


def registry_sync_all() -> dict:
    """rebuild 联动: 扫描已知声明文件位置, 存在则增量 import (文件退役后通常为 no-op)。"""
    n_raw = 0
    legacy_yaml = _PROJECT_ROOT / "data" / "registry.yaml"
    if legacy_yaml.exists():
        n_raw = import_raw_datasets(legacy_yaml)
    n_contract = 0
    reg_dir = matrix_registry_root()
    if reg_dir.exists() and any(p.name != "_schema.yaml" for p in reg_dir.glob("*.yaml")):
        n_contract = import_matrix_contracts(reg_dir)
    return {"raw_datasets": n_raw, "matrix_contracts": n_contract}
