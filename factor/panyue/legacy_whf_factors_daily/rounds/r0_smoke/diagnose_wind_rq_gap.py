"""
诊断 Wind vs RQ vs Legacy 三角关系

核心问题: Wind formal 与 legacy 相关性仅 0.69, RQ formal 与 legacy 0.88+,
但 WHF 当年用的就是 Wind 数据。到底是:
  A) Wind 数据版本漂移 (当前 Wind ≠ 2022 年 Wind, 但当前 Wind ≈ 当前 RQ)
  B) RQ 假对齐 (RQ 碰巧通过但数据源语义不同)
  C) 公式/PIT 机制差异

方法: 对每个 smoke date 计算三组 Spearman:
  1. wind_formal vs legacy    (已知 ~0.69)
  2. rq_formal vs legacy      (已知 ~0.88)
  3. wind_formal vs rq_formal (关键: 如果 >0.95 则 A; 如果 <0.85 则 B/C)

然后对 wind 与 rq 偏差最大的 stock 做 raw 回溯。
"""
import pathlib, warnings, time
import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore")

MATRIX_DIR = pathlib.Path("/Users/panyue/Projects/AlchemistQuantHub/.data/matrix")
LEGACY_BASE = pathlib.Path.home() / "Downloads/trans"

def load_matrix(name):
    path = MATRIX_DIR / f"{name}.parquet"
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_parquet(path)
    df.index = pd.MultiIndex.from_arrays(
        [pd.to_datetime(df.index.get_level_values(0)),
         pd.to_datetime(df.index.get_level_values(1))],
        names=["ann_date", "biz_date"],
    )
    df = df.apply(pd.to_numeric, errors="coerce").astype("float64")
    return df

def pit_slice(df, T):
    if df.empty:
        return pd.DataFrame()
    visible = df.loc[df.index.get_level_values("ann_date") <= T]
    if visible.empty:
        return pd.DataFrame()
    return visible.groupby("biz_date").last().sort_index()

def get_data_at(pit_frame, n=0):
    idx = len(pit_frame) - 1 - n
    if idx < 0:
        return pd.Series(np.nan, index=pit_frame.columns, dtype="float64"), None
    return pit_frame.iloc[idx], pit_frame.index[idx]

def get_q_data_at(pit_frame, n=0):
    val0, biz0 = get_data_at(pit_frame, n)
    val1, biz1 = get_data_at(pit_frame, n + 1)
    if biz0 is None:
        return val0, None
    is_q1 = (biz0.month == 3 and biz0.day == 31)
    if is_q1:
        return val0, biz0
    return val0 - val1.fillna(0.0), biz0

def load_legacy(legacy_dir, dt):
    path = LEGACY_BASE / legacy_dir / f"{dt}.csv"
    if not path.exists():
        return pd.Series(dtype="float64")
    leg = pd.read_csv(path, header=None, names=["sym", "val"])
    s = pd.to_numeric(leg["val"], errors="coerce")
    s.index = leg["sym"].astype(str)
    return s


print("Loading matrices...")
t0 = time.time()
wind_oa_np = load_matrix("wind_cn_eq_stock_fininfo_is_oa_pit_net_profit")
rq_np = load_matrix("ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company")
tvalue = load_matrix("ricequant_cn_eq_stock_valuation_1d_market_cap")
assets = load_matrix("ricequant_cn_eq_stock_fin_bs_all_total_assets")

wind_oa_or = load_matrix("wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev")
rq_or = load_matrix("ricequant_cn_eq_stock_fin_is_all_operating_revenue")
print(f"  loaded in {time.time()-t0:.1f}s")

# Get smoke dates
leg_dir = LEGACY_BASE / "EP_Q_FAST_SLHTZB/n_raw"
SMOKE_DATES = sorted(p.stem for p in leg_dir.glob("*.csv"))
print(f"Smoke dates: {len(SMOKE_DATES)}")

# ── EP_Q_FAST: Data_Q(NP, Q0) / TVALUE ──
print("\n" + "=" * 80)
print("  EP_Q_FAST_SLHTZB: Data_Q(NP, Q0) / TVALUE")
print("  三角诊断: Wind_OA_formal vs RQ_formal vs Legacy")
print("=" * 80)

