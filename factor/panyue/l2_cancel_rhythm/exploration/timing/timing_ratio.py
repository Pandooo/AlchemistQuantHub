"""比值信号 · 分子分母各自平滑 (用户 2026-09-20): 分子 = 早午开盘×≤10秒×≥4%×大单撤单笔数, 分母 = 活跃度基准;
信号 = MA_N(分子) / MA_N(分母) → 120 日滚动分位 → 5 档 → 每档 T+1 做多持 5 根 (非重叠) → 各档收益 + 全期/逐年单调性。
对照: 不平滑 / 先除再平滑 (用户否定的方式)。"""
import sys, itertools, numpy as np, pandas as pd
sys.path.insert(0, ".")
from quant_core.data.matrix import MatrixAdapter
from scipy.stats import spearmanr
START = "2021-09-01"; WIN = 120; K = 5; N_HOLD = 5
V = pd.read_parquet(".data/cache/panyue_timing_hs300_vol_daily/panel.parquet"); V.index = pd.to_datetime(V.index)
P = pd.read_parquet(".data/cache/panyue_timing_hs300_vx_cancel_daily/panel.parquet"); P.index = pd.to_datetime(P.index)
A = MatrixAdapter(); px = A.get_matrix("ricequant_cn_eq_index_quote_1d_close", columns=["000300.XSHG"], warn_stale=False)
if px.index.nlevels > 1: px = px.groupby(level=-1).last()
px = px["000300.XSHG"].astype(float); px.index = pd.to_datetime(px.index); px = px.dropna()
# 体量面板列: v{体量}_s{0=≤10s,1=全部}_d{0=≥4%,1=全距离}_t{0=早午开盘,1=中段,2=全天}_c
num = V["v3_s0_d0_t0_c"] + V["v4_s0_d0_t0_c"]                                    # 分子: 大单(≥100万) ≤10s ≥4% 早午开盘
DEN = {"同时段大单全撤单": V["v3_s1_d1_t0_c"] + V["v4_s1_d1_t0_c"],
       "同时段全体量撤单": sum(V[f"v{i}_s1_d1_t0_c"] for i in range(5)),
       "全天大单全撤单": V["v3_s1_d1_t2_c"] + V["v4_s1_d1_t2_c"],
       "成交额(亿)": P["act_trade_amount"].reindex(V.index) / 1e8}
idx = V.loc[START:].index; yr = idx.year
pxi = px.reindex(px.index.union(idx)).ffill(); pos_of = {d: i for i, d in enumerate(pxi.index)}
def hold_ret(d, n):
    i = pos_of.get(d); return np.nan if (i is None or i + 1 + n >= len(pxi)) else float(pxi.iloc[i + 1 + n] / pxi.iloc[i + 1] - 1)
def bins_test(sig):
    s = sig.reindex(idx); q = s.rolling(WIN, min_periods=60).apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True)
    b = np.floor(q * K).clip(upper=K - 1); rec = []
    for k in range(K):
        last = None
        for d in b.index[b == k]:
            i = pos_of[d]
            if last is not None and i <= last + N_HOLD: continue
            r = hold_ret(d, N_HOLD)
            if np.isfinite(r): rec.append((k, d, r)); last = i
    df = pd.DataFrame(rec, columns=["档", "日期", "r"])
    m = df.groupby("档")["r"].mean(); rho = spearmanr(m.index, m.values).correlation
    yrs = {}
    for y, g in df.groupby(df.日期.dt.year):
        mm = g.groupby("档")["r"].mean()
        if len(mm) == K and g.groupby("档").size().min() >= 4: yrs[y] = spearmanr(mm.index, mm.values).correlation
    return dict(全期ρ=round(rho, 3), 档均值=[round(v * 100, 3) for v in m.values], 档0年化=round(m.iloc[0] * 243 / N_HOLD * 100, 1), 档4年化=round(m.iloc[-1] * 243 / N_HOLD * 100, 1),
                逐年ρ={y: round(v, 2) for y, v in yrs.items()}, 逐年同号=f"{sum(1 for v in yrs.values() if v > 0)}/{len(yrs)}", 逐年ρ均值=round(float(np.mean(list(yrs.values()))), 3) if yrs else np.nan, 样本=int(df.groupby('档').size().mean()))
rows = []
rows.append({"信号": "绝对笔数 · 不平滑 (基线)", **bins_test(num)})
for n in (5, 10, 20): rows.append({"信号": f"绝对笔数 · {n}日均", **bins_test(num.rolling(n, min_periods=max(2, n // 2)).mean())})
for dn, den in DEN.items():
    den = den.replace(0, np.nan)
    rows.append({"信号": f"比值/{dn} · 不平滑", **bins_test(num / den)})
    for n in (5, 10, 20):
        ma = lambda x: x.rolling(n, min_periods=max(2, n // 2)).mean()
        rows.append({"信号": f"比值/{dn} · 分子分母各{n}日均", **bins_test(ma(num) / ma(den))})
        rows.append({"信号": f"比值/{dn} · 先除再{n}日均 (对照)", **bins_test(ma(num / den))})
df = pd.DataFrame(rows); df.to_csv("logs/runs/timing_ratio.csv", index=False)
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 30); pd.set_option("display.max_colwidth", 40)
print(f"起点 {START} · 120 日分位 · 5 档 · 持 5 根非重叠 · 逐年 ρ 要求每档 ≥4 样本\n")
print(df[["信号", "全期ρ", "逐年同号", "逐年ρ均值", "档0年化", "档4年化", "样本", "档均值"]].to_string(index=False))
print("\n=== 逐年 ρ 明细 (分子分母各自平滑的) ===")
for _, r in df[df.信号.str.contains("各") | df.信号.str.contains("基线")].iterrows(): print(f"  {r.信号:34s} {r.逐年ρ}")
