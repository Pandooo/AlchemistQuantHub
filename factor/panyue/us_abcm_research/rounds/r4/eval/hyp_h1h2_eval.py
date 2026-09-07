"""验证用户假设 H1/H2 (SPEC 0.5.0 ⑧):
H1 美股头部公司纯量价几乎无 alpha, 收益由 beta 驱动 → (a) 分层 IC 与风格中性化 IC (对 beta/size/mom/vol 残差化);
   (b) CAPM 时序 R² 按流动性分层; (c) 分层十分位多空价差。
H2 小盘可做但有效性来自空头 → (d) 分层内 Top/Bottom 十分位相对分层 EW 的 fwd20 超额及贡献占比; (e) 月末 Top20/Bottom20 净费用年化 (E.simulate)。
分数: r3 weekly / r3 daily / r4 daily [+ r4 weekly 若存在]。"""
import sys, warnings, json; warnings.filterwarnings("ignore")
from pathlib import Path
REPO = Path("/Volumes/panyue_ssd/Projects/AlchemistQuantHub"); sys.path.insert(0, str(REPO/"factor/panyue/us_abcm_research/exploration"))
import numpy as np, pandas as pd
from scipy.stats import spearmanr
import ensemble_group_backtest as E, multi_universe_backtest as MU, multi_universe_daily as D
from gild_vs_fmp_backtest import _wide
RR = REPO/"factor/panyue/us_abcm_research/rounds"; OUT = RR/"r4/eval"; OUT.mkdir(exist_ok=True)
roots = {"r3 weekly": RR/"r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri",
         "r3 daily": RR/"r3/results/stage1_serving/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri",
         "r4 daily": RR/"r4/results/stage1_serving/us_abcm_daily_r4_ohlcv_ohlc4_liq1m"}
r4w = RR/"r4/results/stage1_serving/us_abcm_weekly_r4_ohlcv_ohlc4_liq1m"
if (r4w/"2026").exists() and len(list((r4w/"2026").glob("seed_*_score.parquet"))) == 3: roots["r4 weekly"] = r4w
scores = {}
for k, r in roots.items():
    s, _ = E.load_ensemble_scores(serving_root=r); s.index = pd.DatetimeIndex(pd.to_datetime(s.index)).normalize(); scores[k] = s
symbols = scores["r3 weekly"].columns
nom = _wide(E.MDL_CLOSE); dates = nom.index[nom.index >= pd.Timestamp("2006-01-01")]
nom = nom.reindex(index=dates, columns=symbols); fac = _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols)
vol = _wide("gild_us_eq_stock_1d_volume").reindex(index=dates, columns=symbols)
adjdf = nom * fac; adj = adjdf.to_numpy(dtype="float64")
T = adj.shape[0]; fwd = np.full_like(adj, np.nan)
with np.errstate(invalid="ignore", divide="ignore"): fwd[:T-21] = adj[21:] / adj[1:T-20] - 1.0
fwd = pd.DataFrame(fwd, index=dates, columns=symbols)
ret = adjdf.pct_change(fill_method=None)
adv60 = (nom * vol).rolling(60, min_periods=20).mean()
mc = pd.read_parquet(MU.SC/"panel_marketcap.parquet").reindex(index=dates, columns=symbols)
idx = scores["r3 weekly"].index
for s in scores.values(): idx = idx.intersection(s.index)
idx = idx.intersection(dates); pos = dates.get_indexer(idx)
# ── 暴露: beta_252 (对池 EW 日收益), log size, mom 12-1, vol_60, log price ──
mkt = ret.mean(axis=1)                         # 池等权市场
x = mkt.to_numpy(); y = ret.to_numpy(); ok = np.isfinite(y) & np.isfinite(x)[:, None]
yy = np.where(ok, y, 0.0); xx = np.where(ok, x[:, None], 0.0)
def rsum(a, w=252):
    c = np.vstack([np.zeros((1, a.shape[1])), np.cumsum(a, axis=0)]); return c[w:] - c[:-w]
n = rsum(ok.astype(float)); sx = rsum(xx); sy = rsum(yy); sxy = rsum(xx*yy); sxx = rsum(xx*xx); syy = rsum(yy*yy)
with np.errstate(invalid="ignore", divide="ignore"):
    cov = sxy/n - (sx/n)*(sy/n); varx = sxx/n - (sx/n)**2; vary = syy/n - (sy/n)**2
    beta = np.where(n >= 120, cov/varx, np.nan); r2 = np.where(n >= 120, cov**2/(varx*vary), np.nan)
pad = np.full((251, len(symbols)), np.nan)
beta = pd.DataFrame(np.vstack([pad, beta]), index=dates, columns=symbols); capm_r2 = pd.DataFrame(np.vstack([pad, r2]), index=dates, columns=symbols)
size = np.log(mc.where(mc > 0)); mom = adjdf.shift(21) / adjdf.shift(252) - 1; vol60 = ret.rolling(60, min_periods=30).std(); lp = np.log(nom.where(nom > 0))
a = adv60.reindex(index=idx).to_numpy(); rk = pd.DataFrame(a, index=idx, columns=symbols).rank(axis=1, ascending=False).to_numpy()
segs = {"前1000 (大盘)": rk <= 1000, "1000–3000 (中盘)": (rk > 1000) & (rk <= 3000), "3000后 (小微盘)": rk > 3000}
masks = MU.build_masks(dates, np.asarray(symbols).astype(str))
segs["S&P 500"] = masks["sp500"][0][pos]; segs["Russell 1000"] = masks["r1000"][0][pos]
expo = {k: v.reindex(index=idx).to_numpy() for k, v in (("beta", beta), ("size", size), ("mom", mom), ("vol", vol60), ("lprice", lp))}
FW = fwd.reindex(index=idx).to_numpy()
def neutralize(s, m):
    X = np.column_stack([expo[k][m] for k in expo]); okm = np.isfinite(X).all(axis=1) & np.isfinite(s)
    if okm.sum() < 60: return None, None
    Xo = np.column_stack([np.ones(okm.sum()), X[okm]]); b, *_ = np.linalg.lstsq(Xo, s[okm], rcond=None)
    res = s[okm] - Xo @ b; return res, okm
