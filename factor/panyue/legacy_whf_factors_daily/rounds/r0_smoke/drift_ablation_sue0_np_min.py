"""
Batch 5 消融 — SUE0_NP_MIN_SLHTZB

公式追溯 (earning_surprise.py):
  SUE0_NP_MIN = standardized unexpected earnings using NoticeNPMin
  = (delta_q_yoy[0] - mean(delta_q_yoy[1:8])) / std(delta_q_yoy[1:8])
  where delta_q_yoy[i] = Q_data(offset=i) - Q_data(offset=i+4)
  Q_data = single-quarter NP from cumulative, derived from merged
           (formal_NP + express_NP + notice/forecast_NP)
  Needs 13 visible biz_date reports (offset 0..8 each needing +4 = 12)

与 factor.py 中已迁移的 SUE0_SLHTZB (source="express_np") 相同公式，
区别仅在于数据源多一层 notice/forecast NP。

消融策略:
  v1: notice_np = formal + express + forecast (完整三源)
  v2: express_np = formal + express (不含 forecast，对照)
  v3: notice_np_gild_fallback = formal + express + gild forecast (Gild fallback)
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

PROJ = Path("/Users/panyue/Projects/AlchemistQuantHub")
LEGACY_ROOT = Path.home() / "Downloads" / "trans"
MATRIX_DIR = PROJ / ".data/matrix"

TEST_DATES = [
    "20150626", "20150629", "20150630", "20150701", "20150702",
    "20180626", "20180627", "20180628", "20180629", "20180702",
    "20200624", "20200629", "20200630", "20200701", "20200702",
    "20250626", "20250627", "20250630", "20250701", "20250702",
]

THRESHOLD = 0.90

M_NP_PARENT_Q = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
M_EXPRESS_NP = "ricequant_cn_eq_stock_performance_event_np_parent_owners"
M_FORECAST_NP = "ricequant_cn_eq_stock_forecast_event_forecast_np_floor"
M_GILD_FORECAST_NP = "gild_cn_eq_stock_forecast_object10_eprofitfloor"

_matrix_cache: dict[str, pd.DataFrame] = {}


def load_matrix(name: str) -> pd.DataFrame:
    if name not in _matrix_cache:
        path = MATRIX_DIR / f"{name}.parquet"
        if not path.exists():
            _matrix_cache[name] = pd.DataFrame(dtype="float64")
            return _matrix_cache[name]
        df = pd.read_parquet(path)
        if isinstance(df.index, pd.MultiIndex):
            arrays = [pd.to_datetime(df.index.get_level_values(i)) for i in range(df.index.nlevels)]
            df.index = pd.MultiIndex.from_arrays(arrays, names=df.index.names)
        else:
            df.index = pd.to_datetime(df.index)
        _matrix_cache[name] = df
    return _matrix_cache[name]


def pit_slice(matrix: pd.DataFrame, T: pd.Timestamp) -> pd.DataFrame:
    if matrix.empty:
        return pd.DataFrame(dtype="float64")
    if not isinstance(matrix.index, pd.MultiIndex):
        return matrix.loc[matrix.index <= T]
    ann = matrix.index.get_level_values("ann_date")
    visible = matrix.loc[ann <= T]
    if visible.empty:
        return pd.DataFrame(columns=matrix.columns, dtype="float64")
    return visible


def last_visible_by_biz(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=frame.columns, dtype="float64")
    if not isinstance(frame.index, pd.MultiIndex) or frame.index.nlevels != 2:
        return frame.apply(pd.to_numeric, errors="coerce").astype("float64")
    numeric = frame.apply(pd.to_numeric, errors="coerce").astype("float64").sort_index(kind="mergesort")
    filled = numeric.groupby(level="biz_date", sort=True).ffill()
    last = filled.groupby(level="biz_date", sort=True).tail(1)
    if last.empty:
        return pd.DataFrame(columns=frame.columns, dtype="float64")
    out = last.copy()
    out.index = pd.DatetimeIndex(out.index.get_level_values("biz_date"))
    return out.sort_index()


def concat_fast_frames(*frames: pd.DataFrame) -> pd.DataFrame:
    valid = [f for f in frames if f is not None and not f.empty]
    if not valid:
        return pd.DataFrame(dtype="float64")
    columns: list[str] = []
    seen: set[str] = set()
    normalized: list[pd.DataFrame] = []
    for frame in valid:
        for col in frame.columns:
            if col not in seen:
                columns.append(col)
                seen.add(col)
        numeric = frame.apply(pd.to_numeric, errors="coerce").astype("float64")
        numeric = numeric.dropna(axis=1, how="all")
        if not numeric.empty:
            normalized.append(numeric)
    if not normalized:
        return pd.DataFrame(columns=columns, dtype="float64")
    return pd.concat(normalized, axis=0).sort_index(kind="mergesort").reindex(columns=columns)


def nth_latest_by_column(frame: pd.DataFrame, n: int = 0):
    values = {}
    dates = {}
    for col in frame.columns:
        series = pd.to_numeric(frame[col], errors="coerce").dropna()
        if len(series) > n:
            values[col] = float(series.iloc[-1 - n])
            dates[col] = pd.Timestamp(series.index[-1 - n])
        else:
            values[col] = np.nan
            dates[col] = pd.NaT
    return pd.Series(values, dtype="float64"), pd.Series(dates)


def data_q_from_cumulative_at(frame: pd.DataFrame, offset: int) -> pd.Series:
    q0, report_dates = nth_latest_by_column(frame, offset)
    q1, _ = nth_latest_by_column(frame, offset + 1)
    mmdd = report_dates.dt.month * 100 + report_dates.dt.day
    out = q0.copy()
    not_q1 = mmdd != 331
    out[not_q1] = q0[not_q1] - q1[not_q1]
    with np.errstate(invalid="ignore"):
        out = out.where(np.isfinite(out))
    return out


def delta_q_yoy_at(frame: pd.DataFrame, offset: int) -> pd.Series:
    q0 = data_q_from_cumulative_at(frame, offset)
    q4 = data_q_from_cumulative_at(frame, offset + 4)
    out = q0 - q4
    with np.errstate(invalid="ignore"):
        out = out.where(np.isfinite(out))
    return out


def calc_sue(merged_frame: pd.DataFrame) -> pd.Series:
    deltas = [delta_q_yoy_at(merged_frame, offset) for offset in range(9)]
    history = pd.concat(deltas[1:], axis=1)
    count = history.notna().sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = (deltas[0] - history.mean(axis=1, skipna=True)) / history.std(axis=1, ddof=1, skipna=True)
    out[count < 4] = np.nan
    out = out.where(np.isfinite(out))
    return out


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


# ── Load matrices ──
print("Loading matrices...")
m_formal = load_matrix(M_NP_PARENT_Q)
m_express = load_matrix(M_EXPRESS_NP)
m_forecast = load_matrix(M_FORECAST_NP)
m_gild_forecast = load_matrix(M_GILD_FORECAST_NP)
print(f"  formal: {m_formal.shape}, express: {m_express.shape}, forecast: {m_forecast.shape}, gild: {m_gild_forecast.shape}")
print("Done loading.")

results = {}

for dt in TEST_DATES:
    T = pd.Timestamp(dt)
    print(f"\n{'='*60}")
    print(f"Date: {dt}")

    # PIT slice all sources
    formal_pit = pit_slice(m_formal, T)
    express_pit = pit_slice(m_express, T)
    forecast_pit = pit_slice(m_forecast, T)
    gild_pit = pit_slice(m_gild_forecast, T)

    # Build merged frames for different source configs
    # v1: notice_np = formal + express + forecast (order matters for concat: formal first, then express overrides, then forecast overrides)
    merged_v1 = last_visible_by_biz(concat_fast_frames(formal_pit, express_pit, forecast_pit))
    # v2: express_np = formal + express only
    merged_v2 = last_visible_by_biz(concat_fast_frames(formal_pit, express_pit))
    # v3: notice_np_gild = formal + express + gild forecast
    merged_v3 = last_visible_by_biz(concat_fast_frames(formal_pit, express_pit, gild_pit))

    # Compute SUE for each variant
    sue_v1 = calc_sue(merged_v1)
    sue_v2 = calc_sue(merged_v2)
    sue_v3 = calc_sue(merged_v3)

    legacy = load_legacy("SUE0_NP_MIN_SLHTZB", dt)

    dt_results = {}
    for vname, vvals in [("notice_np", sue_v1), ("express_np", sue_v2), ("notice_np_gild", sue_v3)]:
        d = decompose(legacy, vvals)
        passed = "PASS" if d["spearman"] is not None and not np.isnan(d["spearman"]) and d["spearman"] >= THRESHOLD else "FAIL"
        print(f"  {vname}: Spearman={d['spearman']} [{passed}]  n={d['n']}  flip={d['n_flip']}({d['n_flip']/max(d['n'],1)*100:.1f}%)  changed={d['n_changed']}  no_flip={d['no_flip']}  exact={d['exact']}")
        dt_results[vname] = {**d, "passed": passed}

    # Debug: coverage stats
    print(f"  Coverage: legacy={legacy.notna().sum()}, v1_sue={sue_v1.notna().sum()}, v2_sue={sue_v2.notna().sum()}, v3_sue={sue_v3.notna().sum()}")
    print(f"  Merged biz_dates: v1={len(merged_v1)}, v2={len(merged_v2)}, v3={len(merged_v3)}")

    results[dt] = dt_results

# ── Summary ──
print(f"\n{'='*60}")
print("SUMMARY")
print(f"{'='*60}")

for vname in ["notice_np", "express_np", "notice_np_gild"]:
    spears = [results[dt][vname]["spearman"] for dt in TEST_DATES
              if results[dt][vname]["spearman"] is not None and not np.isnan(results[dt][vname]["spearman"])]
    passed = sum(1 for s in spears if s >= THRESHOLD)
    sp_min = min(spears) if spears else None
    sp_med = float(np.median(spears)) if spears else None
    print(f"{vname}: {passed}/{len(TEST_DATES)} PASS  min={sp_min}  median={sp_med}")

out_path = PROJ / "factor/research/panyue/legacy_whf_factors_daily/exploration/drift_ablation_sue0_np_min_results.json"
with open(out_path, "w") as f:
    json.dump(results, f, indent=2, default=str)
print(f"\nResults saved to {out_path}")
