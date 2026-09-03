"""
Batch 6 消融 — PEPS_ADJUST_RETURN_3M_SLHTZB

公式追溯 (consensus_forecast.py / get_peps_adjust_return_3m):
  63 trading day window of GoGoal earnings_adjust records
  Filter: current_create_date in [T-62_trade, T]
  Old WHF added: entrytime <= next_session(T) + 09:00
  Filter: report_year > latest visible formal report period
  Dedup: by report_id (keep first by report_year_end)
  Per stock: latest record per organ_id (by current_create_date, previous_create_date)
  pct_change = (current_eps - previous_eps) / abs(previous_eps)
  Remove zero adjustments
  Median of pct_change per stock

消融策略 (entrytime 于 2026-06-08 PIT patch 补入):
  v1: no_entrytime  — current_create_date only (prior best: 17/20, min=0.887)
  v2: with_entrytime — add entrytime <= next_session(T)+09:00 filter
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

PROJ = Path("/Users/panyue/Projects/AlchemistQuantHub")
LEGACY_ROOT = Path.home() / "Downloads" / "trans"
MATRIX_DIR = PROJ / ".data/matrix"
RAW_DIR = PROJ / ".data/raw/gogoal/earnings_adjust"

TEST_DATES = [
    "20150626", "20150629", "20150630", "20150701", "20150702",
    "20180626", "20180627", "20180628", "20180629", "20180702",
    "20200624", "20200629", "20200630", "20200701", "20200702",
    "20250626", "20250627", "20250630", "20250701", "20250702",
]

THRESHOLD = 0.90
WINDOW = 63

M_FORMAL_NP = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
M_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"


def load_trading_calendar():
    close = pd.read_parquet(MATRIX_DIR / f"{M_CLOSE}.parquet")
    dates = close.index.get_level_values("ann_date").unique().sort_values()
    return pd.DatetimeIndex(dates), close.columns


def load_earnings_adjust():
    frames = []
    for path in sorted(RAW_DIR.glob("*.parquet")):
        df = pd.read_parquet(path, columns=[
            "stock_code", "current_create_date", "previous_create_date",
            "report_id", "organ_id", "report_year",
            "current_forecast_eps", "previous_forecast_eps",
            "entrytime",
        ])
        frames.append(df)
    raw = pd.concat(frames, ignore_index=True)
    raw["current_create_date"] = pd.to_datetime(raw["current_create_date"], errors="coerce").dt.normalize()
    raw["previous_create_date"] = pd.to_datetime(raw["previous_create_date"], errors="coerce").dt.normalize()
    raw["entrytime"] = pd.to_datetime(raw["entrytime"], errors="coerce")
    raw["report_id"] = pd.to_numeric(raw["report_id"], errors="coerce")
    raw["organ_id"] = pd.to_numeric(raw["organ_id"], errors="coerce")
    raw["report_year"] = pd.to_numeric(raw["report_year"], errors="coerce")
    raw["current_forecast_eps"] = pd.to_numeric(raw["current_forecast_eps"], errors="coerce")
    raw["previous_forecast_eps"] = pd.to_numeric(raw["previous_forecast_eps"], errors="coerce")
    raw = raw.dropna(subset=[
        "stock_code", "current_create_date", "report_id", "organ_id",
        "report_year", "current_forecast_eps", "previous_forecast_eps",
    ])
    raw["stock_code_wind"] = raw["stock_code"].apply(_to_wind_symbol)
    raw = raw.sort_values("current_create_date").reset_index(drop=True)
    return raw


def _to_wind_symbol(code: str) -> str:
    code = str(code).strip()
    if len(code) < 6:
        code = code.zfill(6)
    if code.startswith(("6", "9")):
        return f"{code}.SH"
    return f"{code}.SZ"


def load_formal_np():
    df = pd.read_parquet(MATRIX_DIR / f"{M_FORMAL_NP}.parquet")
    if isinstance(df.index, pd.MultiIndex):
        arrays = [pd.to_datetime(df.index.get_level_values(i)) for i in range(df.index.nlevels)]
        df.index = pd.MultiIndex.from_arrays(arrays, names=df.index.names)
    return df


def get_latest_report_period(formal_np: pd.DataFrame, T: pd.Timestamp, columns: pd.Index) -> pd.Series:
    """For each stock, find the latest visible biz_date as of T."""
    ann = formal_np.index.get_level_values("ann_date")
    visible = formal_np.loc[ann <= T]
    if visible.empty:
        return pd.Series(dtype="float64", index=columns)
    biz = visible.index.get_level_values("biz_date")
    result = {}
    for col in columns:
        if col in visible.columns:
            s = visible[col].dropna()
            if len(s) > 0:
                last_biz = s.index.get_level_values("biz_date")[-1]
                result[col] = last_biz.year * 10000 + last_biz.month * 100 + last_biz.day
    return pd.Series(result, dtype="float64")


def compute_peps_adjust_return(
    adjust: pd.DataFrame,
    T: pd.Timestamp,
    start_date: pd.Timestamp,
    next_session_0900: pd.Timestamp | None,
    latest_period: pd.Series,
) -> pd.Series:
    mask = (
        (adjust["current_create_date"] >= start_date)
        & (adjust["current_create_date"] <= T)
    )
    if next_session_0900 is not None:
        mask = mask & (adjust["entrytime"] <= next_session_0900)

    window = adjust.loc[mask].copy()
    if window.empty:
        return pd.Series(dtype="float64")

    report_year_end = window["report_year"] * 10000 + 1231
    stock_period = window["stock_code_wind"].map(latest_period)
    keep = stock_period.notna() & (report_year_end > stock_period)
    window = window.loc[keep]
    if window.empty:
        return pd.Series(dtype="float64")

    window = window.sort_values(["report_id", "report_year"]).drop_duplicates("report_id", keep="first")

    prev = window["previous_forecast_eps"]
    curr = window["current_forecast_eps"]
    with np.errstate(divide="ignore", invalid="ignore"):
        pct = (curr - prev) / prev.abs()
    pct = pct.replace([np.inf, -np.inf], np.nan)
    window = window.assign(pct_change=pct).dropna(subset=["pct_change"])

    window = window.sort_values(
        ["stock_code_wind", "organ_id", "current_create_date", "previous_create_date"]
    ).drop_duplicates(["stock_code_wind", "organ_id"], keep="last")

    window = window[window["pct_change"] != 0]
    if window.empty:
        return pd.Series(dtype="float64")

    return window.groupby("stock_code_wind")["pct_change"].median()


def load_legacy(factor_name, dt):
    path = LEGACY_ROOT / factor_name / "n_raw" / f"{dt}.csv"
    if not path.exists():
        return pd.Series(dtype="float64")
    df = pd.read_csv(path, header=None, names=["code", "value"])
    return df.set_index("code")["value"].astype(float).dropna()


def decompose(legacy_vals, new_vals):
    common = legacy_vals.index.intersection(new_vals.index)
    L = legacy_vals.reindex(common)
    N = new_vals.reindex(common)
    both_valid = L.notna() & N.notna()
    L = L[both_valid]
    N = N[both_valid]
    n = len(L)
    if n < 30:
        return {"n": n, "spearman": np.nan, "no_flip": np.nan, "exact": np.nan,
                "n_flip": 0, "n_changed": 0}
    sp_all, _ = spearmanr(L, N)
    sign_L = np.sign(L.values)
    sign_N = np.sign(N.values)
    flipped = (sign_L != sign_N) & (sign_L != 0) & (sign_N != 0)
    n_flip = int(flipped.sum())
    no_flip_mask = ~flipped
    sp_nf = np.nan
    if no_flip_mask.sum() >= 30:
        sp_nf, _ = spearmanr(L[no_flip_mask], N[no_flip_mask])
    rel_diff = np.abs(L.values - N.values) / (np.abs(L.values) + 1e-20)
    changed = rel_diff > 0.05
    n_changed = int(changed.sum())
    exact_mask = ~changed
    sp_ex = np.nan
    if exact_mask.sum() >= 30:
        sp_ex, _ = spearmanr(L[exact_mask], N[exact_mask])
    return {"n": n, "spearman": round(sp_all, 6),
            "no_flip": round(sp_nf, 6) if not np.isnan(sp_nf) else None,
            "exact": round(sp_ex, 6) if not np.isnan(sp_ex) else None,
            "n_flip": n_flip, "n_changed": n_changed}


# ── Load data ──
print("Loading trading calendar...")
trade_dates, columns = load_trading_calendar()
print(f"  {len(trade_dates)} trading dates, {len(columns)} stocks")

print("Loading GoGoal earnings_adjust raw...")
adjust = load_earnings_adjust()
print(f"  {len(adjust)} records, entrytime null: {adjust['entrytime'].isna().sum()}")

print("Loading formal NP matrix for report period filtering...")
formal_np = load_formal_np()
print(f"  shape: {formal_np.shape}")

results = {}

for dt in TEST_DATES:
    T = pd.Timestamp(dt)
    print(f"\n{'='*60}")
    print(f"Date: {dt}")

    pos_arr = trade_dates.get_indexer([T], method="ffill")
    pos = int(pos_arr[0])
    start_date = trade_dates[max(0, pos - WINDOW + 1)]

    next_pos = pos + 1
    if next_pos < len(trade_dates):
        next_session = trade_dates[next_pos]
        next_session_0900 = next_session + pd.Timedelta(hours=9)
    else:
        next_session_0900 = T + pd.Timedelta(days=1, hours=9)

    latest_period = get_latest_report_period(formal_np, T, columns)

    # v1: no entrytime filter
    v1 = compute_peps_adjust_return(adjust, T, start_date, None, latest_period)
    # v2: with entrytime filter
    v2 = compute_peps_adjust_return(adjust, T, start_date, next_session_0900, latest_period)

    legacy = load_legacy("PEPS_ADJUST_RETURN_3M_SLHTZB", dt)

    dt_results = {}
    for vname, vvals in [("no_entrytime", v1), ("with_entrytime", v2)]:
        d = decompose(legacy, vvals)
        passed = "PASS" if d["spearman"] is not None and not np.isnan(d["spearman"]) and d["spearman"] >= THRESHOLD else "FAIL"
        print(f"  {vname}: Spearman={d['spearman']} [{passed}]  n={d['n']}  flip={d['n_flip']}({d['n_flip']/max(d['n'],1)*100:.1f}%)  changed={d['n_changed']}  no_flip={d['no_flip']}  exact={d['exact']}")
        dt_results[vname] = {**d, "passed": passed}

    # Coverage stats
    print(f"  Coverage: legacy={legacy.notna().sum()}, v1={v1.notna().sum()}, v2={v2.notna().sum()}")
    print(f"  Window: {start_date.date()} -> {T.date()}, next_session_0900={next_session_0900}")

    results[dt] = dt_results

# ── Summary ──
print(f"\n{'='*60}")
print("SUMMARY")
print(f"{'='*60}")

for vname in ["no_entrytime", "with_entrytime"]:
    spears = [results[dt][vname]["spearman"] for dt in TEST_DATES
              if results[dt][vname]["spearman"] is not None and not np.isnan(results[dt][vname]["spearman"])]
    passed = sum(1 for s in spears if s >= THRESHOLD)
    sp_min = min(spears) if spears else None
    sp_med = float(np.median(spears)) if spears else None
    print(f"{vname}: {passed}/{len(TEST_DATES)} PASS  min={sp_min}  median={sp_med}")

out_path = PROJ / "factor/research/panyue/legacy_whf_factors_daily/exploration/drift_ablation_peps_adjust_return_results.json"
with open(out_path, "w") as f:
    json.dump(results, f, indent=2, default=str)
print(f"\nResults saved to {out_path}")
