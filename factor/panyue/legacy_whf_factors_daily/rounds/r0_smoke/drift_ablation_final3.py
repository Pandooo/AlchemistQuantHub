"""
Batch 8 消融 — 最后 3 个 needs_migration 因子
  UEPERC:              直接 temp matrix vs legacy (raw surprise)
  UEPERC_SLHTZB:       raw surprise temp matrix vs legacy (neutralized) — 预期 FAIL
  VOLUME_MOMENTUM_SLHTZB: 完整日内/隔夜量价动量公式, Spearman 重测

三层漂移分解: Spearman_all → Spearman_no_flip → Spearman_exact
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

PROJ = Path("/Users/panyue/Projects/AlchemistQuantHub")
LEGACY_ROOT = Path.home() / "Downloads" / "trans"
MATRIX_DIR = PROJ / ".data/matrix"
TEMP_DIR = PROJ / ".data/temp_matrix"

TEST_DATES = [
    "20150626", "20150629", "20150630", "20150701", "20150702",
    "20180626", "20180627", "20180628", "20180629", "20180702",
    "20200624", "20200629", "20200630", "20200701", "20200702",
    "20250626", "20250627", "20250630", "20250701", "20250702",
]

THRESHOLD = 0.90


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


def print_result(dt, d, label=""):
    passed = "PASS" if d["spearman"] is not None and not np.isnan(d["spearman"]) and d["spearman"] >= THRESHOLD else "FAIL"
    prefix = f"  {label} " if label else "  "
    print(f"{prefix}{dt}: Spearman={d['spearman']} [{passed}]  n={d['n']}  "
          f"flip={d['n_flip']}({d['n_flip']/max(d['n'],1)*100:.1f}%)  "
          f"changed={d['n_changed']}  no_flip={d['no_flip']}  exact={d['exact']}")
    return passed


# ════════════════════════════════════════════════════════════════
#  Part 1: UEPERC — temp matrix (raw surprise) vs legacy
# ════════════════════════════════════════════════════════════════

print("=" * 70)
print("Part 1: UEPERC (raw surprise → temp matrix)")
print("=" * 70)

ueperc_mx = pd.read_parquet(TEMP_DIR / "temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise.parquet")
ueperc_results = {}

for dt in TEST_DATES:
    T = pd.Timestamp(dt)
    if T in ueperc_mx.index:
        new = ueperc_mx.loc[T].dropna()
    else:
        idx = ueperc_mx.index[ueperc_mx.index <= T]
        if len(idx) == 0:
            print(f"  {dt}: SKIP")
            continue
        new = ueperc_mx.loc[idx[-1]].dropna()

    legacy = load_legacy("UEPERC", dt)
    d = decompose(legacy, new)
    print_result(dt, d)
    ueperc_results[dt] = {**d, "passed": "PASS" if d["spearman"] >= THRESHOLD else "FAIL"}


# ════════════════════════════════════════════════════════════════
#  Part 2: UEPERC_SLHTZB — raw surprise vs neutralized legacy
#  (expected FAIL — wrong comparison target)
# ════════════════════════════════════════════════════════════════

print(f"\n{'=' * 70}")
print("Part 2: UEPERC_SLHTZB (raw surprise vs neutralized legacy — expected FAIL)")
print("=" * 70)

ueperc_slhtzb_results = {}

for dt in TEST_DATES:
    T = pd.Timestamp(dt)
    if T in ueperc_mx.index:
        new = ueperc_mx.loc[T].dropna()
    else:
        idx = ueperc_mx.index[ueperc_mx.index <= T]
        if len(idx) == 0:
            continue
        new = ueperc_mx.loc[idx[-1]].dropna()

    legacy = load_legacy("UEPERC_SLHTZB", dt)
    d = decompose(legacy, new)
    print_result(dt, d)
    ueperc_slhtzb_results[dt] = {**d, "passed": "PASS" if d["spearman"] >= THRESHOLD else "FAIL"}


# ════════════════════════════════════════════════════════════════
#  Part 3: VOLUME_MOMENTUM_SLHTZB — 完整公式 Spearman 重测
#  WHF formula (technical.py L507-541):
#    window = 21 days, n = 4
#    intraday_rtn = close/open - 1
#    overnight_rtn = open[t]/preclose[t] - 1
#    turnover quintile grouping (Q20/Q80)
#    intraday = -z(part1_Q20) + z(part5_Q80)
#    overnight = z(part1_Q20) - z(part5_Q80)
#    final = z(intraday) + z(overnight)
# ════════════════════════════════════════════════════════════════

print(f"\n{'=' * 70}")
print("Part 3: VOLUME_MOMENTUM_SLHTZB (full formula, Spearman)")
print("=" * 70)

_matrix_cache = {}

def load_matrix(name):
    if name not in _matrix_cache:
        path = MATRIX_DIR / f"{name}.parquet"
        m = pd.read_parquet(path)
        if isinstance(m.index, pd.MultiIndex):
            ann = pd.to_datetime(m.index.get_level_values("ann_date"))
            biz = pd.to_datetime(m.index.get_level_values("biz_date"))
            m.index = pd.MultiIndex.from_arrays([ann, biz], names=["ann_date", "biz_date"])
        _matrix_cache[name] = m
    return _matrix_cache[name]


def pit_slice(matrix, T):
    """PIT slice: ann_date <= T, groupby biz_date take last."""
    T = pd.Timestamp(T)
    if isinstance(matrix.index, pd.MultiIndex):
        ann = matrix.index.get_level_values("ann_date")
        visible = matrix.loc[ann <= T]
        if visible.empty:
            return pd.DataFrame()
        return visible.groupby(level="biz_date").last()
    else:
        idx = pd.to_datetime(matrix.index)
        return matrix.loc[idx <= T]


def daily_window(matrix, dt, window):
    """Get last `window` trading days up to and including dt."""
    T = pd.Timestamp(dt)
    if isinstance(matrix.index, pd.MultiIndex):
        ann = matrix.index.get_level_values("ann_date")
        visible = matrix.loc[ann <= T]
        if visible.empty:
            return pd.DataFrame()
        flat = visible.groupby(level="ann_date").last()
    else:
        flat = matrix.loc[pd.to_datetime(matrix.index) <= T]
    if len(flat) < window:
        return flat
    return flat.iloc[-window:]


def valid_price_mask(close_arr, preclose_arr, high_arr, low_arr, vol_arr):
    limit = 0.1
    close_r = np.round(close_arr, 2)
    high_r = np.round(high_arr, 2)
    low_r = np.round(low_arr, 2)
    limit_up = np.round(preclose_arr * (1 + limit) + 0.0001, 2)
    limit_down = np.round(preclose_arr * (1 - limit) + 0.0001, 2)
    not_max_up = close_r < limit_up
    not_max_down = close_r > limit_down
    diff = np.round(np.abs(high_r - low_r), 2) >= 0.01
    flag_up = not_max_up | (diff & ~not_max_up)
    flag_down = not_max_down | (diff & ~not_max_down)
    trading = vol_arr > 0
    return trading & flag_up & flag_down


def z_score(x):
    m = np.nanmean(x)
    s = np.nanstd(x)
    if s == 0 or np.isnan(s):
        return np.zeros_like(x)
    return (x - m) / s


def compute_volume_momentum(dt):
    WINDOW = 21

    open_mx = load_matrix("ricequant_cn_eq_stock_quote_1d_open")
    close_mx = load_matrix("ricequant_cn_eq_stock_quote_1d_close")
    preclose_mx = load_matrix("ricequant_cn_eq_stock_quote_1d_prev_close")
    vol_mx = load_matrix("ricequant_cn_eq_stock_quote_1d_volume")
    high_mx = load_matrix("ricequant_cn_eq_stock_quote_1d_high")
    low_mx = load_matrix("ricequant_cn_eq_stock_quote_1d_low")

    open_w = daily_window(open_mx, dt, WINDOW)
    close_w = daily_window(close_mx, dt, WINDOW)
    preclose_w = daily_window(preclose_mx, dt, WINDOW)
    vol_w = daily_window(vol_mx, dt, WINDOW)
    high_w = daily_window(high_mx, dt, WINDOW)
    low_w = daily_window(low_mx, dt, WINDOW)

    if len(open_w) < WINDOW:
        return pd.Series(dtype=float)

    common = (open_w.columns
              .intersection(close_w.columns)
              .intersection(preclose_w.columns)
              .intersection(vol_w.columns)
              .intersection(high_w.columns)
              .intersection(low_w.columns))

    open_arr = open_w[common].values.astype(float)
    close_arr = close_w[common].values.astype(float)
    preclose_arr = preclose_w[common].values.astype(float)
    vol_arr = vol_w[common].values.astype(float)
    high_arr = high_w[common].values.astype(float)
    low_arr = low_w[common].values.astype(float)

    # Turnover = volume / circulation_a (WHF: S_DQ_VOLUME / FLOAT_A_SHR_TODAY * 10000)
    # Use RQ turnover_rate as proxy first; fallback vol/circ if needed
    try:
        turn_mx = load_matrix("ricequant_cn_eq_stock_turnover_1d_today")
        turn_w = daily_window(turn_mx, dt, WINDOW)
        common_t = common.intersection(turn_w.columns)
        if len(common_t) < len(common) * 0.9:
            raise ValueError("turnover coverage too low")
        common = common_t
        turnover_arr = turn_w[common].values.astype(float)
        open_arr = open_w[common].values.astype(float)
        close_arr = close_w[common].values.astype(float)
        preclose_arr = preclose_w[common].values.astype(float)
        vol_arr = vol_w[common].values.astype(float)
        high_arr = high_w[common].values.astype(float)
        low_arr = low_w[common].values.astype(float)
    except Exception:
        circ_mx = load_matrix("ricequant_cn_eq_stock_shares_1d_circulation_a")
        circ_w = daily_window(circ_mx, dt, WINDOW)
        common_c = common.intersection(circ_w.columns)
        common = common_c
        turnover_arr = vol_w[common].values.astype(float) / circ_w[common].values.astype(float)
        open_arr = open_w[common].values.astype(float)
        close_arr = close_w[common].values.astype(float)
        preclose_arr = preclose_w[common].values.astype(float)
        vol_arr = vol_w[common].values.astype(float)
        high_arr = high_w[common].values.astype(float)
        low_arr = low_w[common].values.astype(float)

    # ValidPricePool mask
    valid = valid_price_mask(close_arr, preclose_arr, high_arr, low_arr, vol_arr)
    invalid = ~valid
    turnover_arr[invalid] = np.nan
    open_arr[invalid] = np.nan
    close_arr[invalid] = np.nan
    preclose_arr[invalid] = np.nan

    # WHF computation
    turnover_new = turnover_arr[1:]  # (20, N)
    n = int(turnover_new.shape[0] / 5.0)  # = 4

    # Intraday
    intraday_rtn = close_arr[1:] / open_arr[1:] - 1
    q20 = np.nanquantile(turnover_new, 0.2, axis=0, keepdims=True)
    q80 = np.nanquantile(turnover_new, 0.8, axis=0, keepdims=True)
    intraday_flag1 = turnover_new <= q20
    intraday_flag5 = turnover_new >= q80
    intraday_part1 = np.nansum(intraday_rtn * intraday_flag1, axis=0) / n
    intraday_part5 = np.nansum(intraday_rtn * intraday_flag5, axis=0) / n
    new_intraday = -z_score(intraday_part1) + z_score(intraday_part5)

    # Overnight
    overnight_rtn = open_arr[1:] / preclose_arr[1:] - 1
    turnover_last = turnover_arr[:-1]
    q20_o = np.nanquantile(turnover_last, 0.2, axis=0, keepdims=True)
    q80_o = np.nanquantile(turnover_last, 0.8, axis=0, keepdims=True)
    overnight_flag1 = turnover_last <= q20_o
    overnight_flag5 = turnover_last >= q80_o
    overnight_part1 = np.nansum(overnight_rtn * overnight_flag1, axis=0) / n
    overnight_part5 = np.nansum(overnight_rtn * overnight_flag5, axis=0) / n
    new_overnight = z_score(overnight_part1) - z_score(overnight_part5)

    # Final
    result = z_score(new_intraday) + z_score(new_overnight)
    factor = pd.Series(result, index=common)
    return factor.replace([np.inf, -np.inf], np.nan).dropna()


print("Loading matrices for VOLUME_MOMENTUM...")
vm_results = {}

for dt in TEST_DATES:
    print(f"\n  Computing {dt}...")
    new = compute_volume_momentum(dt)
    legacy = load_legacy("VOLUME_MOMENTUM_SLHTZB", dt)

    d = decompose(legacy, new)
    print_result(dt, d)
    vm_results[dt] = {**d, "passed": "PASS" if d["spearman"] is not None and not np.isnan(d["spearman"]) and d["spearman"] >= THRESHOLD else "FAIL"}


# ════════════════════════════════════════════════════════════════
#  Summary
# ════════════════════════════════════════════════════════════════

print(f"\n{'=' * 70}")
print("SUMMARY")
print("=" * 70)

for name, res in [("UEPERC", ueperc_results),
                  ("UEPERC_SLHTZB (raw vs neutralized)", ueperc_slhtzb_results),
                  ("VOLUME_MOMENTUM_SLHTZB", vm_results)]:
    spears = [res[dt]["spearman"] for dt in TEST_DATES
              if dt in res and res[dt]["spearman"] is not None and not np.isnan(res[dt]["spearman"])]
    passed = sum(1 for s in spears if s >= THRESHOLD)
    sp_min = min(spears) if spears else None
    sp_med = float(np.median(spears)) if spears else None
    print(f"  {name}: {passed}/{len(TEST_DATES)} PASS  min={sp_min}  median={sp_med}")

all_results = {
    "UEPERC": ueperc_results,
    "UEPERC_SLHTZB_raw_vs_neutralized": ueperc_slhtzb_results,
    "VOLUME_MOMENTUM_SLHTZB": vm_results,
}

out_path = PROJ / "factor/research/panyue/legacy_whf_factors_daily/exploration/drift_ablation_final3_results.json"
with open(out_path, "w") as f:
    json.dump(all_results, f, indent=2, default=str)
print(f"\nResults saved to {out_path}")
