"""gild US_DailyQuote 本地 raw 的数据盘点 (只读, 数据运维口径): 2005-2026 逐年
普通股(74) 主板(76/77/78) 的 marketcap / shareost / volume 覆盖, 日均成交额 (close×volume) 分布,
换手率分布, 以及流动性池 Top-N 的年际留存。输出 parquet + 文本表。"""
import sys, glob, warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
RAW = ".data/raw/gild/us_eq_stock_quote_1d"
OUT = sys.argv[1]
cols = ["innercode","secucategory","secumarket","tradingday","close","volume","turnovervalue","marketcap","shareost"]
rows = []; per_year_stats = {}; top_sets = {}
ADV_TH = [0.5e6, 1e6, 2e6, 5e6, 10e6, 20e6]
for y in range(2005, 2027):
    df = pd.read_parquet(f"{RAW}/{y}.parquet", columns=cols)
    df = df[(df.secucategory == 74) & (df.secumarket.isin([76, 77, 78]))]
    ndays = df.tradingday.nunique()
    g = df.groupby("innercode")
    n_rows = g.size()
    dv = (df.close * df.volume)                      # 美元成交额 (close 未复权 × 股数)
    df = df.assign(dv=dv, tr=df.volume / df.shareost.where(df.shareost > 0))
    g = df.groupby("innercode")
    st = pd.DataFrame({
        "n_rows": n_rows,
        "mcap_cov": g.marketcap.apply(lambda s: s.notna().mean()),
        "sh_cov": g.shareost.apply(lambda s: (s > 0).mean()),
        "tv_cov": g.turnovervalue.apply(lambda s: s.notna().mean()),
        "vol_cov": g.volume.apply(lambda s: (s > 0).mean()),
        "adv_med": g.dv.median(),
        "adv_mean": g.dv.mean(),
        "tr_med": g.tr.median(),
        "mcap_med": g.marketcap.median(),
        "zero_vol_frac": g.volume.apply(lambda s: (s.fillna(0) <= 0).mean()),
    })
    st = st[st.n_rows >= max(20, 0.5 * ndays)]       # 当年至少有一半交易日报价
    per_year_stats[y] = st
    r = {"year": y, "days": ndays, "n_names": len(st),
         "mcap_ok": int((st.mcap_cov >= 0.9).sum()), "sh_ok": int((st.sh_cov >= 0.9).sum()),
         "tv_ok": int((st.tv_cov >= 0.9).sum()), "vol_ok": int((st.vol_cov >= 0.9).sum())}
    for th in ADV_TH: r[f"adv>={th/1e6:g}M"] = int((st.adv_med >= th).sum())
    adv_sorted = st.adv_med.sort_values(ascending=False)
    for k in (1000, 2000, 3000, 4000): r[f"adv@{k}"] = float(adv_sorted.iloc[k-1]) if len(adv_sorted) >= k else np.nan
    for k in (1000, 2000, 3000): top_sets[(y, k)] = set(adv_sorted.index[:k])
    for th in (0.001, 0.002, 0.005): r[f"tr>={th*100:g}%"] = int((st.tr_med >= th).sum())
    r["tr_med_all"] = float(st.tr_med.median())
    mc_sorted = st.mcap_med.dropna().sort_values(ascending=False)
    for k in (1000, 3000): r[f"mcap@{k}"] = float(mc_sorted.iloc[k-1]) if len(mc_sorted) >= k else np.nan
    rows.append(r); print(y, r["n_names"], r["mcap_ok"], r["sh_ok"], r["adv>=1M"], f"adv@3000={r['adv@3000']:.3g}", flush=True)
res = pd.DataFrame(rows).set_index("year")
# 年际留存: 上一年 Top-k 在本年仍在 Top-k 的比例 / 仍有报价的比例
for k in (1000, 2000, 3000):
    keep, alive = [], []
    for y in range(2005, 2027):
        if (y-1, k) not in top_sets: keep.append(np.nan); alive.append(np.nan); continue
        prev = top_sets[(y-1, k)]; cur = top_sets[(y, k)]; names = set(per_year_stats[y].index)
        keep.append(len(prev & cur) / len(prev)); alive.append(len(prev & names) / len(prev))
    res[f"keep@{k}"] = keep; res[f"alive@{k}"] = alive
res.to_parquet(f"{OUT}/liq_coverage_by_year.parquet")
pd.concat({y: s for y, s in per_year_stats.items()}, names=["year","innercode"]).to_parquet(f"{OUT}/liq_stats_by_name_year.parquet")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
print(res.round(3).to_string())
