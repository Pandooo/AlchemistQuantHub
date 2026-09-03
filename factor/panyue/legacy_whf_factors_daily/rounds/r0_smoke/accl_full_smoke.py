"""Quick smoke test: NP_EX_TTM_ACCL regression formula across all 20 legacy dates."""
import sys, pathlib, numpy as np, pandas as pd
from scipy import stats

MATRIX_DIR = pathlib.Path("/Users/panyue/Projects/AlchemistQuantHub/.data/matrix")
LEGACY_DIR = pathlib.Path.home() / "Downloads/trans/NP_EX_TTM_ACCL_SLHTZB/n_raw"
M_NP_DEDUCT = "ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl"

print("Loading matrix...", flush=True)
df = pd.read_parquet(MATRIX_DIR / f"{M_NP_DEDUCT}.parquet")
df.index = pd.MultiIndex.from_arrays(
    [pd.to_datetime(df.index.get_level_values(0)),
     pd.to_datetime(df.index.get_level_values(1))],
    names=["ann_date", "biz_date"],
)
df = df.apply(pd.to_numeric, errors="coerce").astype("float64")

SMOKE_DATES = sorted(p.stem for p in LEGACY_DIR.glob("*.csv"))

def nth_latest(pit_frame, n=0):
    idx = len(pit_frame) - 1 - n
    if idx < 0:
        return pd.Series(np.nan, index=pit_frame.columns), None
    return pit_frame.iloc[idx], pit_frame.index[idx]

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

    if mmdd == 331:
        q4f, q1f = q4.copy(), q1.copy()
        f = miss[4]; q4f[f] = q3[f] / 2
        f = miss[4] & miss[3]; q4f[f] = q2[f] / 3
        f = miss[4] & miss[3] & miss[2]; q4f[f] = q1[f] / 4
        f = miss[1]; q1f[f] = q2[f] / 3 * 4
        f = miss[1] & miss[2]; q1f[f] = q3[f] * 2
        f = miss[1] & miss[2] & miss[3]; q1f[f] = q4[f] * 4
        f = miss[1] & miss[2] & miss[3] & miss[4]; q1f[f] = q0[f] * 4; q4f[f] = q0[f]
        out = q0 + q1f - q4f
    elif mmdd == 630:
        q4f, q2f = q4.copy(), q2.copy()
        f = miss[4]; q4f[f] = q3[f] / 3 * 2
        f = miss[4] & miss[3]; q4f[f] = q5[f] * 2
        f = miss[4] & miss[3] & miss[5]; q4f[f] = q2[f] / 2
        f = miss[2]; q2f[f] = q3[f] / 3 * 4
        f = miss[2] & miss[3]; q2f[f] = q4[f] * 2
        f = miss[2] & miss[3] & miss[4]; q2f[f] = q5[f] * 4
        f = miss[2] & miss[3] & miss[4] & miss[5]; q2f[f] = q0[f] * 2; q4f[f] = q0[f]
        out = q0 + q2f - q4f
    elif mmdd == 930:
        q4f, q3f = q4.copy(), q3.copy()
        f = miss[4]; q4f[f] = q3[f] / 4 * 3
        f = miss[4] & miss[3]; q4f[f] = q5[f] / 2 * 3
        f = miss[4] & miss[3] & miss[5]; q4f[f] = q6[f] * 3
        f = miss[3]; q3f[f] = q4[f] / 3 * 4
        f = miss[3] & miss[4]; q3f[f] = q5[f] * 2
        f = miss[3] & miss[4] & miss[5]; q3f[f] = q6[f] * 4
        f = miss[3] & miss[4] & miss[5] & miss[6]; q3f[f] = q0[f] / 3 * 4; q4f[f] = q0[f]
        out = q0 + q3f - q4f
    elif mmdd == 1231:
        out = q0
    return out.where(np.isfinite(out))

def accl_regression(ttm_list):
    frame = pd.concat(ttm_list, axis=1)
    y_raw = frame.to_numpy(dtype="float64").T
    X = np.array([[1,1],[2,4],[3,9],[4,16]], dtype="float64")
    x_std = (X - X.mean(axis=0)) / X.std(axis=0, ddof=0)
    x_aug = np.column_stack([np.ones(4), x_std])
    valid = np.isfinite(y_raw).all(axis=0)
    result = np.full(y_raw.shape[1], np.nan)
    if valid.any():
        y_v = y_raw[:, valid]
        y_s = y_v.std(axis=0, ddof=0)
        y_z = np.zeros_like(y_v)
        nz = y_s > 0
        y_z[:, nz] = (y_v[:, nz] - y_v[:, nz].mean(axis=0)) / y_s[nz]
        beta = np.linalg.pinv(x_aug) @ y_z
        result[np.flatnonzero(valid)] = beta[-1, :]
    return pd.Series(result, index=frame.index).where(np.isfinite(pd.Series(result, index=frame.index)))

print(f"{'date':>10s} {'spear':>8s} {'n_common':>10s} {'pass':>6s}", flush=True)
results = []
for dt in SMOKE_DATES:
    T_ts = pd.Timestamp(dt)
    visible = df.loc[df.index.get_level_values("ann_date") <= T_ts]
    pit = visible.groupby("biz_date").last().sort_index()
    ttms = [ttm_at(pit, off) for off in (3, 2, 1, 0)]
    aqh = accl_regression(ttms)
    leg = pd.read_csv(LEGACY_DIR / f"{dt}.csv", header=None, names=["sym", "val"])
    legacy = pd.to_numeric(leg["val"], errors="coerce")
    legacy.index = leg["sym"].astype(str)
    common = aqh.index.intersection(legacy.index)
    a, l = aqh.reindex(common), legacy.reindex(common)
    both = a.notna() & l.notna()
    a_v, l_v = a[both], l[both]
    sp = stats.spearmanr(a_v, l_v).statistic if both.sum() > 10 else np.nan
    ok = "PASS" if sp >= 0.90 else "FAIL"
    print(f"  {dt:>10s} {sp:>8.4f} {both.sum():>10d} {ok:>6s}", flush=True)
    results.append({"date": dt, "spearman": sp, "n": int(both.sum()), "pass": ok})

df_r = pd.DataFrame(results)
n_pass = (df_r["pass"] == "PASS").sum()
print(f"\n  SUMMARY: {n_pass}/{len(df_r)} dates pass (min spear = {df_r['spearman'].min():.4f})")