header = f"{'date':>10s}  {'W↔L':>7s}  {'R↔L':>7s}  {'W↔R':>7s}  {'n_WL':>5s}  {'n_RL':>5s}  {'n_WR':>5s}  {'W_biz0':>10s}  {'R_biz0':>10s}  note"
print(header)
print("-" * len(header))

detailed_dates = []

for dt in SMOKE_DATES:
    T = pd.Timestamp(dt)
    legacy = load_legacy("EP_Q_FAST_SLHTZB/n_raw", dt)
    if legacy.empty:
        continue

    # Wind OA formal
    w_pit = pit_slice(wind_oa_np, T)
    tv_pit = pit_slice(tvalue, T)
    if w_pit.empty or tv_pit.empty:
        print(f"{dt:>10s}  {'SKIP':>7s}")
        continue

    w_q, w_biz0 = get_q_data_at(w_pit, 0)
    tv_s = tv_pit.iloc[-1] if len(tv_pit) > 0 else pd.Series(dtype="float64")
    ci = w_q.index.intersection(tv_s.index)
    w_fv = (w_q.reindex(ci) / tv_s.reindex(ci)).replace([np.inf, -np.inf], np.nan)

    # RQ formal
    r_pit = pit_slice(rq_np, T)
    if r_pit.empty:
        print(f"{dt:>10s}  {'SKIP':>7s}")
        continue

    r_q, r_biz0 = get_q_data_at(r_pit, 0)
    ci_r = r_q.index.intersection(tv_s.index)
    r_fv = (r_q.reindex(ci_r) / tv_s.reindex(ci_r)).replace([np.inf, -np.inf], np.nan)

    # Pairwise correlations
    def spear(a, b):
        common = a.index.intersection(b.index)
        aa, bb = a.reindex(common), b.reindex(common)
        mask = aa.notna() & bb.notna()
        if mask.sum() < 10:
            return np.nan, int(mask.sum())
        return stats.spearmanr(aa[mask], bb[mask]).statistic, int(mask.sum())

    wl, n_wl = spear(w_fv, legacy)
    rl, n_rl = spear(r_fv, legacy)
    wr, n_wr = spear(w_fv, r_fv)

    note = ""
    if wr > 0.95:
        note = "Wind≈RQ, 版本漂移"
    elif wr > 0.85:
        note = "Wind~RQ, 轻微偏差"
    else:
        note = f"Wind≠RQ! 需深查"

    w_biz_str = w_biz0.strftime('%Y-%m-%d') if w_biz0 else "N/A"
    r_biz_str = r_biz0.strftime('%Y-%m-%d') if r_biz0 else "N/A"

    print(f"{dt:>10s}  {wl:>+7.4f}  {rl:>+7.4f}  {wr:>+7.4f}  {n_wl:>5d}  {n_rl:>5d}  {n_wr:>5d}  {w_biz_str:>10s}  {r_biz_str:>10s}  {note}")

    detailed_dates.append({
        "dt": dt, "wl": wl, "rl": rl, "wr": wr,
        "n_wl": n_wl, "n_rl": n_rl, "n_wr": n_wr,
        "w_biz0": w_biz0, "r_biz0": r_biz0,
        "w_fv": w_fv, "r_fv": r_fv, "legacy": legacy,
    })

# Summary
print("\n" + "-" * 80)
wl_vals = [d["wl"] for d in detailed_dates if np.isfinite(d["wl"])]
rl_vals = [d["rl"] for d in detailed_dates if np.isfinite(d["rl"])]
wr_vals = [d["wr"] for d in detailed_dates if np.isfinite(d["wr"])]

print(f"Wind↔Legacy:  min={min(wl_vals):+.4f}  med={np.median(wl_vals):+.4f}  max={max(wl_vals):+.4f}  pass(≥0.90)={sum(1 for v in wl_vals if v>=0.90)}/{len(wl_vals)}")
print(f"RQ↔Legacy:    min={min(rl_vals):+.4f}  med={np.median(rl_vals):+.4f}  max={max(rl_vals):+.4f}  pass(≥0.90)={sum(1 for v in rl_vals if v>=0.90)}/{len(rl_vals)}")
print(f"Wind↔RQ:      min={min(wr_vals):+.4f}  med={np.median(wr_vals):+.4f}  max={max(wr_vals):+.4f}  pass(≥0.90)={sum(1 for v in wr_vals if v>=0.90)}/{len(wr_vals)}")

