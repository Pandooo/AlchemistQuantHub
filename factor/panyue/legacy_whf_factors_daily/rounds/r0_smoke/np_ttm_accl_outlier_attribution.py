"""PIT attribution for NP_TTM_ACCL outlier smoke failures.

This script is research-local evidence for the WHF F2 migration. It consumes
only matrix data through MatrixAdapter, preserves physical PIT history with
load_frame(), and writes CSV/JSON artifacts under exploration/.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_core.data.matrix import MatrixAdapter


PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECT = PROJECT_ROOT / "factor/research/panyue/legacy_whf_factors_daily"
AUDIT_CSV = PROJECT / "exploration/growth_formula_outlier_audit_n_raw.csv"

FACTOR_CODE = "NP_TTM_ACCL_SLHTZB"
RQ_CUM_NP = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
RQ_DIRECT_TTM = "ricequant_cn_eq_stock_fin_is_all_np_parent_company_ownersTTM"
RQ_DAILY_TTM = "ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0"
RQ_EXPRESS_NP = "ricequant_cn_eq_stock_performance_event_np_parent_owners"
GILD_EXPRESS_NP = "gild_cn_eq_stock_express_event_npparentcompanyowners"
WIND_TTM_NP = "wind_cn_eq_stock_fininfo_is_ttm_net_profit"
WIND_VAL_TTM_NP = "wind_cn_eq_stock_valinfo_1d_net_profit_parent_comp_ttm"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Attribute WHF NP_TTM_ACCL top residuals to PIT report-period data.",
    )
    parser.add_argument("--dates", nargs="*", default=None, help="Dates YYYYMMDD/YYYY-MM-DD.")
    parser.add_argument("--top-n", type=int, default=12, help="Top residual symbols per date.")
    parser.add_argument("--extra-symbols", nargs="*", default=None, help="Additional symbols.")
    parser.add_argument("--out-prefix", default="", help="Output prefix without extension.")
    return parser.parse_args()


def normalize_date(text: str) -> str:
    compact = text.replace("-", "")
    if len(compact) != 8 or not compact.isdigit():
        raise ValueError(f"date must be YYYYMMDD or YYYY-MM-DD, got {text!r}")
    return compact


def iso_date(compact: str) -> str:
    return f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"


def load_audit_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with AUDIT_CSV.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("factor_code") != FACTOR_CODE:
                continue
            parsed = dict(row)
            for key in ("corr", "mae", "threshold", "best_drop_corr", "best_drop_delta"):
                parsed[key] = float(parsed[key]) if parsed.get(key) not in ("", None) else math.nan
            for key in ("n_common", "n_valid", "aqh_nan", "legacy_nan", "best_drop_n"):
                parsed[key] = int(float(parsed[key])) if parsed.get(key) not in ("", None) else 0
            parsed["top_outliers"] = json.loads(parsed.get("top_outliers_json") or "[]")
            rows.append(parsed)
    return rows


def selected_dates(rows: list[dict[str, Any]], requested: list[str] | None) -> list[str]:
    if requested:
        return sorted({normalize_date(text) for text in requested})
    return sorted(
        {
            str(row["date"])
            for row in rows
            if row.get("status") == "fail" and math.isfinite(float(row.get("corr", math.nan)))
        }
    )


def selected_symbols(
    rows: list[dict[str, Any]],
    dates: list[str],
    *,
    top_n: int,
    extra_symbols: list[str] | None,
) -> tuple[dict[str, list[str]], list[str]]:
    by_date: dict[str, list[str]] = {}
    all_symbols: list[str] = []
    seen_all: set[str] = set()
    extra = [str(symbol) for symbol in (extra_symbols or [])]
    for row in rows:
        date = str(row["date"])
        if date not in dates:
            continue
        symbols: list[str] = []
        seen: set[str] = set()
        for item in row["top_outliers"][: max(top_n, 0)]:
            symbol = str(item["symbol"])
            if symbol not in seen:
                symbols.append(symbol)
                seen.add(symbol)
        for symbol in extra:
            if symbol not in seen:
                symbols.append(symbol)
                seen.add(symbol)
        by_date[date] = symbols
        for symbol in symbols:
            if symbol not in seen_all:
                all_symbols.append(symbol)
                seen_all.add(symbol)
    return by_date, all_symbols


def _symbol_records(frame: pd.DataFrame, symbol: str, T: pd.Timestamp) -> list[dict[str, Any]]:
    if symbol not in frame.columns:
        return []
    series = pd.to_numeric(frame[symbol], errors="coerce").dropna()
    if series.empty:
        return []
    records: list[dict[str, Any]] = []
    if isinstance(series.index, pd.MultiIndex) and series.index.nlevels == 2:
        index = series.index
        ann = pd.to_datetime(index.get_level_values("ann_date"), errors="coerce")
        visible = series[ann <= T]
        if visible.empty:
            return []
        visible = visible.sort_index(kind="mergesort")
        for biz_date, values in visible.groupby(level="biz_date", sort=True):
            last = values.iloc[-1]
            last_index = values.index[-1]
            records.append(
                {
                    "ann_date": str(pd.Timestamp(last_index[0]).date()),
                    "biz_date": str(pd.Timestamp(biz_date).date()),
                    "value": float(last),
                }
            )
    else:
        idx = pd.to_datetime(series.index, errors="coerce")
        visible = series[idx <= T]
        if visible.empty:
            return []
        visible.index = pd.DatetimeIndex(pd.to_datetime(visible.index), name="biz_date")
        visible = visible.sort_index(kind="mergesort")
        for biz_date, value in visible.items():
            records.append(
                {
                    "ann_date": str(pd.Timestamp(biz_date).date()),
                    "biz_date": str(pd.Timestamp(biz_date).date()),
                    "value": float(value),
                }
            )
    records.sort(key=lambda item: item["biz_date"])
    return records


def _latest(records: list[dict[str, Any]], offset: int) -> tuple[float, pd.Timestamp | None, dict[str, Any] | None]:
    if len(records) <= offset:
        return math.nan, None, None
    record = records[-1 - offset]
    return float(record["value"]), pd.Timestamp(record["biz_date"]), record


def _ttm_from_cumulative(records: list[dict[str, Any]], offset: int) -> tuple[float, list[dict[str, Any]]]:
    vals: list[float] = []
    dates: list[pd.Timestamp | None] = []
    used: list[dict[str, Any]] = []
    for idx in range(offset, offset + 7):
        value, report_date, record = _latest(records, idx)
        vals.append(value)
        dates.append(report_date)
        if record is not None:
            used.append({**record, "source_offset": idx})
    if dates[0] is None:
        return math.nan, used
    q0 = 0.0 if math.isnan(vals[0]) else vals[0]
    q1, q2, q3, q4, q5, q6 = vals[1:]
    missing = [math.isnan(value) for value in vals]
    mmdd = dates[0].month * 100 + dates[0].day
    out = math.nan

    if mmdd == 331:
        q4_filled = q4
        q1_filled = q1
        if missing[4]:
            q4_filled = q3 / 2.0
        if missing[4] and missing[3]:
            q4_filled = q2 / 3.0
        if missing[4] and missing[3] and missing[2]:
            q4_filled = q1 / 4.0
        if missing[1]:
            q1_filled = q2 / 3.0 * 4.0
        if missing[1] and missing[2]:
            q1_filled = q3 * 2.0
        if missing[1] and missing[2] and missing[3]:
            q1_filled = q4 * 4.0
        if missing[1] and missing[2] and missing[3] and missing[4]:
            q1_filled = q0 * 4.0
            q4_filled = q0
        out = q0 + q1_filled - q4_filled
    elif mmdd == 630:
        q4_filled = q4
        q2_filled = q2
        if missing[4]:
            q4_filled = q3 / 3.0 * 2.0
        if missing[4] and missing[3]:
            q4_filled = q5 * 2.0
        if missing[4] and missing[3] and missing[5]:
            q4_filled = q2 / 2.0
        if missing[2]:
            q2_filled = q3 / 3.0 * 4.0
        if missing[2] and missing[3]:
            q2_filled = q4 * 2.0
        if missing[2] and missing[3] and missing[4]:
            q2_filled = q5 * 4.0
        if missing[2] and missing[3] and missing[4] and missing[5]:
            q2_filled = q0 * 2.0
            q4_filled = q0
        out = q0 + q2_filled - q4_filled
    elif mmdd == 930:
        q4_filled = q4
        q3_filled = q3
        if missing[4]:
            q4_filled = q3 / 4.0 * 3.0
        if missing[4] and missing[3]:
            q4_filled = q5 / 2.0 * 3.0
        if missing[4] and missing[3] and missing[5]:
            q4_filled = q6 * 3.0
        if missing[3]:
            q3_filled = q4 / 3.0 * 4.0
        if missing[3] and missing[4]:
            q3_filled = q5 * 2.0
        if missing[3] and missing[4] and missing[5]:
            q3_filled = q6 * 4.0
        if missing[3] and missing[4] and missing[5] and missing[6]:
            q3_filled = q0 / 3.0 * 4.0
            q4_filled = q0
        out = q0 + q3_filled - q4_filled
    elif mmdd == 1231:
        out = q0
    return (out if math.isfinite(out) else math.nan), used


def _accl(values: list[float]) -> float:
    y = np.asarray(values, dtype="float64")
    if not np.isfinite(y).all():
        return math.nan
    x = np.array([[1.0, 1.0], [2.0, 4.0], [3.0, 9.0], [4.0, 16.0]], dtype="float64")
    x_std = (x - x.mean(axis=0)) / x.std(axis=0, ddof=0)
    x_aug = np.column_stack([np.ones(x_std.shape[0]), x_std])
    y_std = y.std(ddof=0)
    y_z = np.zeros_like(y)
    if y_std > 0.0:
        y_z = (y - y.mean()) / y_std
    beta = np.linalg.pinv(x_aug) @ y_z
    return float(beta[-1])


def _direct_ttm_accl(records: list[dict[str, Any]]) -> tuple[float, list[dict[str, Any]]]:
    values: list[float] = []
    used: list[dict[str, Any]] = []
    for offset in (3, 2, 1, 0):
        value, _, record = _latest(records, offset)
        values.append(value)
        if record is not None:
            used.append({**record, "source_offset": offset})
    return _accl(values), used


def _cum_ttm_accl(records: list[dict[str, Any]]) -> tuple[float, list[float], list[dict[str, Any]]]:
    values: list[float] = []
    used_by_ttm: list[dict[str, Any]] = []
    for offset in (3, 2, 1, 0):
        value, used = _ttm_from_cumulative(records, offset)
        values.append(value)
        used_by_ttm.append(
            {
                "ttm_offset": offset,
                "ttm_value": value,
                "records": used,
            }
        )
    return _accl(values), values, used_by_ttm


def _latest_daily_value(records: list[dict[str, Any]], T: pd.Timestamp) -> float:
    for record in reversed(records):
        if pd.Timestamp(record["biz_date"]) <= T:
            return float(record["value"])
    return math.nan


def _compact_records(records: list[dict[str, Any]], *, tail: int = 12) -> list[dict[str, Any]]:
    return records[-tail:]


def _audit_lookup(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    lookup: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        date = str(row["date"])
        for item in row["top_outliers"]:
            lookup[(date, str(item["symbol"]))] = item
    return lookup


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def main() -> None:
    args = parse_args()
    audit_rows = load_audit_rows()
    dates = selected_dates(audit_rows, args.dates)
    by_date, all_symbols = selected_symbols(
        audit_rows,
        dates,
        top_n=args.top_n,
        extra_symbols=args.extra_symbols,
    )
    if not dates:
        raise SystemExit("no target dates")
    if not all_symbols:
        raise SystemExit("no target symbols")

    adapter = MatrixAdapter(code_style="wind", auto_update=False)
    frames = {
        "rq_cum_np": adapter.load_frame(RQ_CUM_NP, columns=all_symbols, warn_stale=False),
        "rq_direct_ttm": adapter.load_frame(RQ_DIRECT_TTM, columns=all_symbols, warn_stale=False),
        "rq_daily_ttm": adapter.load_frame(RQ_DAILY_TTM, columns=all_symbols, warn_stale=False),
        "rq_express_np": adapter.load_frame(RQ_EXPRESS_NP, columns=all_symbols, warn_stale=False),
        "gild_express_np": adapter.load_frame(GILD_EXPRESS_NP, columns=all_symbols, warn_stale=False),
        "wind_ttm_np": adapter.load_frame(WIND_TTM_NP, columns=all_symbols, warn_stale=False),
        "wind_val_ttm_np": adapter.load_frame(WIND_VAL_TTM_NP, columns=all_symbols, warn_stale=False),
    }

    audit = _audit_lookup(audit_rows)
    records_cache: dict[tuple[str, str, str], list[dict[str, Any]]] = {}

    def records(source: str, symbol: str, T: pd.Timestamp) -> list[dict[str, Any]]:
        key = (source, symbol, str(T.date()))
        cached = records_cache.get(key)
        if cached is not None:
            return cached
        out = _symbol_records(frames[source], symbol, T)
        records_cache[key] = out
        return out

    detail_rows: list[dict[str, Any]] = []
    for compact in dates:
        T = pd.Timestamp(iso_date(compact))
        for symbol in by_date.get(compact, []):
            audit_item = audit.get((compact, symbol), {})
            rq_cum_records = records("rq_cum_np", symbol, T)
            rq_direct_records = records("rq_direct_ttm", symbol, T)
            wind_ttm_records = records("wind_ttm_np", symbol, T)
            rq_daily_records = records("rq_daily_ttm", symbol, T)
            wind_val_records = records("wind_val_ttm_np", symbol, T)
            rq_express_records = records("rq_express_np", symbol, T)
            gild_express_records = records("gild_express_np", symbol, T)

            rq_cum_accl, rq_cum_ttm_values, rq_cum_used = _cum_ttm_accl(rq_cum_records)
            rq_direct_accl, rq_direct_used = _direct_ttm_accl(rq_direct_records)
            wind_ttm_accl, wind_ttm_used = _direct_ttm_accl(wind_ttm_records)
            detail_rows.append(
                {
                    "factor_code": FACTOR_CODE,
                    "date": compact,
                    "symbol": symbol,
                    "aqh": audit_item.get("aqh", math.nan),
                    "legacy": audit_item.get("legacy", math.nan),
                    "diff": audit_item.get("diff", math.nan),
                    "abs_diff": audit_item.get("abs_diff", math.nan),
                    "rq_cum_np_accl": rq_cum_accl,
                    "rq_direct_ttm_accl": rq_direct_accl,
                    "wind_ttm_accl": wind_ttm_accl,
                    "rq_daily_ttm_at_T": _latest_daily_value(rq_daily_records, T),
                    "wind_val_ttm_at_T": _latest_daily_value(wind_val_records, T),
                    "rq_cum_ttm_values_json": _json(rq_cum_ttm_values),
                    "rq_cum_used_json": _json(rq_cum_used),
                    "rq_direct_ttm_used_json": _json(rq_direct_used),
                    "wind_ttm_used_json": _json(wind_ttm_used),
                    "rq_express_records_json": _json(_compact_records(rq_express_records)),
                    "gild_express_records_json": _json(_compact_records(gild_express_records)),
                    "rq_cum_records_tail_json": _json(_compact_records(rq_cum_records)),
                    "rq_direct_ttm_records_tail_json": _json(_compact_records(rq_direct_records)),
                    "wind_ttm_records_tail_json": _json(_compact_records(wind_ttm_records)),
                }
            )

    sign_counts = Counter()
    rq_direct_close = 0
    wind_direct_close = 0
    compared_direct = 0
    compared_wind = 0
    for row in detail_rows:
        aqh = float(row["aqh"])
        rq_cum = float(row["rq_cum_np_accl"])
        rq_direct = float(row["rq_direct_ttm_accl"])
        wind_direct = float(row["wind_ttm_accl"])
        legacy = float(row["legacy"])
        if math.isfinite(aqh) and math.isfinite(rq_cum):
            sign_counts[f"aqh_vs_rq_cum_{np.sign(aqh) == np.sign(rq_cum)}"] += 1
        if math.isfinite(aqh) and math.isfinite(legacy):
            sign_counts[f"aqh_vs_legacy_{np.sign(aqh) == np.sign(legacy)}"] += 1
        if math.isfinite(rq_direct):
            compared_direct += 1
            if math.isfinite(aqh) and abs(rq_direct - aqh) <= 1e-8:
                rq_direct_close += 1
        if math.isfinite(wind_direct):
            compared_wind += 1
            if math.isfinite(aqh) and abs(wind_direct - aqh) <= 0.25:
                wind_direct_close += 1

    summary = {
        "factor_code": FACTOR_CODE,
        "dates": dates,
        "top_n": args.top_n,
        "n_symbols_total": len(all_symbols),
        "n_rows": len(detail_rows),
        "sources": {
            "rq_cumulative_np": RQ_CUM_NP,
            "rq_direct_ttm": RQ_DIRECT_TTM,
            "rq_daily_ttm": RQ_DAILY_TTM,
            "rq_express_np": RQ_EXPRESS_NP,
            "gild_express_np": GILD_EXPRESS_NP,
            "wind_ttm_np": WIND_TTM_NP,
            "wind_val_ttm_np": WIND_VAL_TTM_NP,
        },
        "sign_counts": dict(sign_counts),
        "rq_direct_exact_matches_aqh": rq_direct_close,
        "rq_direct_comparable_rows": compared_direct,
        "wind_direct_close_to_aqh_025": wind_direct_close,
        "wind_direct_comparable_rows": compared_wind,
        "interpretation": (
            "RQ cumulative PIT reconstruction is the formal candidate source. "
            "RQ direct TTM, RQ/Gild express, and Wind TTM/valuation columns are "
            "diagnostic cross-checks only; Wind financial fields are not used as "
            "formal computation inputs for this F2 factor."
        ),
    }

    prefix = args.out_prefix or "np_ttm_accl_outlier_attribution"
    out_csv = PROJECT / "exploration" / f"{prefix}.csv"
    out_json = PROJECT / "exploration" / f"{prefix}.json"
    pd.DataFrame(detail_rows).to_csv(out_csv, index=False)
    out_json.write_bytes(
        json.dumps(
            {
                "summary": summary,
                "rows": detail_rows,
            },
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
    )
    print(f"wrote {out_csv}")
    print(f"wrote {out_json}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
