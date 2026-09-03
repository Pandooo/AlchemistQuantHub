"""Outlier diagnostics for WHF HF_PRICE_SPIKE_MOMENT_STD_5 candidate.

This research-local script is read-only with respect to AQH data layers: it
uses the frozen manual 1min raw bundle to rebuild the best known candidate,
reads legacy smoke anchors from ~/Downloads/trans, and writes only audit
CSV/JSON artifacts under the research exploration directory. It does not write
matrix or cache files.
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
)
from smoke_audit import (
    SMOKE_GATE_DEFAULT,
    outlier_diagnostics,
    parse_outlier_drops,
    read_legacy_series,
)


PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECT = PROJECT_ROOT / "factor/research/panyue/legacy_whf_factors_daily"
FACTOR_CODE = "HF_PRICE_SPIKE_MOMENT_STD_5_SLHTZB"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit WHF HF_PRICE_SPIKE_MOMENT_STD_5 candidate outlier sensitivity.",
    )
    parser.add_argument("--dates", nargs="*", default=None, help="Target dates YYYYMMDD.")
    parser.add_argument("--scope", default="n_raw", choices=["n_raw"], help="Legacy smoke scope.")
    parser.add_argument("--lookback", type=int, default=5, help="Legacy lookback days.")
    parser.add_argument(
        "--day-selection",
        nargs="+",
        default=["last_n"],
        choices=["last_n", "legacy_plus10", "bday_closed_range"],
        help="Raw-day selection candidates to audit.",
    )
    parser.add_argument("--session-start", type=int, default=93500, help="Intraday spike window start.")
    parser.add_argument("--session-end", type=int, default=150000, help="Intraday spike window end.")
    parser.add_argument("--future-window", type=int, default=5, help="Future volatility rolling window.")
    parser.add_argument("--future-shift", type=int, default=-5, help="Future volatility shift.")
    parser.add_argument(
        "--threshold-multiplier",
        type=float,
        default=1.0,
        help="Multiplier k in price_diff > mean + k * std.",
    )
    parser.add_argument(
        "--fillna-zero",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Whether to fill missing signal prices with 0 before diff, matching legacy default.",
    )
    parser.add_argument(
        "--agg-ddof",
        type=int,
        default=1,
        choices=[0, 1],
        help="Cross-day std ddof for HF_PRICE_SPIKE_MOMENT_STD_5.",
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


def _target_dates(scope: str) -> list[str]:
    scope_dir = Path.home() / "Downloads/trans" / FACTOR_CODE / scope
    if not scope_dir.is_dir():
        raise FileNotFoundError(scope_dir)
    return sorted(path.stem for path in scope_dir.glob("*.csv"))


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
    if day_selection == "legacy_plus10":
        return _legacy_plus10_days(all_days, compact, lookback)
    if day_selection == "bday_closed_range":
        return _bday_closed_range_days(all_days, compact, lookback)
    raise ValueError(f"unsupported day_selection: {day_selection}")


class PriceSpikeCache(DailyMinuteCache):
    def __init__(
        self,
        *,
        session_start: int,
        session_end: int,
        future_window: int,
        future_shift: int,
        threshold_multiplier: float,
        fillna_zero: bool,
    ) -> None:
        super().__init__()
        self.session_start = session_start
        self.session_end = session_end
        self.future_window = future_window
        self.future_shift = future_shift
        self.threshold_multiplier = threshold_multiplier
        self.fillna_zero = fillna_zero
        self.price_scores: dict[str, pd.Series] = {}

    def price_spike_score(self, compact: str) -> pd.Series:
        cached = self.price_scores.get(compact)
        if cached is not None:
            return cached
        data = self.load_raw(compact)
        signal = data.pivot(index="time", columns="stock_code", values="close")
        signal = signal.loc[self.session_start:self.session_end]
        if self.fillna_zero:
            signal = signal.fillna(0.0)
        signal_diff = (signal - signal.shift(1)).dropna()
        threshold = signal_diff.mean() + self.threshold_multiplier * signal_diff.std()
        indicator = (signal_diff > threshold).astype(float).replace(0.0, pd.NA)
        close = data.pivot(index="time", columns="stock_code", values="close")
        ret = (close / close.shift(1) - 1.0).dropna(how="all")
        future_vol = ret.rolling(self.future_window).std().shift(self.future_shift).dropna(how="all")
        selected = (future_vol * indicator).mean()
        out = selected - selected.median()
        out.index = out.index.astype(str)
        self.price_scores[compact] = out
        return out


def build_candidate_frame(
    *,
    cache: PriceSpikeCache,
    all_days: list[str],
    dates: list[str],
    lookback: int,
    day_selection: str,
    agg_ddof: int,
) -> pd.DataFrame:
    rows: dict[str, pd.Series] = {}
    for compact in dates:
        raw_days = _selected_days(all_days, compact, lookback, day_selection)
        daily = [
            cache.price_spike_score(raw_day).rename(raw_day)
            for raw_day in raw_days
        ]
        frame = pd.concat(daily, axis=1)
        rows[_compact_to_iso(compact)] = frame.std(axis=1, ddof=agg_ddof)
    matrix = pd.DataFrame.from_dict(rows, orient="index")
    matrix.index = pd.Index(matrix.index, name="date")
    matrix.columns = pd.Index(matrix.columns.astype(str), name="symbol")
    return matrix.sort_index().sort_index(axis=1)


def audit_pair(
    *,
    candidate: pd.Series,
    compact_date: str,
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
    dates = _normalize_dates(args.dates or _target_dates(args.scope))
    if not dates:
        raise ValueError("no target dates")
    outlier_drops = parse_outlier_drops(args.outlier_drops)
    all_days = _available_raw_days()
    cache = PriceSpikeCache(
        session_start=args.session_start,
        session_end=args.session_end,
        future_window=args.future_window,
        future_shift=args.future_shift,
        threshold_multiplier=args.threshold_multiplier,
        fillna_zero=args.fillna_zero,
    )
    results: list[dict[str, Any]] = []

    total = len(args.day_selection) * len(dates)
    done = 0
    started_all = time.perf_counter()
    for day_selection in args.day_selection:
        started = time.perf_counter()
        try:
            frame = build_candidate_frame(
                cache=cache,
                all_days=all_days,
                dates=dates,
                lookback=args.lookback,
                day_selection=day_selection,
                agg_ddof=args.agg_ddof,
            )
        except Exception as exc:  # noqa: BLE001 - keep audit rows explicit.
            for compact in dates:
                done += 1
                results.append({
                    "factor_code": FACTOR_CODE,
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
                    compact_date=compact,
                    scope=args.scope,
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
                    "factor_code": FACTOR_CODE,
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
                f"[{done}/{total}] {FACTOR_CODE} {day_selection} {compact} "
                f"{row['status']} corr={row['corr']} best_drop={row['best_drop_mode']}:"
                f"{row['best_drop_n']}->{row['best_drop_corr']}",
                flush=True,
            )

    selection_part = "-".join(args.day_selection)
    out_prefix = args.out_prefix or str(
        PROJECT / "exploration" / f"hf_price_spike_std_outlier_audit_{args.scope}_{selection_part}"
    )
    write_outputs(results, out_prefix)
    print("results_csv", f"{out_prefix}.csv")
    print("results_json", f"{out_prefix}.json")
    print("elapsed_sec", round(time.perf_counter() - started_all, 3))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