# ── Deep dive: worst Wind↔RQ date ──
if detailed_dates:
    worst = min(detailed_dates, key=lambda d: d["wr"] if np.isfinite(d["wr"]) else 1.0)
    print(f"\n{'='*80}")
    print(f"  Deep dive: Wind↔RQ 最差日 {worst['dt']} (corr={worst['wr']:+.4f})")
    print(f"  W_biz0={worst['w_biz0']}, R_biz0={worst['r_biz0']}")
    print(f"{'='*80}")

    w = worst["w_fv"]
    r = worst["r_fv"]
    l = worst["legacy"]

    common = w.index.intersection(r.index)
    wc, rc = w.reindex(common), r.reindex(common)
    both_ok = wc.notna() & rc.notna()
    diff = (wc - rc).abs()
    diff_ranked = diff[both_ok].sort_values(ascending=False)

    print(f"\n  共同 non-NaN stock: {both_ok.sum()}")
    print(f"  值完全相同: {(diff[both_ok] < 1e-10).sum()}")
    print(f"  差异 > 1%: {(diff[both_ok] / rc[both_ok].abs().clip(1e-10) > 0.01).sum()}")

    print(f"\n  Top 20 差异最大 stock:")
    print(f"  {'stock':>15s}  {'wind_val':>12s}  {'rq_val':>12s}  {'legacy_val':>12s}  {'abs_diff':>12s}")
    for sym in diff_ranked.head(20).index:
        wv = wc.get(sym, np.nan)
        rv = rc.get(sym, np.nan)
        lv = l.get(sym, np.nan)
        print(f"  {sym:>15s}  {wv:>12.6f}  {rv:>12.6f}  {lv if np.isfinite(lv) else 'N/A':>12}  {diff_ranked[sym]:>12.6f}")

# ── Also check: do Wind and RQ see the same Q0 biz_date? ──
print(f"\n{'='*80}")
print(f"  Q0 biz_date 对齐检查: Wind_OA vs RQ across all dates")
print(f"{'='*80}")
biz_match = 0
biz_mismatch = 0
for d in detailed_dates:
    if d["w_biz0"] and d["r_biz0"]:
        if d["w_biz0"] == d["r_biz0"]:
            biz_match += 1
        else:
            biz_mismatch += 1
            print(f"  {d['dt']}: Wind_biz0={d['w_biz0'].strftime('%Y-%m-%d')}, RQ_biz0={d['r_biz0'].strftime('%Y-%m-%d')}")
print(f"  匹配: {biz_match}/{biz_match+biz_mismatch}, 不匹配: {biz_mismatch}")

# ── ROA_Q_FAST: same pattern ──
print(f"\n{'='*80}")
print(f"  ROA_Q_FAST_SLHTZB: Data_Q(NP, Q0) / nanmean(Assets Q0,Q1)")
print(f"  三角诊断简表")
print(f"{'='*80}")

roa_wl, roa_rl, roa_wr = [], [], []
for dt in SMOKE_DATES:
    T = pd.Timestamp(dt)
    legacy = load_legacy("ROA_Q_FAST_SLHTZB/n_raw", dt)
    if legacy.empty:
        continue

    w_pit = pit_slice(wind_oa_np, T)
    r_pit = pit_slice(rq_np, T)
    a_pit = pit_slice(assets, T)
    if w_pit.empty or r_pit.empty or a_pit.empty:
        continue

    w_q, _ = get_q_data_at(w_pit, 0)
    r_q, _ = get_q_data_at(r_pit, 0)
    a0, _ = get_data_at(a_pit, 0)
    a1, _ = get_data_at(a_pit, 1)
    denom = pd.concat([a0, a1], axis=1).mean(axis=1, skipna=True)

    def calc_roa(numer, denom):
        ci = numer.index.intersection(denom.index)
        return (numer.reindex(ci) / denom.reindex(ci)).replace([np.inf, -np.inf], np.nan)

    w_fv = calc_roa(w_q, denom)
    r_fv = calc_roa(r_q, denom)

    def spear(a, b):
        common = a.index.intersection(b.index)
        aa, bb = a.reindex(common), b.reindex(common)
        mask = aa.notna() & bb.notna()
        if mask.sum() < 10:
            return np.nan
        return stats.spearmanr(aa[mask], bb[mask]).statistic

    wl = spear(w_fv, legacy)
    rl = spear(r_fv, legacy)
    wr = spear(w_fv, r_fv)
    if np.isfinite(wl): roa_wl.append(wl)
    if np.isfinite(rl): roa_rl.append(rl)
    if np.isfinite(wr): roa_wr.append(wr)

