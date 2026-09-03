"""Diagnostic: compare NP_EX_TTM_ACCL implementation vs WHF legacy output.

Loads the NP_deduct matrix, computes 4-quarter TTM → StandardScaler → regression,
and compares against legacy n_raw for 1 date. Shows intermediate TTM values for
top discrepancy stocks.
"""
import sys, pathlib
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LinearRegression

MATRIX_DIR = pathlib.Path("/Users/panyue/Projects/AlchemistQuantHub/.data/matrix")
LEGACY_DIR = pathlib.Path.home() / "Downloads/trans/NP_EX_TTM_ACCL_SLHTZB/n_raw"
M_NP_DEDUCT = "ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl"

T = "20200630"
N_SHOW = 10

# ── load matrix ──
print(f"Loading matrix {M_NP_DEDUCT}...")
df = pd.read_parquet(MATRIX_DIR / f"{M_NP_DEDUCT}.parquet")
df.index = pd.MultiIndex.from_arrays(
    [pd.to_datetime(df.index.get_level_values(0)),
     pd.to_datetime(df.index.get_level_values(1))],
    names=["ann_date", "biz_date"],
)
df = df.apply(pd.to_numeric, errors="coerce").astype("float64")

# ── PIT slice ──
T_ts = pd.Timestamp(T)
visible = df.loc[df.index.get_level_values("ann_date") <= T_ts]
pit = visible.groupby("biz_date").last().sort_index()
print(f"PIT slice: {len(pit)} biz_dates, {pit.shape[1]} stocks")

# ── helper: nth latest report ──
def nth_latest(pit_frame, n=0):
    """Get nth latest (0=most recent) report value and biz_date."""
    idx = len(pit_frame) - 1 - n
    if idx < 0:
        return pd.Series(np.nan, index=pit_frame.columns), None
    row = pit_frame.iloc[idx]
    biz = pit_frame.index[idx]
    return row, biz

# ── TTM from cumulative (WHF logic) ──
def ttm_at(pit_frame, offset):
    vals, dates = [], []
    for i in range(offset, offset + 7):
        v, d = nth_latest(pit_frame, i)
        vals.append(v)
        dates.append(d)
    q0 = vals[0].fillna(0.0)
    q1, q2, q3, q4, q5, q6 = vals[1:]
    miss = [v.isna() for v in vals]

    if dates[0] is None:
        return pd.Series(np.nan, index=pit_frame.columns)
    mmdd = dates[0].month * 100 + dates[0].day
    out = pd.Series(np.nan, index=pit_frame.columns, dtype="float64")

    # Q1 (March)
    is_q1 = (mmdd == 331)
    if is_q1:
        q4f = q4.copy(); q1f = q1.copy()
        f = miss[4]; q4f[f] = q3[f] / 2.0
        f = miss[4] & miss[3]; q4f[f] = q2[f] / 3.0
        f = miss[4] & miss[3] & miss[2]; q4f[f] = q1[f] / 4.0
        f = miss[1]; q1f[f] = q2[f] / 3.0 * 4
        f = miss[1] & miss[2]; q1f[f] = q3[f] * 2
        f = miss[1] & miss[2] & miss[3]; q1f[f] = q4[f] * 4
        f = miss[1] & miss[2] & miss[3] & miss[4]; q1f[f] = q0[f] * 4; q4f[f] = q0[f]
        out = q0 + q1f - q4f

    # Q2 (June)
    is_q2 = (mmdd == 630)
    if is_q2:
        q4f = q4.copy(); q2f = q2.copy()
        f = miss[4]; q4f[f] = q3[f] / 3.0 * 2
        f = miss[4] & miss[3]; q4f[f] = q5[f] * 2
        f = miss[4] & miss[3] & miss[5]; q4f[f] = q2[f] / 2.0
        f = miss[2]; q2f[f] = q3[f] / 3.0 * 4
        f = miss[2] & miss[3]; q2f[f] = q4[f] * 2
        f = miss[2] & miss[3] & miss[4]; q2f[f] = q5[f] * 4
        f = miss[2] & miss[3] & miss[4] & miss[5]; q2f[f] = q0[f] * 2; q4f[f] = q0[f]
        out = q0 + q2f - q4f

    # Q3 (September)
    is_q3 = (mmdd == 930)
    if is_q3:
        q4f = q4.copy(); q3f = q3.copy()
        f = miss[4]; q4f[f] = q3[f] / 4.0 * 3
        f = miss[4] & miss[3]; q4f[f] = q5[f] / 2.0 * 3
        f = miss[4] & miss[3] & miss[5]; q4f[f] = q6[f] * 3
        f = miss[3]; q3f[f] = q4[f] / 3.0 * 4
        f = miss[3] & miss[4]; q3f[f] = q5[f] * 2
        f = miss[3] & miss[4] & miss[5]; q3f[f] = q6[f] * 4
        f = miss[3] & miss[4] & miss[5] & miss[6]; q3f[f] = q0[f] / 3.0 * 4; q4f[f] = q0[f]
        out = q0 + q3f - q4f

    # Q4 (December)
    is_q4 = (mmdd == 1231)
    if is_q4:
        out = q0

    return out.where(np.isfinite(out))

