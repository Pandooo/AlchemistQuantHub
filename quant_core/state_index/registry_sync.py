"""registry_sync — 注册声明文件 → 统一状态库导入。

统一收口 (2026-06-10): PG/状态库是运行时唯一读取口, 文件是编辑/投稿/审计格式:
- data/registry.yaml (raw 数据集声明, git)            → raw_registry 表
- .data/matrix_registry/*.yaml (matrix 构建契约分片)  → matrix_contract 表

幂等全量同步: 每次按文件全量重灌对应表 (文件是声明源, 表是投影 — 可随时重建, P2)。
CLI: `python -m quant_core.state_index registry-sync`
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


def sync_raw_registry(registry_yaml: Path | None = None) -> int:
    """data/registry.yaml datasets → raw_registry 表 (全量重灌)。"""
    path = registry_yaml or (_PROJECT_ROOT / "data" / "registry.yaml")
    if not path.exists():
        raise FileNotFoundError(f"raw registry 声明文件不存在: {path}")
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    datasets: dict = payload.get("datasets") or {}

    ensure_db()
    session = get_session()
    now = _now()
    try:
        session.query(RawRegistry).delete()
        for name, spec in sorted(datasets.items()):
            spec = spec or {}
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
        return len(datasets)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def sync_matrix_contracts(registry_dir: Path | None = None) -> int:
    """.data/matrix_registry/*.yaml contracts → matrix_contract 表 (全量重灌)。

    分片即作者命名空间; contract id 跨分片重复直接报错 (与文件聚合 loader 同语义)。
    """
    root = registry_dir or matrix_registry_root()
    if not root.exists():
        raise FileNotFoundError(f"matrix registry 分片目录不存在: {root}")
    shards = sorted(
        (p for p in root.glob("*.yaml") if p.name != "_schema.yaml"),
        key=lambda p: (p.name != "core.yaml", p.name),
    )

    ensure_db()
    session = get_session()
    now = _now()
    seen: dict[str, str] = {}
    count = 0
    try:
        session.query(MatrixContract).delete()
        for shard in shards:
            data = yaml.safe_load(shard.read_text(encoding="utf-8")) or {}
            for contract in data.get("contracts", []) or []:
                cid = str(contract.get("id") or "")
                if not cid:
                    continue
                if cid in seen:
                    raise ValueError(f"contract id 跨分片重复: {cid!r} ({seen[cid]} vs {shard.name})")
                seen[cid] = shard.name
                session.add(MatrixContract(
                    contract_id=cid,
                    shard=shard.name,
                    status=str(contract.get("status") or ""),
                    matrix_class=str(contract.get("matrix_class") or ""),
                    matrix_regex_json=json.dumps(contract.get("matrix_regex") or [], ensure_ascii=False),
                    payload_json=json.dumps(contract, ensure_ascii=False, default=str),
                    synced_at=now,
                ))
                count += 1
        session.commit()
        return count
    except Exception:
        session.rollback()
        raise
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
    """全量同步两类注册声明; 返回计数摘要。"""
    n_raw = sync_raw_registry()
    n_contract = sync_matrix_contracts()
    return {"raw_datasets": n_raw, "matrix_contracts": n_contract}