if roa_wl:
    print(f"Wind↔Legacy:  min={min(roa_wl):+.4f}  med={np.median(roa_wl):+.4f}  max={max(roa_wl):+.4f}  pass={sum(1 for v in roa_wl if v>=0.90)}/{len(roa_wl)}")
    print(f"RQ↔Legacy:    min={min(roa_rl):+.4f}  med={np.median(roa_rl):+.4f}  max={max(roa_rl):+.4f}  pass={sum(1 for v in roa_rl if v>=0.90)}/{len(roa_rl)}")
    print(f"Wind↔RQ:      min={min(roa_wr):+.4f}  med={np.median(roa_wr):+.4f}  max={max(roa_wr):+.4f}  pass={sum(1 for v in roa_wr if v>=0.90)}/{len(roa_wr)}")

# ── SALE factors: same ──
print(f"\n{'='*80}")
print(f"  SALE_G_YOY_FAST_SLHTZB: (cum0 - cum4) / |cum4|")
print(f"  三角诊断简表")
print(f"{'='*80}")

sale_wl, sale_rl, sale_wr = [], [], []
for dt in SMOKE_DATES:
    T = pd.Timestamp(dt)
    legacy = load_legacy("SALE_G_YOY_FAST_SLHTZB/n_raw", dt)
    if legacy.empty:
        continue

    w_pit = pit_slice(wind_oa_or, T)
    r_pit = pit_slice(rq_or, T)
    if w_pit.empty or r_pit.empty:
        continue

    def calc_yoy(pit_frame):
        cum0, _ = get_data_at(pit_frame, 0)
        cum4, _ = get_data_at(pit_frame, 4)
        ci = cum0.index.intersection(cum4.index)
        return ((cum0.reindex(ci) - cum4.reindex(ci)) / cum4.reindex(ci).abs()).replace([np.inf, -np.inf], np.nan)

    w_fv = calc_yoy(w_pit)
    r_fv = calc_yoy(r_pit)

    def spear(a, b):
        common = a.index.intersection(b.index)
        aa, bb = a.reindex(common), b.reindex(common)
        mask = aa.notna() & bb.notna()
        if mask.sum() < 10:
            return np.nan
        return stats.spearmanr(aa[mask], bb[mask]).statistic

    wl = spear(w_fv, legacy)
    rl = spear(r_fv, legacy)
    wr = spear(w_fv, r_fv)
    if np.isfinite(wl): sale_wl.append(wl)
    if np.isfinite(rl): sale_rl.append(rl)
    if np.isfinite(wr): sale_wr.append(wr)

if sale_wl:
    print(f"Wind↔Legacy:  min={min(sale_wl):+.4f}  med={np.median(sale_wl):+.4f}  max={max(sale_wl):+.4f}  pass={sum(1 for v in sale_wl if v>=0.90)}/{len(sale_wl)}")
    print(f"RQ↔Legacy:    min={min(sale_rl):+.4f}  med={np.median(sale_rl):+.4f}  max={max(sale_rl):+.4f}  pass={sum(1 for v in sale_rl if v>=0.90)}/{len(sale_rl)}")
    print(f"Wind↔RQ:      min={min(sale_wr):+.4f}  med={np.median(sale_wr):+.4f}  max={max(sale_wr):+.4f}  pass={sum(1 for v in sale_wr if v>=0.90)}/{len(sale_wr)}")
