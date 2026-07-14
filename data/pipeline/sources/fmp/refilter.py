"""FMP 美股普通股 universe 的可审计、可恢复重筛事务。"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from data.pipeline.sources.fmp.fetcher import (
    US_ACS_COMMON_FILTER_VERSION,
    filter_us_acs_common_stocks,
)

_DATASETS = ("us_acs_eod", "us_acs_mkt_cap")
_SNAPSHOT_REL = "us_acs_info/snapshot.parquet"
_YEAR_FILE_RE = re.compile(r"^\d{4}\.parquet$")


def sha256_file(path: str | Path, *, chunk_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _payload_sha256(payload: dict[str, Any], *, excluded_key: str) -> str:
    canonical = {key: value for key, value in payload.items() if key != excluded_key}
    return hashlib.sha256(_canonical_json_bytes(canonical)).hexdigest()


def _symbol_set_sha256(symbols: set[str]) -> str:
    return hashlib.sha256("\n".join(sorted(symbols)).encode("utf-8")).hexdigest()


def _schema_sha256(schema: pa.Schema) -> str:
    return hashlib.sha256(schema.serialize().to_pybytes()).hexdigest()


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def _load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON 顶层必须是 object: {path}")
    return value


def _normalized_symbols(values: pd.Series) -> set[str]:
    return {str(value).strip().upper() for value in values.dropna() if str(value).strip()}


def _partition_files(cache_root: Path) -> tuple[list[Path], list[str]]:
    files: list[Path] = []
    blockers: list[str] = []
    for dataset in _DATASETS:
        dataset_dir = cache_root / dataset
        if not dataset_dir.is_dir():
            blockers.append(f"missing_dataset_dir:{dataset}")
            continue
        parquets = sorted(dataset_dir.glob("*.parquet"))
        unknown = [path.name for path in parquets if not _YEAR_FILE_RE.fullmatch(path.name)]
        if unknown:
            blockers.append(f"unexpected_parquet:{dataset}:{','.join(unknown)}")
        files.extend(path for path in parquets if _YEAR_FILE_RE.fullmatch(path.name))
    return files, blockers


def _reference_subset(
    reference: dict[str, tuple[str, ...]],
    snapshot_symbols: set[str],
) -> dict[str, list[str]]:
    return {
        symbol: list(reference[symbol])
        for symbol in sorted(snapshot_symbols & set(reference))
    }


def build_us_acs_refilter_plan(
    *,
    cache_root: str | Path,
    etf_reference: dict[str, tuple[str, ...]],
    backup_archive_name: str,
    backup_archive_sha256: str,
    operation_id: str | None = None,
) -> dict[str, Any]:
    """只读生成重筛计划；不写 raw，也不访问网络。"""
    root = Path(cache_root)
    snapshot_path = root / _SNAPSHOT_REL
    if not snapshot_path.is_file():
        raise FileNotFoundError(f"缺少 universe snapshot: {snapshot_path}")

    snapshot = pd.read_parquet(snapshot_path)
    if "symbol" not in snapshot.columns:
        raise ValueError("us_acs_info/snapshot.parquet 缺少 symbol 列")
    snapshot_symbols = _normalized_symbols(snapshot["symbol"])
    if len(snapshot_symbols) != len(snapshot):
        raise ValueError("us_acs_info snapshot 存在空或重复 symbol，拒绝重筛")

    reference_subset = _reference_subset(etf_reference, snapshot_symbols)
    filtered, filter_audit = filter_us_acs_common_stocks(
        snapshot,
        known_non_common_reference=reference_subset,
    )
    allowed_symbols = _normalized_symbols(filtered["symbol"])
    if not allowed_symbols or not allowed_symbols.issubset(snapshot_symbols):
        raise ValueError("新 universe 必须是非空的旧 snapshot 子集")

    partition_files, blockers = _partition_files(root)
    if not partition_files:
        blockers.append("no_year_partitions")

    file_records: list[dict[str, Any]] = []
    for path in [*partition_files, snapshot_path]:
        relative = path.relative_to(root).as_posix()
        schema = pq.read_schema(path)
        if "symbol" not in schema.names:
            blockers.append(f"missing_symbol_column:{relative}")
            continue
        symbol_table = pq.read_table(path, columns=["symbol"])
        values = symbol_table.column("symbol")
        symbols = {
            str(value).strip().upper()
            for value in values.to_pylist()
            if value is not None and str(value).strip()
        }
        orphan_symbols = sorted(symbols - snapshot_symbols)
        if orphan_symbols:
            blockers.append(
                f"orphan_symbols:{relative}:{','.join(orphan_symbols[:20])}"
            )
        mask = pc.is_in(values, value_set=pa.array(sorted(allowed_symbols)))
        after_rows = int(pc.sum(mask).as_py() or 0)
        file_records.append(
            {
                "path": relative,
                "input_sha256": sha256_file(path),
                "schema_sha256": _schema_sha256(schema),
                "before_rows": int(symbol_table.num_rows),
                "after_rows": after_rows,
                "removed_rows": int(symbol_table.num_rows - after_rows),
                "before_symbols": len(symbols),
                "after_symbols": len(symbols & allowed_symbols),
            }
        )

    now = datetime.now(UTC)
    plan: dict[str, Any] = {
        "schema_version": 1,
        "operation_id": operation_id or now.strftime("us_acs_refilter_%Y%m%dT%H%M%SZ"),
        "created_at": now.isoformat(),
        "status": "planned",
        "filter_contract_version": US_ACS_COMMON_FILTER_VERSION,
        "backup_archive": {
            "name": backup_archive_name,
            "sha256": backup_archive_sha256.lower(),
        },
        "reference_matches": reference_subset,
        "universe": {
            "before_symbols": len(snapshot_symbols),
            "after_symbols": len(allowed_symbols),
            "removed_symbols": len(snapshot_symbols - allowed_symbols),
            "allowed_symbols_sha256": _symbol_set_sha256(allowed_symbols),
            "filter_audit": filter_audit,
        },
        "files": file_records,
        "blockers": sorted(set(blockers)),
    }
    plan["plan_sha256"] = _payload_sha256(plan, excluded_key="plan_sha256")
    return plan


def write_us_acs_refilter_plan(path: str | Path, plan: dict[str, Any]) -> Path:
    target = Path(path)
    _atomic_write_json(target, plan)
    return target


def load_us_acs_refilter_plan(path: str | Path) -> dict[str, Any]:
    plan = _load_json(Path(path))
    expected = str(plan.get("plan_sha256", ""))
    actual = _payload_sha256(plan, excluded_key="plan_sha256")
    if not expected or expected != actual:
        raise ValueError(f"refilter plan SHA 不匹配: expected={expected} actual={actual}")
    if plan.get("filter_contract_version") != US_ACS_COMMON_FILTER_VERSION:
        raise ValueError(
            "refilter filter version 漂移: "
            f"plan={plan.get('filter_contract_version')} code={US_ACS_COMMON_FILTER_VERSION}"
        )
    if plan.get("blockers"):
        raise ValueError(f"refilter plan 存在 blocker: {plan['blockers']}")
    return plan


def _allowed_symbols_from_plan(plan: dict[str, Any], snapshot: pd.DataFrame) -> set[str]:
    reference = {
        str(symbol): tuple(str(name) for name in names)
        for symbol, names in dict(plan.get("reference_matches") or {}).items()
    }
    filtered, audit = filter_us_acs_common_stocks(
        snapshot,
        known_non_common_reference=reference,
    )
    allowed = _normalized_symbols(filtered["symbol"])
    expected_digest = str(plan["universe"]["allowed_symbols_sha256"])
    if _symbol_set_sha256(allowed) != expected_digest:
        raise ValueError("apply 重算的 allowed universe 与 plan 不一致")
    expected_records = plan["universe"]["filter_audit"]["excluded_records"]
    if audit["excluded_records"] != expected_records:
        raise ValueError("apply 重算的逐标的排除原因与 plan 不一致")
    return allowed


def _stage_filtered_parquet(
    *,
    target: Path,
    staged: Path,
    allowed_symbols: set[str],
    expected_rows: int,
    expected_schema_sha256: str,
) -> str:
    table = pq.read_table(target)
    if _schema_sha256(table.schema) != expected_schema_sha256:
        raise ValueError(f"schema 漂移: {target}")
    if "symbol" not in table.column_names:
        raise ValueError(f"缺少 symbol 列: {target}")
    mask = pc.is_in(table.column("symbol"), value_set=pa.array(sorted(allowed_symbols)))
    filtered = table.filter(mask)
    if filtered.num_rows != expected_rows:
        raise ValueError(
            f"过滤行数漂移 {target}: expected={expected_rows} actual={filtered.num_rows}"
        )

    writing = staged.with_suffix(staged.suffix + ".tmp")
    pq.write_table(filtered, writing, compression="snappy")
    os.replace(writing, staged)
    staged_table = pq.read_table(staged)
    if not staged_table.schema.equals(table.schema, check_metadata=True):
        raise ValueError(f"staged schema 改变: {target}")
    if not staged_table.equals(filtered):
        raise ValueError(f"staged 保留行发生值或顺序变化: {target}")
    return sha256_file(staged)


def apply_us_acs_refilter_plan(
    *,
    plan_path: str | Path,
    cache_root: str | Path,
    source_archive: str | Path,
    expected_archive_sha256: str,
    journal_root: str | Path,
) -> dict[str, Any]:
    """按 plan 原子发布各文件；支持崩溃后用同一 plan 幂等续跑。"""
    plan = load_us_acs_refilter_plan(plan_path)
    root = Path(cache_root)
    archive = Path(source_archive)
    expected_archive = expected_archive_sha256.lower()
    if not archive.is_file():
        raise FileNotFoundError(f"原始归档不存在: {archive}")
    actual_archive = sha256_file(archive)
    if actual_archive != expected_archive:
        raise ValueError(
            f"原始归档 SHA 不匹配: expected={expected_archive} actual={actual_archive}"
        )
    backup_meta = plan["backup_archive"]
    if backup_meta["sha256"] != expected_archive or backup_meta["name"] != archive.name:
        raise ValueError("apply 提供的原始归档与 plan 锁定项不一致")

    operation_id = str(plan["operation_id"])
    journal_dir = Path(journal_root)
    journal_dir.mkdir(parents=True, exist_ok=True)
    journal_path = journal_dir / f"{operation_id}.journal.json"
    lock_path = journal_dir / "us_acs_refilter.lock"

    with lock_path.open("a+b") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        journal = _load_json(journal_path) if journal_path.exists() else {
            "schema_version": 1,
            "operation_id": operation_id,
            "plan_sha256": plan["plan_sha256"],
            "status": "staging",
            "files": {},
        }
        if journal.get("plan_sha256") != plan["plan_sha256"]:
            raise ValueError("journal 与 plan SHA 不一致")

        records_by_path = {record["path"]: record for record in plan["files"]}
        publish_order = [
            path for path in records_by_path if path != _SNAPSHOT_REL
        ] + [_SNAPSHOT_REL]

        if journal.get("status") == "committed":
            for relative in publish_order:
                target = root / relative
                expected = journal["files"][relative]["output_sha256"]
                if sha256_file(target) != expected:
                    raise ValueError(f"已提交产物发生漂移: {relative}")
            return journal

        snapshot_path = root / _SNAPSHOT_REL
        snapshot = pd.read_parquet(snapshot_path)
        snapshot_sha = sha256_file(snapshot_path)
        snapshot_state = journal["files"].get(_SNAPSHOT_REL, {})
        if snapshot_state.get("output_sha256") == snapshot_sha:
            allowed_symbols = _normalized_symbols(snapshot["symbol"])
            if _symbol_set_sha256(allowed_symbols) != plan["universe"]["allowed_symbols_sha256"]:
                raise ValueError("已发布 snapshot 的 allowed universe digest 漂移")
        else:
            allowed_symbols = _allowed_symbols_from_plan(plan, snapshot)

        # 先完成全部 staging；任何正式文件在 prepared 前都不会被替换。
        for relative in publish_order:
            record = records_by_path[relative]
            target = root / relative
            state = journal["files"].setdefault(relative, {})
            target_sha = sha256_file(target)
            output_sha = state.get("output_sha256")
            if output_sha and target_sha == output_sha:
                state["published"] = True
                continue
            if target_sha != record["input_sha256"]:
                raise ValueError(f"输入文件 SHA 漂移，拒绝覆盖: {relative}")
            staged = target.parent / f".{target.name}.{operation_id}.staged"
            output_sha = _stage_filtered_parquet(
                target=target,
                staged=staged,
                allowed_symbols=allowed_symbols,
                expected_rows=int(record["after_rows"]),
                expected_schema_sha256=str(record["schema_sha256"]),
            )
            state.update(
                {
                    "staged_path": staged.name,
                    "output_sha256": output_sha,
                    "published": False,
                }
            )
            _atomic_write_json(journal_path, journal)

        journal["status"] = "prepared"
        _atomic_write_json(journal_path, journal)

        # 年分区先发布，snapshot 最后发布；每个文件自身通过 os.replace 原子切换。
        for relative in publish_order:
            record = records_by_path[relative]
            target = root / relative
            state = journal["files"][relative]
            target_sha = sha256_file(target)
            if target_sha == state["output_sha256"]:
                state["published"] = True
                _atomic_write_json(journal_path, journal)
                continue
            if target_sha != record["input_sha256"]:
                raise ValueError(f"发布前目标文件发生未知漂移: {relative}")
            staged = target.parent / state["staged_path"]
            if not staged.is_file() or sha256_file(staged) != state["output_sha256"]:
                raise ValueError(f"staged 文件缺失或 SHA 漂移: {relative}")
            os.replace(staged, target)
            state["published"] = True
            _atomic_write_json(journal_path, journal)

        for relative in publish_order:
            state = journal["files"][relative]
            if sha256_file(root / relative) != state["output_sha256"]:
                raise ValueError(f"提交后回读 SHA 失败: {relative}")

        audit_path = root / "_audit" / "us_acs_common_filter" / operation_id / "manifest.json"
        journal.update(
            {
                "status": "committed",
                "committed_at": datetime.now(UTC).isoformat(),
                "archive_sha256": actual_archive,
                "audit_manifest": audit_path.relative_to(root).as_posix(),
            }
        )
        _atomic_write_json(audit_path, {"plan": plan, "result": journal})
        _atomic_write_json(journal_path, journal)
        return journal


__all__ = [
    "apply_us_acs_refilter_plan",
    "build_us_acs_refilter_plan",
    "load_us_acs_refilter_plan",
    "sha256_file",
    "write_us_acs_refilter_plan",
]
