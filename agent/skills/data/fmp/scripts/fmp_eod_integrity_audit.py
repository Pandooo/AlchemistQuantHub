#!/usr/bin/env python3
"""Audit FMP full EOD for structural and joint decimal-scale anomalies.

This is a source-specific raw audit.  It never mutates raw/matrix data and does
not infer a repair multiplier.  A row becomes a decimal-scale candidate only
when three independent identities agree:

1. provider change / (close-open) is near the same integer power of ten as
   provider vwap / OHLC4;
2. that common power is non-zero; and
3. changePercent still agrees with the OHLC percentage move.

Candidates are WARN findings.  Confirmation and any downstream exclusion still
require corporate-action reconciliation plus an authoritative external anchor.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[5]
DEFAULT_DATASET_DIR = ROOT / ".data" / "raw" / "fmp" / "us_acs_eod"
DEFAULT_REPORT_ROOT = ROOT / "logs" / "dq_reports" / "fmp"
REQUIRED_COLUMNS = (
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "change",
    "changePercent",
    "vwap",
)
KNOWN_CONFIRMED = {
    "ATRI": "confirmed_fmp_decimal_scale_mismatch_2026-08-29",
}


def _numeric(frame: pd.DataFrame, name: str) -> np.ndarray:
    return pd.to_numeric(frame[name], errors="coerce").to_numpy(dtype=np.float64)


def audit_frame(
    frame: pd.DataFrame,
    *,
    scale_log10_tolerance: float = 0.08,
    percent_rtol: float = 0.02,
    percent_atol: float = 0.02,
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Return structural counters and row-level joint scale candidates."""
    missing = sorted(set(REQUIRED_COLUMNS).difference(frame.columns))
    if missing:
        raise ValueError(f"missing required FMP EOD columns: {missing}")

    symbol = frame["symbol"].astype("string").str.strip().str.upper()
    dates = pd.to_datetime(frame["date"], errors="coerce")
    open_ = _numeric(frame, "open")
    high = _numeric(frame, "high")
    low = _numeric(frame, "low")
    close = _numeric(frame, "close")
    change = _numeric(frame, "change")
    change_percent = _numeric(frame, "changePercent")
    vwap = _numeric(frame, "vwap")

    finite_ohlc = (
        np.isfinite(open_)
        & np.isfinite(high)
        & np.isfinite(low)
        & np.isfinite(close)
    )
    nonpositive = finite_ohlc & (
        (open_ <= 0) | (high <= 0) | (low <= 0) | (close <= 0)
    )
    order_bad = finite_ohlc & (
        (high < np.maximum.reduce([open_, low, close]))
        | (low > np.minimum(open_, close))
    )
    empty_symbol = symbol.isna() | symbol.eq("")
    duplicate_key = pd.DataFrame(
        {"symbol": symbol, "date": dates}
    ).duplicated(["symbol", "date"], keep=False)

    def structural_detail(mask: np.ndarray) -> dict[str, Any]:
        positions = np.flatnonzero(mask)
        labels = symbol.iloc[positions].fillna("<EMPTY>").astype(str)
        counts = {
            str(name): int(count)
            for name, count in labels.value_counts().items()
        }
        samples = []
        for position in positions[:12]:
            date_value = dates.iloc[position]
            samples.append(
                {
                    "symbol": (
                        "<EMPTY>"
                        if pd.isna(symbol.iloc[position])
                        else str(symbol.iloc[position])
                    ),
                    "date": (
                        None
                        if pd.isna(date_value)
                        else pd.Timestamp(date_value).strftime("%Y-%m-%d")
                    ),
                    "open": float(open_[position]),
                    "high": float(high[position]),
                    "low": float(low[position]),
                    "close": float(close[position]),
                }
            )
        return {"symbol_counts": counts, "samples": samples}

    delta = close - open_
    ohlc4 = (open_ + high + low + close) / 4.0
    movement_floor = np.maximum(
        1e-8,
        1e-7 * np.maximum(np.abs(open_), np.abs(close)),
    )
    base = (
        finite_ohlc
        & np.isfinite(change)
        & np.isfinite(change_percent)
        & np.isfinite(vwap)
        & (np.abs(delta) > movement_floor)
        & (open_ != 0)
        & (ohlc4 > 0)
        & (vwap > 0)
        & (change != 0)
        & (np.signbit(change) == np.signbit(delta))
    )

    change_ratio = np.full(len(frame), np.nan, dtype=np.float64)
    vwap_ratio = np.full(len(frame), np.nan, dtype=np.float64)
    np.divide(
        np.abs(change),
        np.abs(delta),
        out=change_ratio,
        where=base,
    )
    np.divide(
        np.abs(vwap),
        np.abs(ohlc4),
        out=vwap_ratio,
        where=base,
    )
    ratio_valid = (
        base
        & np.isfinite(change_ratio)
        & np.isfinite(vwap_ratio)
        & (change_ratio > 0)
        & (vwap_ratio > 0)
    )
    change_log10 = np.full(len(frame), np.nan, dtype=np.float64)
    vwap_log10 = np.full(len(frame), np.nan, dtype=np.float64)
    change_log10[ratio_valid] = np.log10(change_ratio[ratio_valid])
    vwap_log10[ratio_valid] = np.log10(vwap_ratio[ratio_valid])
    change_power = np.rint(change_log10)
    vwap_power = np.rint(vwap_log10)
    expected_percent = np.full(len(frame), np.nan, dtype=np.float64)
    np.divide(
        100.0 * delta,
        open_,
        out=expected_percent,
        where=base,
    )
    percent_match = np.isclose(
        change_percent,
        expected_percent,
        rtol=percent_rtol,
        atol=percent_atol,
        equal_nan=False,
    )
    candidate = (
        ratio_valid
        & (change_power == vwap_power)
        & (np.abs(change_power) >= 1)
        & (np.abs(change_log10 - change_power) <= scale_log10_tolerance)
        & (np.abs(vwap_log10 - vwap_power) <= scale_log10_tolerance)
        & percent_match
    )

    positions = np.flatnonzero(candidate)
    candidates = pd.DataFrame(
        {
            "symbol": symbol.iloc[positions].astype(str).to_numpy(),
            "date": dates.iloc[positions].to_numpy(dtype="datetime64[ns]"),
            "power": change_power[positions].astype(np.int16),
            "change_ratio": change_ratio[positions],
            "vwap_ratio": vwap_ratio[positions],
            "expected_change_percent": expected_percent[positions],
            "provider_change_percent": change_percent[positions],
        }
    )
    nonpositive_detail = structural_detail(nonpositive)
    order_detail = structural_detail(order_bad)
    summary = {
        "rows": int(len(frame)),
        "invalid_dates": int(dates.isna().sum()),
        "empty_symbols": int(empty_symbol.sum()),
        "duplicate_key_rows": int(duplicate_key.sum()),
        "finite_ohlc_rows": int(finite_ohlc.sum()),
        "nonpositive_ohlc_rows": int(nonpositive.sum()),
        "nonpositive_ohlc_symbol_counts": nonpositive_detail["symbol_counts"],
        "nonpositive_ohlc_samples": nonpositive_detail["samples"],
        "ohlc_order_violation_rows": int(order_bad.sum()),
        "ohlc_order_violation_symbol_counts": order_detail["symbol_counts"],
        "ohlc_order_violation_samples": order_detail["samples"],
        "joint_decimal_scale_candidate_rows": int(candidate.sum()),
        "joint_decimal_scale_candidate_symbols": int(
            candidates["symbol"].nunique()
        ),
    }
    return summary, candidates


