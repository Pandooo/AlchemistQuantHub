"""第一件事: 撤单因子是不是流动性因子 —— 两层检验。
① 逐日截面: 因子值 vs 成交额 / 市值 / 换手率代理(成交额÷市值) 的 Spearman, 取时序均值与分位
② 月末十分组 (与回测同口径): 各组成交额/市值/换手率中位数, 组号 vs 流动性 的 Spearman (单调性)
对象: 第五轮全市场最优 (小单 4–8% 全部撤单·5日) + 大单对照 (大单 4–8% 10秒–1分·10日)
"""
import sys, numpy as np, pandas as pd
sys.path.insert(0, ".")
from quant_core.data.matrix import MatrixAdapter
from scipy.stats import spearmanr
A = MatrixAdapter()
def load(nm):
    m = A.get_matrix(nm, warn_stale=False)
    if m.index.nlevels > 1: m = m.groupby(level=-1).last()
    m.index = pd.to_datetime(m.index); return m.astype(float)
turn = load("ricequant_cn_eq_stock_quote_1d_total_turnover"); mcap = load("ricequant_cn_eq_stock_valuation_1d_market_cap")
turn = turn.loc["2020-01-01":"2026-03-31"]; mcap = mcap.reindex(turn.index)
cols = turn.columns.intersection(mcap.columns)
turn, mcap = turn[cols], mcap[cols]
turn20 = turn.rolling(20, min_periods=10).mean()                       # 20 日均成交额, 去掉单日噪声
tor = turn20 / mcap                                                     # 换手率代理
FACS = {"小单·4–8%·全部撤单·5日 (第五轮全市场最优)": "r59/factors/L2C5_K0_VS_F6_N5",
        "大单·4–8%·10秒–1分·10日 (多空价差最高)": "r59/factors/L2C5_K1_VX_F6_N10",
        "小单·±0.1%·全部撤单·5日 (近档对照)": "r59/factors/L2C5_K0_VS_F0_N5"}
rows = []; grp_rows = []
for lab, rel in FACS.items():
    s = pd.read_parquet(f"factor/panyue/l2_cancel_rhythm/rounds/{rel}/score.parquet"); s.index = pd.to_datetime(s.index)
    s = s.reindex(index=turn.index, columns=cols)
    # ① 逐日截面秩相关
    ics = {}
    for nm, X in [("成交额20日", turn20), ("市值", mcap), ("换手率代理", tor)]:
        r = []
        for d in s.index[::5]:                                             # 每 5 日一截面, 够用且快
            a, b = s.loc[d], X.loc[d]; m = a.notna() & b.notna() & (b > 0)
            if m.sum() > 500: r.append(spearmanr(a[m], b[m]).correlation)
        r = pd.Series(r); ics[nm] = (r.mean(), r.quantile(.1), r.quantile(.9), (r > 0).mean())
    rows.append({"因子": lab, **{f"ρ({k})均值": round(v[0], 3) for k, v in ics.items()},
                 **{f"ρ({k})>0占比": round(v[3], 2) for k, v in ics.items()}})
    # ② 月末十分组, 各组流动性中位数
    me = s.index.to_series().groupby(s.index.to_period("M")).last().values
    acc = {k: [] for k in ("成交额20日", "市值", "换手率代理")}
    for d in me:
        a = s.loc[d]; m = a.notna()
        if m.sum() < 300: continue
        g = pd.qcut(a[m].rank(method="first"), 10, labels=False)
        for nm, X in [("成交额20日", turn20), ("市值", mcap), ("换手率代理", tor)]:
            x = X.loc[d].reindex(a[m].index); acc[nm].append(x.groupby(g).median())
    for nm in acc:
        med = pd.concat(acc[nm], axis=1).median(axis=1)                   # 各组跨月中位
        rho = spearmanr(range(10), med.values).correlation
        grp_rows.append({"因子": lab, "流动性指标": nm, "单调性ρ(组号→流动性)": round(rho, 3),
                         "G0": f"{med.iloc[0]:.3g}", "G4": f"{med.iloc[4]:.3g}", "G9": f"{med.iloc[9]:.3g}", "G9/G0": round(med.iloc[9] / med.iloc[0], 2)})
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 20)
print("=== ① 逐日截面: 因子值 vs 流动性 的秩相关 ===\n" + pd.DataFrame(rows).to_string(index=False))
print("\n=== ② 月末十分组: 各组流动性中位数与单调性 (G0=因子最低, G9=最高) ===\n" + pd.DataFrame(grp_rows).to_string(index=False))
pd.DataFrame(rows).to_csv("logs/runs/liquidity_cs.csv", index=False); pd.DataFrame(grp_rows).to_csv("logs/runs/liquidity_grp.csv", index=False)
