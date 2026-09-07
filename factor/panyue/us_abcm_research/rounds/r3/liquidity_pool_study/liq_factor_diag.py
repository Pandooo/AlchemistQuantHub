"""因子侧流动性诊断: weekly raw 分数在不同流动性分层内的 IC / 多头构成 / 多头超额。
假设检验: 模型是否主要学到了低流动性股票的特征 (alpha 集中在非可交易段)。"""
import sys, warnings; warnings.filterwarnings("ignore")
sys.path.insert(0, "factor/panyue/us_abcm_research/exploration")
import numpy as np, pandas as pd, torch
from scipy.stats import spearmanr
import ensemble_group_backtest as E
from gild_vs_fmp_backtest import _wide
OUT = sys.argv[1]
pack = torch.load(E.PACK_PATH, map_location="cpu", weights_only=False)
dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize(); symbols = np.asarray(pack["symbols"]).astype(str)
nom = _wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols)
fac = _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols)
vol = _wide("gild_us_eq_stock_1d_volume").reindex(index=dates, columns=symbols)
adj = nom * fac
dv = (nom * vol)
adv60 = dv.rolling(60, min_periods=20).mean()           # 过去 60 日日均成交额 (美元), PIT
fwd20 = adj.shift(-20) / adj - 1
wk, _ = E.load_ensemble_scores(); wk = wk.reindex(columns=symbols)
idx = wk.index.intersection(dates)
H = 20
rows = []
for t in idx[::5]:                                    # 每 5 个交易日抽样一次, 降噪足够
    s = wk.loc[t]; a = adv60.loc[t]; r = fwd20.loc[t]
    ok = s.notna() & a.notna() & r.notna() & (a > 0)
    if ok.sum() < 500: continue
    s, a, r = s[ok], a[ok], r[ok]
    rk = a.rank(ascending=False)                       # 1 = 最流动
    buckets = {"ADV rank≤1000": rk <= 1000, "1000<rank≤3000": (rk > 1000) & (rk <= 3000), "rank>3000": rk > 3000,
               "ADV≥$5M": a >= 5e6, "$1M≤ADV<$5M": (a >= 1e6) & (a < 5e6), "ADV<$1M": a < 1e6, "全池": ok[ok]}
    top_dec = s >= s.quantile(0.9); top20 = s.rank(ascending=False) <= 20
    rec = {"date": t, "n": int(ok.sum()), "n_adv>=1M": int((a >= 1e6).sum()), "n_adv>=5M": int((a >= 5e6).sum())}
    for name, m in buckets.items():
        if m.sum() >= 50:
            rec[f"IC|{name}"] = spearmanr(s[m], r[m]).correlation
            rec[f"topdec_ret|{name}"] = r[m & top_dec].mean() - r[m].mean()   # 桶内多头相对桶均值
        rec[f"share_topdec|{name}"] = (m & top_dec).sum() / top_dec.sum()
        rec[f"share_top20|{name}"] = (m & top20).sum() / top20.sum()
        rec[f"share_pool|{name}"] = m.mean()
    # 只在流动池 (rank≤3000) 内选 Top 十分位 vs 全池 Top 十分位 的前瞻收益 (不含费)
    liq = rk <= 3000
    rec["fwd_topdec_full"] = r[top_dec].mean(); rec["fwd_topdec_liq3000"] = r[liq & (s >= s[liq].quantile(0.9))].mean()
    rec["fwd_pool_full"] = r.mean(); rec["fwd_pool_liq3000"] = r[liq].mean()
    rows.append(rec)
df = pd.DataFrame(rows).set_index("date"); df.to_parquet(f"{OUT}/liq_factor_diag.parquet")
pd.set_option("display.width", 220)
ics = df.filter(like="IC|"); 
summ = pd.DataFrame({"IC均值": ics.mean(), "ICIR": ics.mean()/ics.std(), "IC>0": (ics > 0).mean()})
summ.index = [i.replace("IC|", "") for i in summ.index]
print("== 分层 IC (weekly raw, 20 日前瞻, 每 5 日抽样, 2020-2026) =="); print(summ.round(3).to_string())
comp = pd.DataFrame({"池占比": df.filter(like="share_pool|").mean().values, "Top10%占比": df.filter(like="share_topdec|").mean().values, "Top20占比": df.filter(like="share_top20|").mean().values}, index=[c.replace("share_pool|", "") for c in df.filter(like="share_pool|").columns])
print("\n== 多头构成 (均值) =="); print(comp.round(3).to_string())
td = df.filter(like="topdec_ret|"); td.columns = [c.replace("topdec_ret|", "") for c in td.columns]
print("\n== 桶内 Top10% 相对桶均值的 20 日前瞻超额 (均值 %, 年化≈×12.6) =="); print((td.mean()*100).round(2).to_string())
print("\n== Top 十分位 20 日前瞻收益: 全池 vs 仅流动前 3000 =="); print((df[["fwd_topdec_full","fwd_pool_full","fwd_topdec_liq3000","fwd_pool_liq3000"]].mean()*100).round(2).to_string())
print("\n== 池规模 =="); print(df[["n","n_adv>=1M","n_adv>=5M"]].describe().loc[["mean","min","max"]].round(0).to_string())
yr = df.groupby(df.index.year)[["IC|全池","IC|ADV rank≤1000","IC|1000<rank≤3000","IC|rank>3000"]].mean().round(3)
print("\n== 逐年分层 IC =="); print(yr.to_string())