def _candidate_summary(
    candidates: pd.DataFrame,
    *,
    minimum_rows: int,
    samples_per_symbol: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    persistent: list[dict[str, Any]] = []
    low_count: list[dict[str, Any]] = []
    if candidates.empty:
        return persistent, low_count
    for symbol, group in candidates.groupby("symbol", sort=True):
        ordered = group.sort_values("date")
        power_counts = {
            str(int(power)): int(count)
            for power, count in ordered["power"].value_counts().sort_index().items()
        }
        samples = [
            {
                "date": pd.Timestamp(row.date).strftime("%Y-%m-%d"),
                "power": int(row.power),
                "change_ratio": float(row.change_ratio),
                "vwap_ratio": float(row.vwap_ratio),
            }
            for row in ordered.head(samples_per_symbol).itertuples(index=False)
        ]
        item = {
            "symbol": str(symbol),
            "classification": (
                KNOWN_CONFIRMED.get(str(symbol), "candidate_requires_reconciliation")
            ),
            "candidate_rows": int(len(ordered)),
            "first_date": pd.Timestamp(ordered["date"].min()).strftime("%Y-%m-%d"),
            "last_date": pd.Timestamp(ordered["date"].max()).strftime("%Y-%m-%d"),
            "power_counts": power_counts,
            "samples": samples,
        }
        (persistent if len(ordered) >= minimum_rows else low_count).append(item)
    persistent.sort(key=lambda item: (-item["candidate_rows"], item["symbol"]))
    low_count.sort(key=lambda item: (-item["candidate_rows"], item["symbol"]))
    return persistent, low_count


def scan_dataset(
    dataset_dir: str | Path,
    *,
    start_year: int | None = None,
    end_year: int | None = None,
    minimum_rows: int = 5,
    samples_per_symbol: int = 3,
) -> dict[str, Any]:
    """Scan top-level annual parquet partitions without touching symbol cache."""
    dataset_dir = Path(dataset_dir)
    partitions: list[tuple[int, Path]] = []
    for path in sorted(dataset_dir.glob("[0-9][0-9][0-9][0-9].parquet")):
        year = int(path.stem)
        if start_year is not None and year < start_year:
            continue
        if end_year is not None and year > end_year:
            continue
        partitions.append((year, path))
    if not partitions:
        raise FileNotFoundError(f"no annual parquet partitions under {dataset_dir}")

    partition_reports: list[dict[str, Any]] = []
    candidate_parts: list[pd.DataFrame] = []
    read_errors: list[dict[str, str]] = []
    for year, path in partitions:
        try:
            frame = pd.read_parquet(path)
            summary, candidates = audit_frame(frame)
        except Exception as exc:  # noqa: BLE001 - report every bad partition
            read_errors.append(
                {
                    "year": str(year),
                    "path": str(path),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            continue
        partition_reports.append({"year": year, "path": str(path), **summary})
        if not candidates.empty:
            candidate_parts.append(candidates)

    all_candidates = (
        pd.concat(candidate_parts, ignore_index=True)
        if candidate_parts
        else pd.DataFrame(columns=(
            "symbol", "date", "power", "change_ratio", "vwap_ratio",
            "expected_change_percent", "provider_change_percent",
        ))
    )
    persistent, low_count = _candidate_summary(
        all_candidates,
        minimum_rows=minimum_rows,
        samples_per_symbol=samples_per_symbol,
    )
    structural_keys = (
        "invalid_dates",
        "empty_symbols",
        "duplicate_key_rows",
        "nonpositive_ohlc_rows",
        "ohlc_order_violation_rows",
    )
    structural = {
        key: sum(int(item[key]) for item in partition_reports)
        for key in structural_keys
    }
    nonpositive_counts: Counter[str] = Counter()
    order_counts: Counter[str] = Counter()
    nonpositive_samples: list[dict[str, Any]] = []
    order_samples: list[dict[str, Any]] = []
    for item in partition_reports:
        nonpositive_counts.update(item["nonpositive_ohlc_symbol_counts"])
        order_counts.update(item["ohlc_order_violation_symbol_counts"])
        if len(nonpositive_samples) < 20:
            nonpositive_samples.extend(
                item["nonpositive_ohlc_samples"][:20 - len(nonpositive_samples)]
            )
        if len(order_samples) < 20:
            order_samples.extend(
                item["ohlc_order_violation_samples"][:20 - len(order_samples)]
            )
    structural_findings = {
        "nonpositive_ohlc": {
            "affected_symbols": len(nonpositive_counts),
            "top_symbol_counts": dict(nonpositive_counts.most_common(50)),
            "samples": nonpositive_samples,
        },
        "ohlc_order_violation": {
            "affected_symbols": len(order_counts),
            "top_symbol_counts": dict(order_counts.most_common(50)),
            "samples": order_samples,
        },
    }
    has_structural = any(structural.values())
    status = (
        "FAIL"
        if read_errors
        else "WARN"
        if has_structural or persistent or low_count
        else "PASS"
    )
    return {
        "schema": "aqh.fmp.eod_integrity_audit.v1",
        "generated_at": datetime.now().astimezone().isoformat(),
        "status": status,
        "dataset_dir": str(dataset_dir.resolve()),
        "years": [year for year, _ in partitions],
        "method": {
            "candidate_rule": (
                "change/(close-open) and vwap/OHLC4 share the same non-zero "
                "integer 10^k scale, while changePercent agrees with OHLC"
            ),
            "scale_log10_tolerance": 0.08,
            "percent_rtol": 0.02,
            "percent_atol": 0.02,
            "minimum_persistent_rows": minimum_rows,
            "automatic_repair": False,
            "automatic_exclusion": False,
            "confirmation_required": (
                "full/nominal ratio + split events + dividend scale + "
                "authoritative external price anchor"
            ),
        },
        "summary": {
            "partitions_requested": len(partitions),
            "partitions_scanned": len(partition_reports),
            "rows": sum(int(item["rows"]) for item in partition_reports),
            "candidate_rows": int(len(all_candidates)),
            "candidate_symbols": int(all_candidates["symbol"].nunique()),
            "persistent_candidate_symbols": len(persistent),
            "low_count_candidate_symbols": len(low_count),
            **structural,
            "read_errors": len(read_errors),
            "nonpositive_ohlc_symbols": len(nonpositive_counts),
            "ohlc_order_violation_symbols": len(order_counts),
        },
        "known_confirmed": KNOWN_CONFIRMED,
        "persistent_candidates": persistent,
        "low_count_candidates": low_count,
        "partition_reports": partition_reports,
        "structural_findings": structural_findings,
        "read_errors": read_errors,
    }


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.write_bytes(
        json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    )
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    parser.add_argument("--report-root", type=Path, default=DEFAULT_REPORT_ROOT)
    parser.add_argument("--start-year", type=int)
    parser.add_argument("--end-year", type=int)
    parser.add_argument("--minimum-rows", type=int, default=5)
    parser.add_argument("--samples-per-symbol", type=int, default=3)
    parser.add_argument("--fail-on-findings", action="store_true")
    args = parser.parse_args(argv)
    if args.start_year and args.end_year and args.end_year < args.start_year:
        parser.error("--end-year must be >= --start-year")
    if args.minimum_rows < 1 or args.samples_per_symbol < 1:
        parser.error("--minimum-rows and --samples-per-symbol must be positive")

    report = scan_dataset(
        args.dataset_dir,
        start_year=args.start_year,
        end_year=args.end_year,
        minimum_rows=args.minimum_rows,
        samples_per_symbol=args.samples_per_symbol,
    )
    stamp = pd.Timestamp(report["generated_at"]).strftime("%Y%m%d_%H%M%S")
    report_path = args.report_root / f"fmp_eod_integrity_{stamp}.json"
    _atomic_write_json(report_path, report)
    print(
        json.dumps(
            {
                "status": report["status"],
                **report["summary"],
                "report": str(report_path),
                "persistent_candidates": [
                    item["symbol"] for item in report["persistent_candidates"]
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 2 if args.fail_on_findings and report["status"] != "PASS" else 0


if __name__ == "__main__":
    raise SystemExit(main())