rows = []
for sname, sc in scores.items():
    S = sc.reindex(index=idx).to_numpy()
    for seg, M in segs.items():
        ic_raw, ic_neu, spread, top_ex, bot_ex, ew_ret = [], [], [], [], [], []
        for i in range(len(idx)):
            m = M[i] & np.isfinite(S[i]) & np.isfinite(FW[i])
            if m.sum() < 60: continue
            s, r = S[i][m], FW[i][m]
            ic_raw.append(spearmanr(s, r).correlation)
            res, okm = neutralize(S[i][m], m if False else np.flatnonzero(m)) if False else (None, None)
            # 中性化: 在分层内对暴露回归
            X = np.column_stack([expo[k][i][m] for k in expo]); okx = np.isfinite(X).all(axis=1)
            if okx.sum() >= 60:
                Xo = np.column_stack([np.ones(okx.sum()), X[okx]]); b, *_ = np.linalg.lstsq(Xo, s[okx], rcond=None)
                ic_neu.append(spearmanr(s[okx] - Xo @ b, r[okx]).correlation)
            q = np.quantile(s, [0.1, 0.9]); ew = r.mean()
            top_ex.append(r[s >= q[1]].mean() - ew); bot_ex.append(r[s <= q[0]].mean() - ew); spread.append(r[s >= q[1]].mean() - r[s <= q[0]].mean()); ew_ret.append(ew)
        ic_raw, ic_neu, spread, top_ex, bot_ex = map(np.array, (ic_raw, ic_neu, spread, top_ex, bot_ex))
        rows.append({"分数": sname, "分层": seg, "IC": ic_raw.mean(), "IC胜率": (ic_raw > 0).mean(), "中性化IC": ic_neu.mean() if len(ic_neu) else np.nan,
                     "多空价差%/20d": spread.mean()*100, "价差t": spread.mean()/spread.std()*np.sqrt(len(spread)/20),
                     "多头超额%/20d": top_ex.mean()*100, "空头超额%/20d": bot_ex.mean()*100, "空头占价差比": (-bot_ex.mean())/spread.mean() if spread.mean() else np.nan,
                     "CAPM R²中位": float(np.nanmedian(capm_r2.reindex(index=idx).to_numpy()[M & np.isfinite(S)])), "天数": len(ic_raw)})
tab = pd.DataFrame(rows); pd.set_option("display.width", 250); pd.set_option("display.max_columns", 20)
print("== H1/H2: 分层 IC / 风格中性化 IC (beta,size,mom,vol,price) / 十分位价差 / 多空贡献 / CAPM R² ==")
print(tab.round(3).to_string(index=False))
tab.to_parquet(OUT/"h1h2_table.parquet")
# (e) 月末 Top20 / Bottom20 净费用年化 (分层内), r4 daily 与 r3 weekly
print("\n== 月末 Top20 vs Bottom20 (分层内, 含千1.5, 年化 %) ==")
close = adj
def cal_ann(nav): yrs=(nav.index[-1]-nav.index[0]).days/365.25; return (nav.iloc[-1]**(1/yrs)-1)*100
for sname in [k for k in ("r3 weekly", "r4 daily", "r4 weekly") if k in scores]:
    sc = scores[sname]; sidx = sc.index.intersection(dates); me = D.month_end_signals(pd.DatetimeIndex(sidx), dates)
    segm = {"前1000": (adv60.rank(axis=1, ascending=False) <= 1000), "1000–3000": ((adv60.rank(axis=1, ascending=False) > 1000) & (adv60.rank(axis=1, ascending=False) <= 3000)), "3000后": (adv60.rank(axis=1, ascending=False) > 3000)}
    for seg, M in segm.items():
        E.GROUP_COUNT, E.LEG_SIZE = 10, 20
        sub = sc.loc[dates[me]]; m = M.reindex(index=dates[me], columns=symbols).fillna(False).to_numpy()
        r = E.simulate(sub.where(m), dates, symbols, close, step=1)
        ew = (1 + r["group_returns"].mean(axis=1)).cumprod(); ln = r["ls_nav"]["long"]; sh = r["ls_nav"]["short"]
        g = ((1 + r["group_returns"]).prod() - 1)
        print(f"{sname:10s} {seg:10s} Top20 {cal_ann(ln):+6.1f}  EW {cal_ann(ew):+6.1f}  Top20超额 {cal_ann(ln)-cal_ann(ew):+6.1f} | 空头腿(-G1)年化 {cal_ann(sh):+6.1f} | G1 {g.iloc[0]*100:+6.0f}% G10 {g.iloc[-1]*100:+6.0f}% (全期累计)")
print("saved →", OUT/"h1h2_table.parquet")