# ── compute 4 TTM values ──
print("Computing 4 TTM values...")
ttms = []
for off in [3, 2, 1, 0]:
    t = ttm_at(pit, off)
    ttms.append(t)
    biz = nth_latest(pit, off)[1]
    valid_count = t.notna().sum()
    print(f"  TTM offset={off}: biz_date={biz}, valid={valid_count}/{len(t)}")

# ── ACCL regression (WHF method) ──
print("\nComputing ACCL (StandardScaler + LinearRegression)...")
frame = pd.concat(ttms, axis=1)
y_raw = frame.to_numpy(dtype="float64").T  # shape (4, N)

# Method A: exact sklearn (WHF)
scaler_y = StandardScaler()
scaler_x = StandardScaler()
X = np.array([[1,1],[2,4],[3,9],[4,16]], dtype="float64")

result_sklearn = np.full(y_raw.shape[1], np.nan)
valid = np.isfinite(y_raw).all(axis=0)
if valid.any():
    y_v = y_raw[:, valid]
    y_scaled = scaler_y.fit_transform(y_v)
    X_scaled = scaler_x.fit_transform(X)
    reg = LinearRegression(fit_intercept=True)
    for i in range(y_v.shape[1]):
        if np.isnan(y_scaled[:, i]).any():
            continue
        reg.fit(X_scaled, y_scaled[:, i])
        result_sklearn[np.flatnonzero(valid)[i]] = reg.coef_[-1]

aqh_accl = pd.Series(result_sklearn, index=frame.index)
aqh_accl = aqh_accl.where(np.isfinite(aqh_accl))

# Method B: current factor.py (pinv)
result_pinv = np.full(y_raw.shape[1], np.nan)
if valid.any():
    x_std = (X - X.mean(axis=0)) / X.std(axis=0, ddof=0)
    x_aug = np.column_stack([np.ones(4), x_std])
    y_v = y_raw[:, valid]
    y_std_vals = y_v.std(axis=0, ddof=0)
    y_z = np.zeros_like(y_v)
    nz = y_std_vals > 0
    y_z[:, nz] = (y_v[:, nz] - y_v[:, nz].mean(axis=0)) / y_std_vals[nz]
    beta = np.linalg.pinv(x_aug) @ y_z
    result_pinv[np.flatnonzero(valid)] = beta[-1, :]

aqh_pinv = pd.Series(result_pinv, index=frame.index)
aqh_pinv = aqh_pinv.where(np.isfinite(aqh_pinv))

# ── compare sklearn vs pinv ──
both_valid = aqh_accl.notna() & aqh_pinv.notna()
if both_valid.any():
    diff = (aqh_accl[both_valid] - aqh_pinv[both_valid]).abs()
    print(f"  sklearn vs pinv max diff: {diff.max():.2e} (should be ~0)")

# ── load legacy ──
print(f"\nLoading legacy {T}...")
leg = pd.read_csv(LEGACY_DIR / f"{T}.csv", header=None, names=["sym", "val"])
legacy = pd.to_numeric(leg["val"], errors="coerce")
legacy.index = leg["sym"].astype(str)

# ── align symbols ──
common = aqh_accl.index.intersection(legacy.index)
a = aqh_accl.reindex(common)
l = legacy.reindex(common)
both = a.notna() & l.notna()
a_v, l_v = a[both], l[both]
print(f"  Common stocks: {len(common)}, both valid: {both.sum()}")

# ── correlation ──
from scipy import stats
spear = stats.spearmanr(a_v, l_v)
pear = stats.pearsonr(a_v, l_v)
print(f"  Spearman: {spear.statistic:.4f}, Pearson: {pear.statistic:.4f}")

# ── top discrepancy stocks ──
rank_a = a_v.rank()
rank_l = l_v.rank()
rank_diff = (rank_a - rank_l).abs()
worst = rank_diff.nlargest(N_SHOW)
print(f"\n  Top {N_SHOW} rank discrepancy stocks:")
print(f"  {'symbol':>12s} {'aqh':>12s} {'legacy':>12s} {'rank_a':>8s} {'rank_l':>8s} {'rank_diff':>10s}")
for sym in worst.index:
    print(f"  {sym:>12s} {a_v[sym]:>12.6f} {l_v[sym]:>12.6f} {rank_a[sym]:>8.0f} {rank_l[sym]:>8.0f} {rank_diff[sym]:>10.0f}")

# ── show TTM intermediates for worst stock ──
worst_sym = worst.index[0]
print(f"\n  TTM intermediates for {worst_sym}:")
for i, off in enumerate([3, 2, 1, 0]):
    val = ttms[i].get(worst_sym, np.nan)
    biz = nth_latest(pit, off)[1]
    print(f"    offset={off} biz={biz}: TTM={val:.4f}" if np.isfinite(val) else f"    offset={off} biz={biz}: TTM=NaN")
print(f"  AQH ACCL = {a_v.get(worst_sym, np.nan):.6f}")
print(f"  Legacy   = {l_v.get(worst_sym, np.nan):.6f}")
