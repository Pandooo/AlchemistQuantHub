"""Outlier diagnostics for WHF HF_VOL_PERIOD candidate formulas.

This research-local script is read-only with respect to AQH data layers: it
reuses the existing high-frequency candidate builder, reads legacy smoke
anchors from ~/Downloads/trans, and writes only audit CSV/JSON artifacts under
the research exploration directory. It does not write matrix or cache files.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import time
from pathlib import Path
from typing import Any

import pandas as pd

from build_hf_temp_matrices import (
    DailyMinuteCache,
    _available_raw_days,
    _bday_closed_range_days,
    _compact_to_iso,
    _last_n_days,
    build_factor_frame,
)
from smoke_audit import (
    SMOKE_GATE_DEFAULT,
    outlier_diagnostics,
    parse_outlier_drops,
    read_legacy_series,
)


PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECT = PROJECT_ROOT / "factor/research/panyue/legacy_whf_factors_daily"
TRANS_ROOT = Path.home() / "Downloads/trans"

FACTOR_SPECS: dict[str, str] = {
    "HF_VOL_PERIOD_MEAN_5_SLHTZB": "mean",
    "HF_VOL_PERIOD_STD_5_SLHTZB": "std",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit WHF HF_VOL_PERIOD candidate outlier sensitivity.",
    )
    parser.add_argument("--factor", nargs="*", default=None, help="Optional factor_code subset.")
    parser.add_argument("--dates", nargs="*", default=None, help="Target dates YYYYMMDD.")
    parser.add_argument("--scope", default="n_raw", choices=["n_raw"], help="Legacy smoke scope.")
    parser.add_argument("--lookback", type=int, default=5, help="Legacy lookback days.")
    parser.add_argument(
        "--day-selection",
        nargs="+",
        default=["last_n", "legacy_plus10", "bday_closed_range"],
        choices=["last_n", "legacy_plus10", "bday_closed_range"],
        help="Raw-day selection candidates to audit.",
    )
    parser.add_argument("--min-valid", type=int, default=10, help="Minimum paired observations.")
    parser.add_argument(
        "--outlier-drops",
        default="1,5,10,20,50,100",
        help="Comma-separated outlier counts for ablation diagnostics.",
    )
    parser.add_argument(
        "--outlier-modes",
        nargs="+",
        default=["resid", "legacy_abs", "aqh_abs"],
        choices=["resid", "legacy_abs", "aqh_abs"],
        help="Outlier ranking modes.",
    )
    parser.add_argument("--outlier-top", type=int, default=20, help="Top residual outliers to store.")
    parser.add_argument("--out-prefix", default="", help="Output prefix without extension.")
    return parser.parse_args()


def _target_dates(factors: list[str], scope: str) -> list[str]:
    dates: set[str] = set()
    for factor in factors:
        scope_dir = TRANS_ROOT / factor / scope
        if scope_dir.is_dir():
            dates.update(path.stem for path in scope_dir.glob("*.csv"))
    return sorted(dates)


def _normalize_dates(date_texts: list[str]) -> list[str]:
    out: list[str] = []
    for text in date_texts:
        compact = text.replace("-", "")
        if len(compact) != 8 or not compact.isdigit():
            raise ValueError(f"date must be YYYYMMDD or YYYY-MM-DD, got {text!r}")
        out.append(compact)
    return sorted(set(out))


def _legacy_plus10_days(all_days: list[str], compact: str, lookback: int) -> list[str]:
    end = pd.Timestamp(_compact_to_iso(compact))
    start = end - pd.offsets.BDay(lookback + 5)
    days = [
        day for day in all_days
        if start <= pd.Timestamp(_compact_to_iso(day)) <= end
    ]
    if len(days) < lookback:
        raise ValueError(f"{compact} 的 legacy_plus10 可用 manual 1min raw 交易日不足 {lookback} 个")
    return days[-lookback:]


def _selected_days(
    all_days: list[str],
    compact: str,
    lookback: int,
    day_selection: str,
) -> list[str]:
    if day_selection == "last_n":
        return _last_n_days(all_days, compact, lookback)
    if day_selection == "bday_closed_range":
        return _bday_closed_range_days(all_days, compact, lookback)
    if day_selection == "legacy_plus10":
        return _legacy_plus10_days(all_days, compact, lookback)
    raise ValueError(f"unsupported day_selection: {day_selection}")


def _build_frame_for_selection(
    *,
    cache: DailyMinuteCache,
    all_days: list[str],
    dates: list[str],
    method: str,
    lookback: int,
    day_selection: str,
) -> pd.DataFrame:
    if day_selection in {"last_n", "bday_closed_range"}:
        return build_factor_frame(
            cache=cache,
            all_days=all_days,
            dates=dates,
            kind="vol_period",
            method=method,
            lookback=lookback,
            day_selection=day_selection,
        )

    rows: dict[str, pd.Series] = {}
    for compact in dates:
        raw_days = _selected_days(all_days, compact, lookback, day_selection)
        daily = [
            cache.score("vol_period", raw_day).rename(raw_day)
            for raw_day in raw_days
        ]
        frame = pd.concat(daily, axis=1)
        if method == "mean":
            rows[_compact_to_iso(compact)] = frame.mean(axis=1)
        elif method == "std":
            rows[_compact_to_iso(compact)] = frame.std(axis=1)
        else:
            raise ValueError(f"unsupported method: {method}")
    matrix = pd.DataFrame.from_dict(rows, orient="index")
    matrix.index = pd.Index(matrix.index, name="date")
    matrix.columns = pd.Index(matrix.columns.astype(str), name="symbol")
    return matrix.sort_index().sort_index(axis=1)


def audit_pair(
    *,
    candidate: pd.Series,
    factor_code: str,
    compact_date: str,
    scope: str,
    threshold: float,
    min_valid: int,
    outlier_drops: list[int],
    outlier_modes: list[str],
    outlier_top: int,
) -> dict[str, Any]:
    legacy = read_legacy_series(factor_code, scope, compact_date)
    common = candidate.index.intersection(legacy.index)
    x = pd.to_numeric(candidate.reindex(common), errors="coerce").astype(float)
    y = pd.to_numeric(legacy.reindex(common), errors="coerce").astype(float)
    valid = x.notna() & y.notna()
    n_valid = int(valid.sum())
    corr = float(x[valid].corr(y[valid])) if n_valid >= min_valid else math.nan
    mae = float((x[valid] - y[valid]).abs().mean()) if n_valid else math.nan
    status = "pass" if n_valid >= min_valid and corr > threshold else "fail"
    if n_valid < min_valid:
        status = "too_few_valid"
    diagnostics = outlier_diagnostics(
        x,
        y,
        min_valid=min_valid,
        drops=outlier_drops,
        modes=outlier_modes,
        top_n=outlier_top,
    )
    return {
        "factor_code": factor_code,
        "date": compact_date,
        "scope": scope,
        "status": status,
        "threshold": threshold,
        "corr": corr,
        "mae": mae,
        "n_common": int(len(common)),
        "n_valid": n_valid,
        "aqh_nan": int(x.isna().sum()),
        "legacy_nan": int(y.isna().sum()),
        "best_drop_mode": diagnostics["best_drop_mode"],
        "best_drop_n": diagnostics["best_drop_n"],
        "best_drop_corr": diagnostics["best_drop_corr"],
        "best_drop_delta": diagnostics["best_drop_delta"],
        "drop_corrs_json": diagnostics["drop_corrs_json"],
        "top_outliers_json": diagnostics["top_outliers_json"],
    }


def write_outputs(results: list[dict[str, Any]], out_prefix: str) -> None:
    csv_path = Path(f"{out_prefix}.csv")
    json_path = Path(f"{out_prefix}.json")
    fieldnames = [
        "factor_code",
        "day_selection",
        "date",
        "scope",
        "status",
        "threshold",
        "corr",
        "mae",
        "n_common",
        "n_valid",
        "aqh_nan",
        "legacy_nan",
        "elapsed_sec",
        "error",
        "best_drop_mode",
        "best_drop_n",
        "best_drop_corr",
        "best_drop_delta",
        "drop_corrs_json",
        "top_outliers_json",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    json_path.write_bytes(json.dumps(results, ensure_ascii=False, indent=2).encode("utf-8"))


def main() -> int:
    args = parse_args()
    factors = sorted(args.factor or FACTOR_SPECS)
    unknown = sorted(set(factors) - set(FACTOR_SPECS))
    if unknown:
        raise ValueError(f"unsupported factor_code: {unknown}")
    dates = _normalize_dates(args.dates or _target_dates(factors, args.scope))
    if not dates:
        raise ValueError("no target dates")
    outlier_drops = parse_outlier_drops(args.outlier_drops)
    all_days = _available_raw_days()
    cache = DailyMinuteCache()
    results: list[dict[str, Any]] = []

    total = len(factors) * len(args.day_selection) * len(dates)
    done = 0
    started_all = time.perf_counter()
    for factor_code in factors:
        method = FACTOR_SPECS[factor_code]
        for day_selection in args.day_selection:
            started = time.perf_counter()
            try:
                frame = _build_frame_for_selection(
                    cache=cache,
                    all_days=all_days,
                    dates=dates,
                    method=method,
                    lookback=args.lookback,
                    day_selection=day_selection,
                )
            except Exception as exc:  # noqa: BLE001 - keep audit rows explicit.
                for compact in dates:
                    done += 1
                    results.append({
                        "factor_code": factor_code,
                        "day_selection": day_selection,
                        "date": compact,
                        "scope": args.scope,
                        "status": "error",
                        "threshold": SMOKE_GATE_DEFAULT,
                        "corr": math.nan,
                        "mae": math.nan,
                        "n_common": 0,
                        "n_valid": 0,
                        "aqh_nan": 0,
                        "legacy_nan": 0,
                        "elapsed_sec": round(time.perf_counter() - started, 3),
                        "error": f"{type(exc).__name__}: {exc}",
                        "best_drop_mode": "",
                        "best_drop_n": 0,
                        "best_drop_corr": math.nan,
                        "best_drop_delta": math.nan,
                        "drop_corrs_json": "{}",
                        "top_outliers_json": "[]",
                    })
                continue
            for compact in dates:
                done += 1
                iso = _compact_to_iso(compact)
                row_started = time.perf_counter()
                try:
                    candidate = pd.to_numeric(frame.loc[iso], errors="coerce")
                    row = audit_pair(
                        candidate=candidate,
                        factor_code=factor_code,
                        compact_date=compact,
                        scope=args.scope,
                        threshold=SMOKE_GATE_DEFAULT,
                        min_valid=args.min_valid,
                        outlier_drops=outlier_drops,
                        outlier_modes=list(args.outlier_modes),
                        outlier_top=args.outlier_top,
                    )
                    row["day_selection"] = day_selection
                    row["elapsed_sec"] = round(time.perf_counter() - row_started, 3)
                    row["error"] = ""
                except Exception as exc:  # noqa: BLE001 - audit rows should keep going.
                    row = {
                        "factor_code": factor_code,
                        "day_selection": day_selection,
                        "date": compact,
                        "scope": args.scope,
                        "status": "error",
                        "threshold": SMOKE_GATE_DEFAULT,
                        "corr": math.nan,
                        "mae": math.nan,
                        "n_common": 0,
                        "n_valid": 0,
                        "aqh_nan": 0,
                        "legacy_nan": 0,
                        "elapsed_sec": round(time.perf_counter() - row_started, 3),
                        "error": f"{type(exc).__name__}: {exc}",
                        "best_drop_mode": "",
                        "best_drop_n": 0,
                        "best_drop_corr": math.nan,
                        "best_drop_delta": math.nan,
                        "drop_corrs_json": "{}",
                        "top_outliers_json": "[]",
                    }
                results.append(row)
                print(
                    f"[{done}/{total}] {factor_code} {day_selection} {compact} "
                    f"{row['status']} corr={row['corr']} best_drop={row['best_drop_mode']}:"
                    f"{row['best_drop_n']}->{row['best_drop_corr']}",
                    flush=True,
                )

    selection_part = "-".join(args.day_selection)
    out_prefix = args.out_prefix or str(
        PROJECT / "exploration" / f"hf_vol_period_outlier_audit_{args.scope}_{selection_part}"
    )
    write_outputs(results, out_prefix)
    print("results_csv", f"{out_prefix}.csv")
    print("results_json", f"{out_prefix}.json")
    print("elapsed_sec", round(time.perf_counter() - started_all, 3))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
