"""US ABCM ``us_acs_info`` universe freeze 的确定性硬门。

本模块只读 snapshot、snapshot sidecar 与已提交的 refilter manifest。调用方既可
消费机读 report，也可通过 :func:`require_us_acs_info_freeze` 获得携带同一 report
的显式异常；CLI 始终输出 JSON，并以 0/2 表示 PASS/FAIL。
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pandas as pd

try:
    from .validate_us_fmp_refilter_audit import (
        DEFAULT_CONTRACT,
        DEFAULT_MANIFEST,
        RefilterContract,
    )
except ImportError:  # 直接执行本文件时，package-relative import 不可用
    from validate_us_fmp_refilter_audit import (  # type: ignore[no-redef]
        DEFAULT_CONTRACT,
        DEFAULT_MANIFEST,
        RefilterContract,
    )


DEFAULT_SNAPSHOT = Path(".data/raw/fmp/us_acs_info/snapshot.parquet")
DEFAULT_SNAPSHOT_META = Path(".data/raw/fmp/us_acs_info/snapshot_meta.json")

SELECTION_SOURCE_KEYS = (
    "current_filtered",
    "current_unfiltered_preserved",
    "existing_snapshot_carry_forward",
)
VALID_UNIVERSE_SOURCES = frozenset(
    {
        "company-screener",
        "delisted-companies",
        "company-screener+delisted-companies",
    }
)
VALID_DATE_SOURCES = frozenset({"fmp:company-screener", "fmp:delisted-companies"})
PROVENANCE_FIELDS = (
    ("ipoDate", "ipoDate_source"),
    ("delistedDate", "delistedDate_source"),
)
LEGACY_GAP_REASON = "pre_provenance_snapshot"


class USInfoFreezeValidationError(RuntimeError):
    """``require_us_acs_info_freeze`` 的 fail-closed 异常。"""

    def __init__(self, report: dict[str, Any]) -> None:
        self.report = report
        super().__init__(
            f"us_acs_info freeze validation failed: errors={report.get('summary', {}).get('errors', 'unknown')}"
        )


def _finding(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {
        "severity": "error",
        "code": code,
        "message": message,
        "details": details,
    }


def _read_json(
    path: Path,
    *,
    label: str,
    findings: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - 缺失/损坏输入必须转为机读 FAIL
        findings.append(
            _finding(
                f"{label}_read_error",
                f"无法读取 {label}",
                path=str(path),
                exception=f"{type(exc).__name__}: {exc}",
            )
        )
        return {}
    if not isinstance(payload, dict):
        findings.append(
            _finding(
                f"{label}_contract",
                f"{label} 顶层必须是 object",
                path=str(path),
                actual_type=type(payload).__name__,
            )
        )
        return {}
    return payload


def _normalize_symbol(value: Any) -> str:
    if _is_empty(value):
        return ""
    return str(value).strip().upper()


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        return False
    try:
        return bool(missing)
    except (TypeError, ValueError):
        return False


def _symbol_sha256(symbols: set[str]) -> str:
    return hashlib.sha256("\n".join(sorted(symbols)).encode("utf-8")).hexdigest()


def _normalize_snapshot_symbols(
    snapshot: pd.DataFrame,
    findings: list[dict[str, Any]],
) -> tuple[list[str], set[str]]:
    if "symbol" not in snapshot.columns:
        findings.append(_finding("snapshot_symbol_column", "snapshot 缺少 symbol 列"))
        return [""] * len(snapshot), set()

    symbols = [_normalize_symbol(value) for value in snapshot["symbol"].tolist()]
    empty_rows = [position for position, symbol in enumerate(symbols) if not symbol]
    if empty_rows:
        findings.append(
            _finding(
                "snapshot_symbol_empty",
                "snapshot symbol 规范化后不得为空",
                row_positions=empty_rows[:50],
                total=len(empty_rows),
            )
        )

    counts: dict[str, int] = {}
    for symbol in symbols:
        if symbol:
            counts[symbol] = counts.get(symbol, 0) + 1
    duplicates = sorted(symbol for symbol, count in counts.items() if count > 1)
    if duplicates:
        findings.append(
            _finding(
                "snapshot_symbol_duplicate",
                "snapshot symbol 规范化后不得重复",
                symbols=duplicates[:50],
                total=len(duplicates),
            )
        )
    return symbols, set(counts)


def _validate_selection_sources(
    freeze: dict[str, Any],
    *,
    snapshot_symbols: set[str],
    findings: list[dict[str, Any]],
) -> dict[str, set[str]]:
    raw_sources = freeze.get("selection_sources")
    if not isinstance(raw_sources, dict):
        findings.append(
            _finding(
                "selection_sources_contract",
                "universeFreeze.selection_sources 必须是 object",
            )
        )
        raw_sources = {}

    actual_keys = set(raw_sources)
    expected_keys = set(SELECTION_SOURCE_KEYS)
    if actual_keys != expected_keys:
        findings.append(
            _finding(
                "selection_sources_keys",
                "selection_sources 必须精确包含三类来源",
                expected=sorted(expected_keys),
                actual=sorted(str(key) for key in actual_keys),
                missing=sorted(expected_keys - actual_keys),
                extra=sorted(str(key) for key in actual_keys - expected_keys),
            )
        )

    normalized_sets: dict[str, set[str]] = {}
    for source_name in SELECTION_SOURCE_KEYS:
        source = raw_sources.get(source_name)
        if not isinstance(source, dict):
            findings.append(
                _finding(
                    "selection_source_contract",
                    "selection source 必须是 object",
                    source=source_name,
                )
            )
            normalized_sets[source_name] = set()
            continue

        raw_symbols = source.get("symbols")
        if not isinstance(raw_symbols, list):
            findings.append(
                _finding(
                    "selection_source_symbols_contract",
                    "selection source symbols 必须是 list",
                    source=source_name,
                )
            )
            raw_symbols = []

        normalized = [_normalize_symbol(value) for value in raw_symbols]
        non_normalized = [
            {"position": position, "value": value}
            for position, (value, symbol) in enumerate(zip(raw_symbols, normalized, strict=True))
            if not isinstance(value, str) or value != symbol or not symbol
        ]
        if non_normalized:
            findings.append(
                _finding(
                    "selection_source_symbols_normalized",
                    "selection source symbol 必须已 strip+upper 且非空",
                    source=source_name,
                    examples=non_normalized[:50],
                    total=len(non_normalized),
                )
            )
        if normalized != sorted(normalized):
            findings.append(
                _finding(
                    "selection_source_symbols_sorted",
                    "selection source symbols 必须升序排列",
                    source=source_name,
                )
            )
        symbol_counts: dict[str, int] = {}
        for symbol in normalized:
            if symbol:
                symbol_counts[symbol] = symbol_counts.get(symbol, 0) + 1
        duplicates = sorted(symbol for symbol, count in symbol_counts.items() if count > 1)
        if duplicates:
            findings.append(
                _finding(
                    "selection_source_symbols_duplicate",
                    "selection source symbols 不得重复",
                    source=source_name,
                    symbols=duplicates[:50],
                    total=len(duplicates),
                )
            )

        declared_count = source.get("count")
        if (
            not isinstance(declared_count, int)
            or isinstance(declared_count, bool)
            or declared_count != len(raw_symbols)
        ):
            findings.append(
                _finding(
                    "selection_source_count",
                    "selection source count 必须等于 symbols 长度",
                    source=source_name,
                    declared=declared_count,
                    actual=len(raw_symbols),
                )
            )
        normalized_sets[source_name] = {symbol for symbol in normalized if symbol}

    overlaps: list[dict[str, Any]] = []
    for index, left_name in enumerate(SELECTION_SOURCE_KEYS):
        for right_name in SELECTION_SOURCE_KEYS[index + 1 :]:
            shared = sorted(normalized_sets[left_name] & normalized_sets[right_name])
            if shared:
                overlaps.append(
                    {
                        "left": left_name,
                        "right": right_name,
                        "symbols": shared[:50],
                        "total": len(shared),
                    }
                )
    if overlaps:
        findings.append(
            _finding(
                "selection_source_overlap",
                "三类 selection source 必须互斥",
                overlaps=overlaps,
            )
        )

    selected_union = set().union(*normalized_sets.values())
    if selected_union != snapshot_symbols:
        findings.append(
            _finding(
                "selection_source_coverage",
                "三类 selection source 的 union 必须精确等于 snapshot",
                missing=sorted(snapshot_symbols - selected_union)[:100],
                missing_total=len(snapshot_symbols - selected_union),
                extra=sorted(selected_union - snapshot_symbols)[:100],
                extra_total=len(selected_union - snapshot_symbols),
            )
        )
    return normalized_sets


def _gap_payload(gap: tuple[str, str, str]) -> dict[str, str]:
    symbol, date_field, source_field = gap
    return {
        "symbol": symbol,
        "date_field": date_field,
        "source_field": source_field,
        "reason": LEGACY_GAP_REASON,
    }


def _validate_provenance(
    snapshot: pd.DataFrame,
    normalized_symbols: list[str],
    *,
    freeze: dict[str, Any],
    carry_symbols: set[str],
    findings: list[dict[str, Any]],
) -> tuple[set[tuple[str, str, str]], set[tuple[str, str, str]]]:
    required_columns = {
        "universe_source",
        *(field for pair in PROVENANCE_FIELDS for field in pair),
    }
    missing_columns = sorted(required_columns - set(snapshot.columns))
    if missing_columns:
        findings.append(
            _finding(
                "provenance_columns_missing",
                "snapshot 缺少 provenance 硬门字段",
                columns=missing_columns,
            )
        )

    universe_values = (
        snapshot["universe_source"].tolist() if "universe_source" in snapshot.columns else [None] * len(snapshot)
    )
    empty_universe: list[str] = []
    invalid_universe: list[dict[str, Any]] = []
    for symbol, value in zip(normalized_symbols, universe_values, strict=True):
        if _is_empty(value):
            empty_universe.append(symbol)
        elif not isinstance(value, str) or value not in VALID_UNIVERSE_SOURCES:
            invalid_universe.append({"symbol": symbol, "value": repr(value)})
    if empty_universe:
        findings.append(
            _finding(
                "universe_source_empty",
                "universe_source 必须全部非空",
                symbols=empty_universe[:100],
                total=len(empty_universe),
            )
        )
    if invalid_universe:
        findings.append(
            _finding(
                "universe_source_invalid",
                "universe_source 只允许 canonical 三态",
                allowed=sorted(VALID_UNIVERSE_SOURCES),
                examples=invalid_universe[:100],
                total=len(invalid_universe),
            )
        )

    actual_gaps: set[tuple[str, str, str]] = set()
    for date_field, source_field in PROVENANCE_FIELDS:
        dates = snapshot[date_field].tolist() if date_field in snapshot.columns else [None] * len(snapshot)
        sources = snapshot[source_field].tolist() if source_field in snapshot.columns else [None] * len(snapshot)
        invalid_sources: list[dict[str, Any]] = []
        orphan_sources: list[dict[str, Any]] = []
        for symbol, date_value, source_value in zip(
            normalized_symbols,
            dates,
            sources,
            strict=True,
        ):
            date_empty = _is_empty(date_value)
            source_empty = _is_empty(source_value)
            if not source_empty and (not isinstance(source_value, str) or source_value not in VALID_DATE_SOURCES):
                invalid_sources.append({"symbol": symbol, "value": repr(source_value)})
            if date_empty and not source_empty:
                orphan_sources.append({"symbol": symbol, "value": repr(source_value)})
            if not date_empty and source_empty:
                actual_gaps.add((symbol, date_field, source_field))

        if invalid_sources:
            findings.append(
                _finding(
                    "provenance_source_invalid",
                    "非空 date source 只允许 canonical FMP endpoint",
                    source_field=source_field,
                    allowed=sorted(VALID_DATE_SOURCES),
                    examples=invalid_sources[:100],
                    total=len(invalid_sources),
                )
            )
        if orphan_sources:
            findings.append(
                _finding(
                    "provenance_source_without_date",
                    "date 为空时 source 必须为空",
                    date_field=date_field,
                    source_field=source_field,
                    examples=orphan_sources[:100],
                    total=len(orphan_sources),
                )
            )

    actual_outside_carry = sorted(gap for gap in actual_gaps if gap[0] not in carry_symbols)
    if actual_outside_carry:
        findings.append(
            _finding(
                "legacy_provenance_gap_outside_carry",
                "日期有值但 source 为空只允许 existing snapshot carry-forward 行",
                gaps=[_gap_payload(gap) for gap in actual_outside_carry],
            )
        )

    raw_declared = freeze.get("legacy_provenance_gaps")
    if not isinstance(raw_declared, list):
        findings.append(
            _finding(
                "legacy_provenance_gaps_contract",
                "universeFreeze.legacy_provenance_gaps 必须是 list",
            )
        )
        raw_declared = []

    declared_gaps: set[tuple[str, str, str]] = set()
    duplicate_gaps: list[dict[str, str]] = []
    valid_pairs = set(PROVENANCE_FIELDS)
    for position, record in enumerate(raw_declared):
        if not isinstance(record, dict):
            findings.append(
                _finding(
                    "legacy_provenance_gap_record",
                    "legacy provenance gap 记录必须是 object",
                    position=position,
                    actual_type=type(record).__name__,
                )
            )
            continue

        raw_symbol = record.get("symbol")
        symbol = _normalize_symbol(raw_symbol)
        date_field = record.get("date_field")
        source_field = record.get("source_field")
        reason = record.get("reason")
        malformed = (
            not isinstance(raw_symbol, str)
            or raw_symbol != symbol
            or not symbol
            or (date_field, source_field) not in valid_pairs
            or reason != LEGACY_GAP_REASON
        )
        if malformed:
            findings.append(
                _finding(
                    "legacy_provenance_gap_record",
                    "legacy provenance gap 字段不符合契约",
                    position=position,
                    record=record,
                    expected_reason=LEGACY_GAP_REASON,
                )
            )
            continue

        gap = (symbol, str(date_field), str(source_field))
        if gap in declared_gaps:
            duplicate_gaps.append(_gap_payload(gap))
        declared_gaps.add(gap)
        if symbol not in carry_symbols:
            findings.append(
                _finding(
                    "legacy_provenance_gap_declared_outside_carry",
                    "声明的 legacy provenance gap 必须属于 carry-forward 集",
                    position=position,
                    gap=_gap_payload(gap),
                )
            )

    if duplicate_gaps:
        findings.append(
            _finding(
                "legacy_provenance_gap_duplicate",
                "legacy provenance gap 记录不得重复",
                gaps=duplicate_gaps,
            )
        )

    missing_declared = sorted(actual_gaps - declared_gaps)
    extra_declared = sorted(declared_gaps - actual_gaps)
    if missing_declared:
        findings.append(
            _finding(
                "legacy_provenance_gap_missing",
                "所有日期有值/source 为空的缺口必须被精确枚举",
                gaps=[_gap_payload(gap) for gap in missing_declared],
            )
        )
    if extra_declared:
        findings.append(
            _finding(
                "legacy_provenance_gap_extra",
                "legacy provenance gap 不得多报",
                gaps=[_gap_payload(gap) for gap in extra_declared],
            )
        )
    return actual_gaps, declared_gaps


def validate_us_acs_info_freeze(
    *,
    snapshot_path: str | Path = DEFAULT_SNAPSHOT,
    snapshot_meta_path: str | Path = DEFAULT_SNAPSHOT_META,
    manifest_path: str | Path = DEFAULT_MANIFEST,
    contract: RefilterContract = DEFAULT_CONTRACT,
) -> dict[str, Any]:
    """核验冻结全集、选行来源、refilter hash 与字段 provenance。"""
    snapshot_path = Path(snapshot_path)
    snapshot_meta_path = Path(snapshot_meta_path)
    manifest_path = Path(manifest_path)
    findings: list[dict[str, Any]] = []

    try:
        snapshot = pd.read_parquet(snapshot_path)
    except Exception as exc:  # noqa: BLE001 - 缺失/损坏 parquet 必须转为机读 FAIL
        snapshot = pd.DataFrame()
        findings.append(
            _finding(
                "snapshot_read_error",
                "无法读取 us_acs_info snapshot",
                path=str(snapshot_path),
                exception=f"{type(exc).__name__}: {exc}",
            )
        )

    meta = _read_json(snapshot_meta_path, label="snapshot_meta", findings=findings)
    manifest = _read_json(manifest_path, label="refilter_manifest", findings=findings)

    normalized_symbols, snapshot_symbol_set = _normalize_snapshot_symbols(snapshot, findings)
    actual_sha256 = _symbol_sha256(snapshot_symbol_set)

    plan = manifest.get("plan") if isinstance(manifest.get("plan"), dict) else {}
    universe = plan.get("universe") if isinstance(plan.get("universe"), dict) else {}
    if not plan or not universe:
        findings.append(
            _finding(
                "refilter_manifest_contract",
                "refilter manifest 必须包含 plan.universe object",
            )
        )

    manifest_after = universe.get("after_symbols")
    manifest_sha256 = universe.get("allowed_symbols_sha256")
    if manifest_after != contract.after_symbols:
        findings.append(
            _finding(
                "manifest_after_symbols",
                "manifest after_symbols 与 pinned RefilterContract 不一致",
                expected=contract.after_symbols,
                actual=manifest_after,
            )
        )
    if len(snapshot) != contract.after_symbols or len(snapshot) != manifest_after:
        findings.append(
            _finding(
                "snapshot_row_count",
                "snapshot 行数必须等于 refilter after_symbols",
                rows=len(snapshot),
                manifest_after_symbols=manifest_after,
                contract_after_symbols=contract.after_symbols,
            )
        )

    freeze = meta.get("universeFreeze")
    if not isinstance(freeze, dict):
        findings.append(
            _finding(
                "universe_freeze_contract",
                "snapshot_meta.universeFreeze 必须是 object",
            )
        )
        freeze = {}

    if freeze.get("applied") is not True:
        findings.append(
            _finding(
                "universe_freeze_applied",
                "universe freeze 必须 applied=true",
                actual=freeze.get("applied"),
            )
        )
    freeze_existing = freeze.get("existing_symbols")
    if freeze_existing != contract.after_symbols or freeze_existing != len(snapshot):
        findings.append(
            _finding(
                "universe_freeze_existing_symbols",
                "universeFreeze.existing_symbols 必须精确等于 snapshot/refilter",
                actual=freeze_existing,
                rows=len(snapshot),
                expected=contract.after_symbols,
            )
        )

    freeze_sha256 = freeze.get("existing_symbols_sha256")
    hash_bindings = {
        "actual_snapshot": actual_sha256,
        "universe_freeze": freeze_sha256,
        "refilter_manifest": manifest_sha256,
        "refilter_contract": contract.allowed_symbols_sha256,
    }
    if any(value != actual_sha256 for value in hash_bindings.values()):
        findings.append(
            _finding(
                "allowed_symbols_sha256_mismatch",
                "snapshot、freeze、manifest 与 pinned contract 的 symbol SHA 必须完全相同",
                **hash_bindings,
            )
        )

    selected_sets = _validate_selection_sources(
        freeze,
        snapshot_symbols=snapshot_symbol_set,
        findings=findings,
    )
    carry_symbols = selected_sets["existing_snapshot_carry_forward"]
    actual_gaps, declared_gaps = _validate_provenance(
        snapshot,
        normalized_symbols,
        freeze=freeze,
        carry_symbols=carry_symbols,
        findings=findings,
    )

    report = {
        "schema_version": 1,
        "check": "us_abcm_us_acs_info_freeze",
        "status": "PASS" if not findings else "FAIL",
        "passed": not findings,
        "snapshot": str(snapshot_path.resolve()),
        "snapshot_meta": str(snapshot_meta_path.resolve()),
        "refilter_manifest": str(manifest_path.resolve()),
        "contract": asdict(contract),
        "actual": {
            "rows": len(snapshot),
            "symbols": len(snapshot_symbol_set),
            "allowed_symbols_sha256": actual_sha256,
            "selection_source_counts": {name: len(symbols) for name, symbols in selected_sets.items()},
            "legacy_provenance_gaps": [_gap_payload(gap) for gap in sorted(actual_gaps)],
            "declared_legacy_provenance_gaps": [_gap_payload(gap) for gap in sorted(declared_gaps)],
        },
        "summary": {
            "errors": len(findings),
            "rows": len(snapshot),
            "symbols": len(snapshot_symbol_set),
            "actual_legacy_gaps": len(actual_gaps),
            "declared_legacy_gaps": len(declared_gaps),
        },
        "findings": findings,
    }
    return report


def require_us_acs_info_freeze(**kwargs: Any) -> dict[str, Any]:
    """返回 PASS report；失败时抛出携带同一 report 的显式异常。"""
    report = validate_us_acs_info_freeze(**kwargs)
    if not report["passed"]:
        raise USInfoFreezeValidationError(report)
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="US ABCM us_acs_info freeze 硬门")
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--snapshot-meta", type=Path, default=DEFAULT_SNAPSHOT_META)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = validate_us_acs_info_freeze(
        snapshot_path=args.snapshot,
        snapshot_meta_path=args.snapshot_meta,
        manifest_path=args.manifest,
    )
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
