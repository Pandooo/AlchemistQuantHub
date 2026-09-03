"""Outlier diagnostics for WHF PEPS_ADJUST_RETURN_3M.

The script is research-local and read-only for AQH data layers. It reuses the
GoGoal EPS-adjust owner pipeline loaders, rebuilds the current best
PEPS_ADJUST_RETURN_3M candidate in memory, compares it with legacy smoke
anchors, and writes only audit CSV/JSON artifacts under exploration/.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from data.pipeline.sources.gogoal.cn_eq_stock_eps_adjust import (
    build_eps_adjust_temp_matrices as eps_pipe,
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
FACTOR_CODE = "PEPS_ADJUST_RETURN_3M_SLHTZB"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit PEPS_ADJUST_RETURN_3M outlier sensitivity.",
    )
    parser.add_argument("--dates", nargs="*", default=None, help="Target dates YYYYMMDD.")
    parser.add_argument("--scope", default="n_raw", choices=["n_raw"], help="Legacy smoke scope.")
    parser.add_argument("--min-valid", type=int, default=10, help="Minimum paired observations.")
    parser.add_argument("--window", type=int, default=63, help="Trading-session lookback window.")
    parser.add_argument(
        "--report-id-keep",
        default="first",
        choices=["first", "last"],
        help="Which report_year row to keep when report_id appears multiple times.",
    )
    parser.add_argument(
        "--year-policy",
        default="all",
        choices=["all", "most_active"],
        help="Forecast-year selection after report_id de-dup.",
    )
    parser.add_argument(
        "--exclude-current-day",
        action="store_true",
        help="Use current_create_date < T instead of <= T.",
    )
    parser.add_argument(
        "--drop-zero-before-latest",
        action="store_true",
        help="Drop zero EPS adjustments before selecting each organ's latest record.",
    )
    parser.add_argument(
        "--eps-adjust-mark-filter",
        nargs="*",
        type=int,
        default=None,
        help="Optional eps_adjust_mark values to keep, e.g. 2 3.",
    )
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


def _target_dates(scope: str) -> list[str]:
    scope_dir = TRANS_ROOT / FACTOR_CODE / scope
    if not scope_dir.is_dir():
        return []
    return sorted(path.stem for path in scope_dir.glob("*.csv"))


def _normalize_dates(date_texts: list[str]) -> list[str]:
    out: list[str] = []
    for text in date_texts:
        compact = text.replace("-", "")
        if len(compact) != 8 or not compact.isdigit():
            raise ValueError(f"date must be YYYYMMDD or YYYY-MM-DD, got {text!r}")
        out.append(compact)
    return sorted(set(out))


def _load_adjust_raw_for_audit(columns: pd.Index, *, need_eps_adjust_mark: bool) -> pd.DataFrame:
    if not need_eps_adjust_mark:
        return eps_pipe._load_adjust_raw(columns)

    raw_columns = list(eps_pipe.RAW_COLUMNS) + ["eps_adjust_mark"]
    frames: list[pd.DataFrame] = []
    for path in eps_pipe._raw_paths():
        frame = pd.read_parquet(path, columns=raw_columns)
        if not frame.empty:
            frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=raw_columns)

    raw = pd.concat(frames, ignore_index=True)
    raw["current_create_date"] = pd.to_datetime(
        raw["current_create_date"],
        errors="coerce",
    ).dt.normalize()
    raw["previous_create_date"] = pd.to_datetime(
        raw["previous_create_date"],
        errors="coerce",
    ).dt.normalize()
    raw["stock_code_wind"] = raw["stock_code"].map(eps_pipe._wind_symbol)
    column_index = {str(symbol): i for i, symbol in enumerate(columns)}
    raw["stock_idx"] = raw["stock_code_wind"].map(column_index)
    raw = raw.dropna(
        subset=[
            "current_create_date",
            "previous_create_date",
            "stock_idx",
            "report_id",
            "organ_id",
            "report_year",
            "current_forecast_eps",
            "previous_forecast_eps",
        ]
    ).copy()
    raw["stock_idx"] = raw["stock_idx"].astype("int32")
    raw["report_id"] = pd.to_numeric(raw["report_id"], errors="coerce").astype("int64")
    raw["organ_id"] = pd.to_numeric(raw["organ_id"], errors="coerce").astype("int64")
    raw["report_year_end"] = (
        pd.to_numeric(raw["report_year"], errors="coerce").astype("int32") * 10000 + 1231
    )
    raw["current_forecast_eps"] = pd.to_numeric(raw["current_forecast_eps"], errors="coerce")
    raw["previous_forecast_eps"] = pd.to_numeric(raw["previous_forecast_eps"], errors="coerce")
    raw["eps_adjust_mark"] = pd.to_numeric(raw["eps_adjust_mark"], errors="coerce")
    raw = raw.dropna(subset=["current_forecast_eps", "previous_forecast_eps"])
    raw = raw.sort_values("current_create_date").reset_index(drop=True)
    return raw[
        [
            "current_create_date",
            "previous_create_date",
            "stock_idx",
            "report_id",
            "organ_id",
            "report_year_end",
            "current_forecast_eps",
            "previous_forecast_eps",
            "eps_adjust_mark",
        ]
    ]


def _compute_adjust_return_series(
    adjust: pd.DataFrame,
    *,
    trade_date: pd.Timestamp,
    start_date: pd.Timestamp,
    latest_period: np.ndarray,
    columns: pd.Index,
    report_id_keep: str,
    year_policy: str,
    exclude_current_day: bool,
    drop_zero_before_latest: bool,
) -> pd.Series:
    right_mask = (
        adjust["current_create_date"] < trade_date
        if exclude_current_day
        else adjust["current_create_date"] <= trade_date
    )
    mask = (
        (adjust["current_create_date"] >= start_date)
        & right_mask
    )
    window = adjust.loc[mask]
    if window.empty:
        return pd.Series(dtype="float64", name=trade_date.strftime("%Y-%m-%d"))

    stock_idx = window["stock_idx"].to_numpy(dtype="int32")
    latest = latest_period[stock_idx]
    report_year_end = window["report_year_end"].to_numpy(dtype="float32")
    keep = np.isfinite(latest) & (report_year_end > latest)
    if not keep.any():
        return pd.Series(dtype="float64", name=trade_date.strftime("%Y-%m-%d"))

    data = window.loc[keep].copy()
    data = data.sort_values(["report_id", "report_year_end"]).drop_duplicates(
        "report_id",
        keep=report_id_keep,
    )

    prev = pd.to_numeric(data["previous_forecast_eps"], errors="coerce")
    curr = pd.to_numeric(data["current_forecast_eps"], errors="coerce")
    pct = (curr - prev) / prev.abs()
    pct = pct.replace([np.inf, -np.inf], np.nan)
    data = data.assign(pct_change=pct)
    data = data.dropna(subset=["pct_change"])
    if drop_zero_before_latest:
        data = data[data["pct_change"] != 0]
    if data.empty:
        return pd.Series(dtype="float64", name=trade_date.strftime("%Y-%m-%d"))

    if year_policy == "most_active":
        year_counts = (
            data.groupby(["stock_idx", "report_year_end"], observed=True)
            .size()
            .reset_index(name="report_count")
            .sort_values(["stock_idx", "report_count"])
            .drop_duplicates("stock_idx", keep="last")
        )
        data = data.merge(
            year_counts[["stock_idx", "report_year_end"]],
            on=["stock_idx", "report_year_end"],
            how="inner",
        )
        if data.empty:
            return pd.Series(dtype="float64", name=trade_date.strftime("%Y-%m-%d"))

    data = data.sort_values(
        ["stock_idx", "organ_id", "current_create_date", "previous_create_date"]
    ).drop_duplicates(["stock_idx", "organ_id"], keep="last")

    if not drop_zero_before_latest:
        data = data[data["pct_change"] != 0]
    if data.empty:
        return pd.Series(dtype="float64", name=trade_date.strftime("%Y-%m-%d"))

    grouped = data.groupby("stock_idx", observed=True)["pct_change"].median()
    symbols = columns.take(grouped.index.to_numpy(dtype="int32"))
    return pd.Series(
        grouped.to_numpy(dtype="float64"),
        index=pd.Index(symbols.astype(str), name="symbol"),
        name=trade_date.strftime("%Y-%m-%d"),
    )


def _candidate_by_date(
    dates: list[str],
    window: int,
    *,
    report_id_keep: str,
    year_policy: str,
    exclude_current_day: bool,
    drop_zero_before_latest: bool,
    eps_adjust_mark_filter: list[int] | None,
) -> dict[str, pd.Series]:
    close = eps_pipe._load_close_panel()
    trade_dates = pd.DatetimeIndex(close.index)
    columns = close.columns
    target_ts = pd.DatetimeIndex([pd.Timestamp(f"{d[:4]}-{d[4:6]}-{d[6:]}") for d in dates])
    missing = [str(ts.date()) for ts in target_ts if ts not in trade_dates]
    if missing:
        raise ValueError(f"target dates not in RQ close trading calendar: {missing[:5]}")

    print(f"loading GoGoal earnings_adjust raw for {len(columns)} symbols", flush=True)
    adjust = _load_adjust_raw_for_audit(
        columns,
        need_eps_adjust_mark=eps_adjust_mark_filter is not None,
    )
    if eps_adjust_mark_filter is not None:
        adjust = adjust[adjust["eps_adjust_mark"].isin(eps_adjust_mark_filter)].copy()
    if adjust.empty:
        raise ValueError("empty GoGoal earnings_adjust raw after normalization")
    print(f"loaded adjustment rows: {len(adjust)}", flush=True)
    print("building latest visible report-period panel for target dates", flush=True)
    periods = eps_pipe._load_report_period_values(target_ts, columns)

    out: dict[str, pd.Series] = {}
    for row_idx, (compact, trade_date) in enumerate(zip(dates, target_ts, strict=True)):
        pos = int(trade_dates.get_loc(trade_date))
        start_date = trade_dates[max(0, pos - window + 1)]
        out[compact] = _compute_adjust_return_series(
            adjust,
            trade_date=trade_date,
            start_date=start_date,
            latest_period=periods[row_idx],
            columns=columns,
            report_id_keep=report_id_keep,
            year_policy=year_policy,
            exclude_current_day=exclude_current_day,
            drop_zero_before_latest=drop_zero_before_latest,
        )
    return out


def audit_one(
    *,
    compact_date: str,
    candidate: pd.Series,
    scope: str,
    min_valid: int,
    outlier_drops: list[int],
    outlier_modes: list[str],
    outlier_top: int,
) -> dict[str, Any]:
    legacy = read_legacy_series(FACTOR_CODE, scope, compact_date)
    common = candidate.index.intersection(legacy.index)
    x = pd.to_numeric(candidate.reindex(common), errors="coerce").astype(float)
    y = pd.to_numeric(legacy.reindex(common), errors="coerce").astype(float)
    valid = x.notna() & y.notna()
    n_valid = int(valid.sum())
    corr = float(x[valid].corr(y[valid])) if n_valid >= min_valid else math.nan
    mae = float((x[valid] - y[valid]).abs().mean()) if n_valid else math.nan
    status = "pass" if n_valid >= min_valid and corr > SMOKE_GATE_DEFAULT else "fail"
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
        "factor_code": FACTOR_CODE,
        "candidate_config": "",
        "date": compact_date,
        "scope": scope,
        "status": status,
        "threshold": SMOKE_GATE_DEFAULT,
        "corr": corr,
        "mae": mae,
        "n_common": int(len(common)),
        "n_valid": n_valid,
        "aqh_nan": int(x.isna().sum()),
        "legacy_nan": int(y.isna().sum()),
        **diagnostics,
    }


def write_outputs(results: list[dict[str, Any]], out_prefix: str) -> None:
    csv_path = Path(f"{out_prefix}.csv")
    json_path = Path(f"{out_prefix}.json")
    fieldnames = [
        "factor_code",
        "candidate_config",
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
    dates = _normalize_dates(args.dates or _target_dates(args.scope))
    if not dates:
        raise ValueError("no target dates")
    outlier_drops = parse_outlier_drops(args.outlier_drops)
    started = time.perf_counter()
    candidate_config = {
        "window": args.window,
        "report_id_keep": args.report_id_keep,
        "year_policy": args.year_policy,
        "exclude_current_day": bool(args.exclude_current_day),
        "drop_zero_before_latest": bool(args.drop_zero_before_latest),
        "eps_adjust_mark_filter": args.eps_adjust_mark_filter,
    }
    candidates = _candidate_by_date(
        dates,
        args.window,
        report_id_keep=args.report_id_keep,
        year_policy=args.year_policy,
        exclude_current_day=bool(args.exclude_current_day),
        drop_zero_before_latest=bool(args.drop_zero_before_latest),
        eps_adjust_mark_filter=args.eps_adjust_mark_filter,
    )
    results: list[dict[str, Any]] = []
    for idx, compact in enumerate(dates, start=1):
        row_started = time.perf_counter()
        try:
            result = audit_one(
                compact_date=compact,
                candidate=candidates[compact],
                scope=args.scope,
                min_valid=args.min_valid,
                outlier_drops=outlier_drops,
                outlier_modes=list(args.outlier_modes),
                outlier_top=args.outlier_top,
            )
            result["candidate_config"] = json.dumps(candidate_config, ensure_ascii=False, sort_keys=True)
            result["elapsed_sec"] = round(time.perf_counter() - row_started, 3)
            result["error"] = ""
        except Exception as exc:  # noqa: BLE001 - audit rows should keep going.
            result = {
                "factor_code": FACTOR_CODE,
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
        results.append(result)
        print(
            f"[{idx}/{len(dates)}] {compact} {result['status']} "
            f"corr={result['corr']} best_drop={result['best_drop_mode']}:"
            f"{result['best_drop_n']}->{result['best_drop_corr']}",
            flush=True,
        )

    out_prefix = args.out_prefix or str(
        PROJECT / "exploration" / f"peps_adjust_return_outlier_audit_{args.scope}"
    )
    write_outputs(results, out_prefix)
    print("results_csv", f"{out_prefix}.csv")
    print("results_json", f"{out_prefix}.json")
    print("elapsed_sec", round(time.perf_counter() - started, 3))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
