"""r4 (流动性域) daily alpha_mean raw 因子强度: 日度 RankIC 均值 / ICIR / 胜率, 分域 (七池+全市场), 流动性分层;
对照 r3 daily / r3 weekly (宽域) 同轴同标签。标签 = pack 口径 fwd20: close[t+21]/close[t+1]-1 (T+1 收盘进, 持 20 日)。"""
import sys, warnings, json; warnings.filterwarnings("ignore")
from pathlib import Path
REPO = Path("/Volumes/panyue_ssd/Projects/AlchemistQuantHub"); sys.path.insert(0, str(REPO/"factor/panyue/us_abcm_research/exploration"))
import numpy as np, pandas as pd
from scipy.stats import spearmanr
import ensemble_group_backtest as E, multi_universe_backtest as MU
from gild_vs_fmp_backtest import _wide
RR = REPO/"factor/panyue/us_abcm_research/rounds"
R4D = RR/"r4/results/stage1_serving/us_abcm_daily_r4_ohlcv_ohlc4_liq1m"; R4W = RR/"r4/results/stage1_serving/us_abcm_weekly_r4_ohlcv_ohlc4_liq1m"
R3D = RR/"r3/results/stage1_serving/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri"
R3W = RR/"r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
OUT = RR/"r4/eval"; OUT.mkdir(parents=True, exist_ok=True)

def fwd_returns(close, h):
    T = close.shape[0]; out = np.full_like(close, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        out[:T-h-1] = close[h+1:] / close[1:T-h] - 1.0
    return out

scores = {}
for name, root in (("r4 daily", R4D), ("r4 weekly", R4W), ("r3 daily", R3D), ("r3 weekly", R3W)):
    s, _ = E.load_ensemble_scores(serving_root=root); s.index = pd.DatetimeIndex(pd.to_datetime(s.index)).normalize(); scores[name] = s
symbols = scores["r4 daily"].columns
for k, s in scores.items(): assert s.columns.equals(symbols), k
nom = _wide(E.MDL_CLOSE); dates = nom.index[nom.index >= pd.Timestamp("2006-01-01")]
nom = nom.reindex(index=dates, columns=symbols); fac = _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols)
vol = _wide("gild_us_eq_stock_1d_volume").reindex(index=dates, columns=symbols)
adj = (nom * fac).to_numpy(dtype="float64")
fwd = pd.DataFrame(fwd_returns(adj, 20), index=dates, columns=symbols)
adv60 = (nom * vol).rolling(60, min_periods=20).mean()
masks = MU.build_masks(dates, np.asarray(symbols).astype(str))
pools = [("全市场", None), ("S&P 500", "sp500"), ("NASDAQ-100", "ndx100"), ("Russell 1000", "r1000"), ("TMT", "tmt"), ("价值", "value"), ("成长", "growth"), ("高分红", "highdiv")]
idx = scores["r4 daily"].index.intersection(scores["r3 daily"].index).intersection(scores["r3 weekly"].index).intersection(dates)
pos = dates.get_indexer(idx)
scores["r4 daily"].to_parquet(OUT/"daily_alpha_mean_r4.parquet"); scores["r4 weekly"].to_parquet(OUT/"weekly_alpha_mean_r4.parquet"); scores["r3 daily"].to_parquet(OUT/"daily_alpha_mean_r3.parquet")
r4_finite = scores["r4 daily"].reindex(index=idx).notna()

def ic_series(score, mask=None, restrict=None, bucket=None):
    out = []
    sc = score.reindex(index=idx); fw = fwd.reindex(index=idx)
    for i, t in enumerate(idx):
        s = sc.iloc[i].to_numpy(); r = fw.iloc[i].to_numpy(); ok = np.isfinite(s) & np.isfinite(r)
        if mask is not None: ok &= mask[pos[i]]
        if restrict is not None: ok &= restrict.iloc[i].to_numpy()
        if bucket is not None: ok &= bucket[i]
        if ok.sum() < 30: out.append(np.nan); continue
        out.append(spearmanr(s[ok], r[ok]).correlation)
    return pd.Series(out, index=idx)

def summ(ic):
    ic = ic.dropna(); return {"IC均值": ic.mean(), "ICIR": ic.mean()/ic.std(), "胜率": (ic > 0).mean(), "天数": int(len(ic))}

rows = {}; ics_all = {}
for sname, sc in scores.items():
    for pname, key in pools:
        m = masks[key][0] if key else None
        ic = ic_series(sc, m); rows[(sname, pname)] = summ(ic)
        if key is None: ics_all[sname] = ic
    # 公平对照: 宽域分数只在 r4 域 (r4 有分数的标的) 内算
    if sname != "r4 daily":
        rows[(sname + " @r4域", "全市场")] = summ(ic_series(sc, None, r4_finite))
tab = pd.DataFrame(rows).T; tab.index.names = ["分数", "池"]
pd.set_option("display.width", 200)
print("== 日度 RankIC (fwd20 = close[t+21]/close[t+1]-1), 2020–2026 ==")
print(tab.unstack("池").round(3).to_string())
print("\n== 全市场逐年 (IC 均值 | 胜率) ==")
yr = pd.DataFrame({k: v.groupby(v.index.year).agg(["mean", lambda x: (x > 0).mean()]).stack() for k, v in ics_all.items()})
yr.index = [f"{y} {'IC' if n=='mean' else '胜率'}" for y, n in yr.index]; print(yr.round(3).to_string())
# 流动性分层: ADV60 在当日全池 (有 ADV) 内降序名次
print("\n== 流动性分层 IC (ADV60 名次, 2020–2026) ==")
a = adv60.reindex(index=idx).to_numpy(); rk = pd.DataFrame(a, index=idx, columns=symbols).rank(axis=1, ascending=False).to_numpy()
buckets = {"前1000": rk <= 1000, "1000–3000": (rk > 1000) & (rk <= 3000), "3000后": rk > 3000}
brows = {}
for sname, sc in scores.items():
    for bname, b in buckets.items(): brows[(sname, bname)] = summ(ic_series(sc, None, None, b))
bt = pd.DataFrame(brows).T; bt.index.names = ["分数", "分层"]; print(bt.unstack("分层").round(3).to_string())
# r4 覆盖: 每日有分数的名数 + Top10% 构成
n4 = r4_finite.sum(axis=1); print(f"\n== r4 daily 每日有分数名数: 均值 {n4.mean():.0f} / min {n4.min()} / max {n4.max()} (r3 daily: 均值 {scores['r3 daily'].reindex(index=idx).notna().sum(axis=1).mean():.0f}) ==")
s4 = scores["r4 daily"].reindex(index=idx).to_numpy(); top = s4 >= np.nanquantile(s4, 0.9, axis=1, keepdims=True)
comp = {b: float((top & bk).sum() / top.sum()) for b, bk in buckets.items()}; print("r4 daily Top10% 构成 (按 ADV 名次):", {k: round(v, 3) for k, v in comp.items()})
json.dump({"ic_table": {f"{a}|{b}": v for (a, b), v in rows.items()}, "bucket": {f"{a}|{b}": v for (a, b), v in brows.items()}, "top10_composition": comp}, open(OUT/"ic_summary.json", "w"), ensure_ascii=False, indent=1, default=float)
tab.to_parquet(OUT/"ic_table.parquet"); print("saved →", OUT)
