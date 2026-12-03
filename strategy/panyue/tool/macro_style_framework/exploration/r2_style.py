"""r2 自建四风格因子与风格指数 (SPEC.4.2 v0 设计) + H4 (估值扩张 → 未来扩表)。

只读 matrix 与标准因子得分。月末出暴露, 次月首个交易日收盘换仓 (T0 信号 / T+1 收盘)。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r2_style.py
输出: rounds/r2/results/ (r2_summary.json + 若干 csv/parquet)
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[5]
OUT = Path(__file__).resolve().parents[1] / "rounds" / "r2" / "results"
OUT.mkdir(parents=True, exist_ok=True)
A = MatrixAdapter()

SIG_START, SIG_END = "2009-12-01", "2026-05-31"    # 信号月末范围 → 持有期 2010-01 ~ 2026-06
LOAD_START, LOAD_END = "2009-06-01", "2026-07-10"
STYLES = ["lvd", "micro", "valq", "growth"]
STYLE_CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长"}
BARRA = ["size", "beta", "momentum", "residual_volatility", "non_linear_size", "book_to_price",
         "liquidity", "earnings_yield", "growth", "leverage"]
BENCH = "000985.XSHG"
TOP_PCT = 0.10
MIN_LISTED_DAYS = 120
RESID_THRESHOLD = 0.5

# SPEC.4.2.1 先验风格阶段表 (事前登记, 不得事后改)
STAGES = [
    (1, "2010-01-01", "2010-11-30", ["micro", "growth"], ["lvd"]),
    (2, "2011-01-01", "2011-12-31", ["lvd"], ["micro"]),
    (3, "2013-01-01", "2014-02-28", ["growth"], ["lvd"]),
    (4, "2014-11-01", "2014-12-31", ["lvd"], ["growth"]),
    (5, "2015-01-01", "2015-05-31", ["growth", "micro"], ["lvd"]),
    (6, "2017-01-01", "2017-12-31", ["valq", "lvd"], ["micro"]),
    (7, "2018-02-01", "2018-10-31", ["lvd"], ["growth", "micro"]),
    (8, "2019-01-01", "2021-02-28", ["valq", "growth"], ["lvd", "micro"]),
    (9, "2021-03-01", "2021-11-30", ["micro"], ["valq"]),
    (10, "2022-01-01", "2022-10-31", ["lvd"], ["growth", "valq"]),
    (11, "2023-02-01", "2023-12-31", ["lvd", "micro"], ["growth", "valq"]),
    (12, "2024-01-01", "2024-02-05", ["lvd"], ["micro"]),
    (13, "2024-02-06", "2024-09-23", ["lvd"], ["micro", "growth"]),
    (14, "2024-09-24", "2024-12-31", ["growth", "micro"], ["lvd"]),
    (15, "2025-04-01", "2025-09-30", ["growth", "micro"], ["valq"]),
]


def mat(name: str, start=LOAD_START, end=LOAD_END) -> pd.DataFrame:
    df = A.get_matrix(name)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    return df.sort_index().loc[start:end]


def score(code: str) -> pd.DataFrame:
    df = pd.read_parquet(ROOT / ".data" / "factor" / "result" / code / "score.parquet")
    df.index = pd.to_datetime(df.index)
    return df.sort_index().loc[LOAD_START:LOAD_END]


def at(df: pd.DataFrame, dates: pd.DatetimeIndex, cols: pd.Index, limit: int = 5) -> pd.DataFrame:
    """取各信号日的截面 (向前回看至多 limit 个自然行), 对齐到统一股票列。"""
    out = df.reindex(df.index.union(dates)).sort_index()
    if limit > 0:
        out = out.ffill(limit=limit)
    return out.reindex(dates).reindex(columns=cols)


def winsor_z(x: pd.DataFrame, mask: pd.DataFrame) -> pd.DataFrame:
    x = x.where(mask)
    med = x.median(axis=1)
    mad = x.sub(med, axis=0).abs().median(axis=1)
    lo, hi = med - 5 * mad, med + 5 * mad
    x = x.clip(lower=lo, upper=hi, axis=0)
    return x.sub(x.mean(axis=1), axis=0).div(x.std(axis=1).replace(0, np.nan), axis=0)


def wls_r2(y: np.ndarray, X: np.ndarray, w: np.ndarray):
    sw = np.sqrt(w)
    beta, *_ = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)
    resid = y - X @ beta
    ybar = np.average(y, weights=w)
    return beta, 1 - np.sum(w * resid ** 2) / np.sum(w * (y - ybar) ** 2)


# ════════════════════════ 1. 装载 ════════════════════════
print("[1] 装载 matrix ...", flush=True)
px = mat("ricequant_cn_eq_stock_quote_1d_close_adj", "2000-01-01")
listed_days = px.notna().cumsum()
px = px.loc[LOAD_START:].ffill()
cols = px.columns
days = px.index
listed_days = listed_days.loc[LOAD_START:]
amt = mat("ricequant_cn_eq_stock_quote_1d_total_turnover").reindex(columns=cols)
amt20 = amt.rolling(20, min_periods=10).mean()
mv = mat("gild_cn_eq_stock_valuation_1d_negotiablemv").reindex(columns=cols)
st = mat("ricequant_cn_cs_st").reindex(columns=cols)
susp = mat("ricequant_cn_eq_stock_quote_1d_suspended").reindex(columns=cols)
dy = mat("ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm").reindex(columns=cols)
pb = mat("gild_cn_eq_stock_valuation_1d_pb", "2008-01-01").reindex(columns=cols)
sw = mat("ricequant_cn_eq_stock_industry_sw1_firstindustrycode", "2005-01-01").reindex(columns=cols)
barra = {k: mat(f"mkt_cn_eq_stock_barra_cne5_1d_{k}").reindex(columns=cols) for k in BARRA}
idx_px = mat("ricequant_cn_eq_index_quote_1d_close").ffill()

month_last = pd.Series(days, index=days).groupby([days.year, days.month]).last()
month_first = pd.Series(days, index=days).groupby([days.year, days.month]).first()
sig = pd.DatetimeIndex(month_last[(month_last >= SIG_START) & (month_last <= SIG_END)].values)
entry_all = pd.DatetimeIndex(month_first.values)
entry = pd.DatetimeIndex([entry_all[entry_all > d][0] for d in sig])           # 次月首个交易日
exit_ = pd.DatetimeIndex(list(entry[1:]) + [entry_all[entry_all > entry[-1]][0]])
print(f"    信号月末 {len(sig)} 个: {sig[0].date()} ~ {sig[-1].date()}; 末期持有 {entry[-1].date()} → {exit_[-1].date()}", flush=True)

# ════════════════════════ 2. 域与描述符 ════════════════════════
print("[2] 域与描述符 ...", flush=True)
mv_s = at(mv, sig, cols)
univ = ((at(listed_days, sig, cols, 0) >= MIN_LISTED_DAYS)
        & at(st, sig, cols, 0).isna()
        & at(susp, sig, cols, 0).isna()
        & (at(amt, sig, cols, 0) > 0)
        & mv_s.notna() & (mv_s > 0))
B = {k: at(v, sig, cols) for k, v in barra.items()}
dy_s = at(dy, sig, cols).fillna(0.0)                          # 不分红 = 股息率 0
lamt = np.log(at(amt20, sig, cols).where(lambda x: x > 0))
roe, gpm, roestb = (at(score(c), sig, cols) for c in ("roe_ttm", "gpm_ttm", "roe_rank_stb_3y"))
fgrow = at(score("forecast_np_yoy_fy1"), sig, cols)

print("    总资产同比 (按信号日的公告可见切片) ...", flush=True)
ta_rows = []
for d in sig:
    ta = A.get_matrix("ricequant_cn_eq_stock_fin_bs_all_total_assets", T=d.strftime("%Y-%m-%d"))
    if ta.index.nlevels > 1:
        ta = ta.droplevel([n for n in ta.index.names if n != "biz_date"])
    arr = ta.sort_index().reindex(columns=cols).values[-10:].astype(float)   # 每只股票: 最新已披露季度 vs 其 4 个季度前
    valid = ~np.isnan(arr)
    pos = arr.shape[0] - 1 - np.argmax(valid[::-1], axis=0)
    jj = np.arange(arr.shape[1])
    now = np.where(valid.any(axis=0), arr[pos, jj], np.nan)
    prev = np.where(pos - 4 >= 0, arr[np.clip(pos - 4, 0, None), jj], np.nan)
    ta_rows.append(pd.Series(now / prev - 1, index=cols))
ta_yoy = pd.DataFrame(ta_rows, index=sig).replace([np.inf, -np.inf], np.nan)

DESC = {
    "lvd": [("股息率TTM", dy_s, +1), ("残差波动", B["residual_volatility"], -1), ("Beta", B["beta"], -1)],
    "micro": [("对数流通市值", B["size"], -1), ("残差波动", B["residual_volatility"], +1), ("对数20日均成交额", lamt, -1)],
    "valq": [("ROE_TTM", roe, +1), ("毛利率TTM", gpm, +1), ("ROE稳定性", roestb, +1)],
    "growth": [("Barra成长", B["growth"], +1), ("账面市值比", B["book_to_price"], -1), ("总资产同比", ta_yoy, +1), ("一致预期净利增速", fgrow, +1)],
}
S = {}
desc_cov = {}
for s, items in DESC.items():
    zs = [sign * winsor_z(x, univ) for _, x, sign in items]
    desc_cov[s] = {n: round(float((x.where(univ).notna().sum(axis=1) / univ.sum(axis=1)).mean()), 3) for n, x, _ in items}
    stack = np.stack([z.values for z in zs])
    cnt = np.sum(~np.isnan(stack), axis=0)
    raw = pd.DataFrame(np.where(cnt >= 2, np.nanmean(stack, axis=0), np.nan), index=sig, columns=cols)
    S[s] = raw.sub(raw.mean(axis=1), axis=0).div(raw.std(axis=1), axis=0).where(univ)
score_cov = {s: round(float((S[s].notna().sum(axis=1) / univ.sum(axis=1)).mean()), 3) for s in STYLES}
print("    域内股票数 (首/中/末):", int(univ.iloc[0].sum()), int(univ.iloc[len(sig) // 2].sum()), int(univ.iloc[-1].sum()), flush=True)
print("    得分覆盖率:", score_cov, flush=True)

# 持有期收益 (次月首日收盘 → 再次月首日收盘)
P_e, P_x = px.reindex(entry).values, px.reindex(exit_).values
R = pd.DataFrame(P_x / P_e - 1, index=sig, columns=cols)
ind_s = at(sw, sig, cols, 400)

# ════════════════════════ 3. 截面回归 ════════════════════════
print("[3] 月度截面回归 ...", flush=True)
models = ["M2_size_bp", "M4_four_style", "MB_barra10", "MI_industry", "MI4_industry_four", "MIB_industry_barra10", "MB4_barra10_four"]
r2_rows, fret_rows, attr_rows = [], [], []
for t in sig:
    y = R.loc[t]
    w = np.sqrt(mv_s.loc[t])
    X4 = pd.DataFrame({s: S[s].loc[t] for s in STYLES})
    XB = pd.DataFrame({k: B[k].loc[t] for k in BARRA})
    ind = ind_s.loc[t]
    ok = univ.loc[t] & y.notna() & w.notna() & X4.notna().all(axis=1) & XB.notna().all(axis=1) & ind.notna()
    if ok.sum() < 300:
        continue
    yv, wv = y[ok].values.astype(float), w[ok].values.astype(float)
    x4, xb = X4[ok].values.astype(float), XB[ok].values.astype(float)
    one = np.ones((ok.sum(), 1))
    D = pd.get_dummies(ind[ok].astype(int)).values.astype(float)
    row = {"date": t, "n": int(ok.sum())}
    designs = {"M2_size_bp": np.hstack([one, XB[ok][["size", "book_to_price"]].values.astype(float)]),
               "M4_four_style": np.hstack([one, x4]), "MB_barra10": np.hstack([one, xb]), "MI_industry": D,
               "MI4_industry_four": np.hstack([D, x4]), "MIB_industry_barra10": np.hstack([D, xb]),
               "MB4_barra10_four": np.hstack([one, xb, x4])}
    for k, X in designs.items():
        beta, r2 = wls_r2(yv, X, wv)
        row[k] = r2
        if k == "M4_four_style":
            fret_rows.append({"date": t, "market": beta[0], **{s: beta[i + 1] for i, s in enumerate(STYLES)}})
    r2_rows.append(row)
    X4u = X4[univ.loc[t]].dropna(how="all")
    all4 = (X4u.fillna(-9) < RESID_THRESHOLD).all(axis=1)
    mvt = mv_s.loc[t].reindex(X4u.index)
    top = X4u.idxmax(axis=1).where(~all4, "residual")
    attr_rows.append({"date": t, "resid_mv_share": float(mvt[all4].sum() / mvt.sum()), "resid_count_share": float(all4.mean()),
                      **{f"mv_share_{s}": float(mvt[top == s].sum() / mvt.sum()) for s in STYLES}})
r2_df = pd.DataFrame(r2_rows).set_index("date")
fret = pd.DataFrame(fret_rows).set_index("date")
attr = pd.DataFrame(attr_rows).set_index("date")
r2_df.to_csv(OUT / "xs_r2_monthly.csv", encoding="utf-8")
fret.to_csv(OUT / "style_factor_returns_monthly.csv", encoding="utf-8")
attr.to_csv(OUT / "residual_attribution_monthly.csv", encoding="utf-8")

# ════════════════════════ 4. 风格指数 (纸面) ════════════════════════
print("[4] 风格指数 ...", flush=True)


def build_index(s: str, pct: float = TOP_PCT, weight: str = "sqrt_mv") -> pd.Series:
    """日频净值: 每期按入选权重买入并持有 (权重随价格漂移), 次月首日收盘换仓。"""
    seg = []
    for t, e, x in zip(sig, entry, exit_):
        sc = S[s].loc[t].dropna()
        n = max(int(len(sc) * pct), 20)
        pick = sc.nlargest(n).index
        m = mv_s.loc[t, pick]
        w0 = {"sqrt_mv": np.sqrt(m), "equal": pd.Series(1.0, index=pick), "mv": m}[weight]
        w0 = (w0 / w0.sum()).values
        blk = px.loc[e:x, pick]
        val = (blk.values / blk.values[0]) @ w0
        seg.append(pd.Series(val[1:] / val[:-1] - 1, index=blk.index[1:]))
    return pd.concat(seg)


idx_ret = pd.DataFrame({s: build_index(s) for s in STYLES})
bench_ret = idx_px[BENCH].pct_change().reindex(idx_ret.index)
excess_d = idx_ret.sub(bench_ret, axis=0)
nav = (1 + idx_ret).cumprod()
nav["bench"] = (1 + bench_ret).cumprod()
nav.to_csv(OUT / "style_index_nav_daily.csv", encoding="utf-8")


def to_period(r: pd.DataFrame | pd.Series, freq: str):
    return (1 + r).groupby(pd.Grouper(freq=freq)).prod().sub(1)


idx_m, bench_m = to_period(idx_ret, "ME"), to_period(bench_ret, "ME")
ex_m = idx_m.sub(bench_m, axis=0)
ex_m.to_csv(OUT / "style_index_excess_monthly.csv", encoding="utf-8")
idx_w, bench_w = to_period(idx_ret, "W-FRI"), to_period(bench_ret, "W-FRI")
ex_w = idx_w.sub(bench_w, axis=0)


def perf(r: pd.Series) -> dict:
    n = (1 + r).cumprod()
    yrs = len(r) / 244
    return {"ann_ret": round(float(n.iloc[-1] ** (1 / yrs) - 1) * 100, 2), "ann_vol": round(float(r.std() * np.sqrt(244)) * 100, 2),
            "max_dd": round(float((n / n.cummax() - 1).min()) * 100, 2)}


index_perf = {s: {**perf(idx_ret[s]), "ann_excess": round(float(ex_m[s].mean() * 12) * 100, 2),
                  "excess_t": round(float(ex_m[s].mean() / ex_m[s].std() * np.sqrt(len(ex_m))), 2)} for s in STYLES}
index_perf["bench"] = perf(bench_ret)

# 对照: 选股比例 / 加权
variants = {}
for pct in (0.05, 0.10, 0.20):
    for wt in ("sqrt_mv", "equal", "mv"):
        if pct == TOP_PCT and wt == "sqrt_mv":
            vr = idx_ret
        else:
            vr = pd.DataFrame({s: build_index(s, pct, wt) for s in STYLES})
        vm = to_period(vr, "ME").sub(bench_m, axis=0)
        variants[f"top{int(pct * 100)}|{wt}"] = {
            "ann_excess": {s: round(float(vm[s].mean() * 12) * 100, 2) for s in STYLES},
            "corr_with_base": {s: round(float(vm[s].corr(ex_m[s])), 3) for s in STYLES},
            "max_abs_pair_corr": round(float(vm.corr().where(~np.eye(4, dtype=bool)).abs().max().max()), 3)}

# ════════════════════════ 5. 时序解释力 ════════════════════════
print("[5] 时序解释力 ...", flush=True)


def ts_r2(target_ex: pd.Series, X: pd.DataFrame) -> dict:
    d = pd.concat([target_ex.rename("y"), X], axis=1).dropna()
    if len(d) < 60:
        return {"n": len(d), "r2": np.nan}
    Xm = np.hstack([np.ones((len(d), 1)), d[X.columns].values])
    beta, *_ = np.linalg.lstsq(Xm, d["y"].values, rcond=None)
    res = d["y"].values - Xm @ beta
    return {"n": len(d), "r2": float(1 - res.var() / d["y"].var()), **{f"b_{c}": float(b) for c, b in zip(X.columns, beta[1:])}}


BROAD = {"000300.XSHG": "沪深300", "000905.XSHG": "中证500", "000852.XSHG": "中证1000", "932000.INDX": "中证2000", "399006.XSHE": "创业板指",
         "000016.XSHG": "上证50", "000688.XSHG": "科创50"}
sw_codes = sorted({int(c) for c in pd.unique(sw.values.ravel()) if not np.isnan(c)})
SW = {f"{c}.INDX": str(c) for c in sw_codes if f"{c}.INDX" in idx_px.columns}
idx_w_all = idx_px.reindex(idx_ret.index).groupby(pd.Grouper(freq="W-FRI")).last().dropna(how="all").pct_change()
bench_w2 = idx_w_all[BENCH]
ts_rows = []
for grp, mp in (("broad", BROAD), ("sw1", SW)):
    for code, nm in mp.items():
        if code not in idx_w_all.columns:
            continue
        tgt = idx_w_all[code] - bench_w2
        ts_rows.append({"group": grp, "code": code, "name": nm, **ts_r2(tgt, ex_w)})
ts_df = pd.DataFrame(ts_rows)
ts_df.to_csv(OUT / "ts_r2_weekly.csv", index=False, encoding="utf-8")

# ════════════════════════ 6. 残差稳定 / 区分度 / 行业归属 ════════════════════════
resid = 1 - r2_df["M4_four_style"]
roll = resid.rolling(36).mean().dropna()
tt = np.arange(len(roll))
slope = np.polyfit(tt, roll.values, 1)[0]
resid_stats = {"mean_1_minus_r2": round(float(resid.mean()), 4), "rolling36_cv": round(float(roll.std() / roll.mean()), 4),
               "rolling36_min": round(float(roll.min()), 4), "rolling36_max": round(float(roll.max()), 4),
               "rolling36_slope_per_year": round(float(slope * 12), 5),
               "r2_four_rolling36_min_max": [round(float(1 - roll.max()), 4), round(float(1 - roll.min()), 4)],
               "attribution_resid_mv_share_mean": round(float(attr["resid_mv_share"].mean()), 3),
               "attribution_resid_mv_share_min_max": [round(float(attr["resid_mv_share"].min()), 3), round(float(attr["resid_mv_share"].max()), 3)],
               "attribution_resid_mv_share_cv": round(float(attr["resid_mv_share"].std() / attr["resid_mv_share"].mean()), 3),
               "style_mv_share_mean": {s: round(float(attr[f"mv_share_{s}"].mean()), 3) for s in STYLES}}
pair_corr = ex_m.corr().round(3)
score_corr = pd.DataFrame({a: {b: float(np.nanmean([S[a].loc[t].corr(S[b].loc[t]) for t in sig[::6]])) for b in STYLES} for a in STYLES}).round(3)

ind_score = []
for t in sig[::3]:
    g = pd.DataFrame({s: S[s].loc[t] for s in STYLES}).assign(ind=ind_s.loc[t]).dropna(subset=["ind"])
    ind_score.append(g.groupby("ind").mean())
ind_mean = pd.concat(ind_score).groupby(level=0).mean().round(3)
ind_mean.index = ind_mean.index.astype(int)
ind_mean.to_csv(OUT / "industry_style_scores.csv", encoding="utf-8")
PRIOR_IND = {801780: ("银行", "lvd"), 801120: ("食品饮料", "valq"), 801110: ("家用电器", "valq"),
             801080: ("电子", "growth"), 801730: ("电力设备", "growth"), 801750: ("计算机", "growth")}
ind_check = {nm: {"expected": STYLE_CN[exp], "top_style": STYLE_CN[ind_mean.loc[c].idxmax()], "hit": bool(ind_mean.loc[c].idxmax() == exp),
                  "scores": ind_mean.loc[c].to_dict()} for c, (nm, exp) in PRIOR_IND.items() if c in ind_mean.index}

# ════════════════════════ 7. 敏锐性: 先验阶段表 ════════════════════════
stage_rows, hits, total = [], 0, 0
for i, a, b, win, lose in STAGES:
    seg = idx_ret.loc[a:b]
    if len(seg) < 5:
        continue
    bcum = float((1 + bench_ret.loc[a:b]).prod() - 1)
    exs = {s: float((1 + seg[s]).prod() - 1) - bcum for s in STYLES}
    rank = pd.Series(exs).rank(ascending=False).astype(int).to_dict()
    row = {"stage": i, "start": a, "end": b, "bench_ret": round(bcum * 100, 1), **{f"ex_{s}": round(v * 100, 1) for s, v in exs.items()}}
    checks = []
    for s in win:
        ok = exs[s] > 0
        checks.append(f"{STYLE_CN[s]}占优:{'✓' if ok else '✗'}(名次{rank[s]})"); hits += ok; total += 1
    for s in lose:
        ok = exs[s] < 0
        checks.append(f"{STYLE_CN[s]}落后:{'✓' if ok else '✗'}(名次{rank[s]})"); hits += ok; total += 1
    row["checks"] = " ".join(checks)
    stage_rows.append(row)
stage_df = pd.DataFrame(stage_rows)
stage_df.to_csv(OUT / "stage_table.csv", index=False, encoding="utf-8")

# ════════════════════════ 8. 锚点: 与现成指数的超额相关 ════════════════════════
ANCH = {"lvd": {"H30269.XSHG": "中证红利低波", "000922.XSHG": "中证红利", "399986.XSHE": "中证银行"},
        "micro": {"932000.INDX": "中证2000", "000852.XSHG": "中证1000"},
        "valq": {"000932.XSHG": "中证消费", "399997.XSHE": "中证白酒", "000919.XSHG": "300价值"},
        "growth": {"399006.XSHE": "创业板指", "399370.XSHE": "国证成长", "000918.XSHG": "300成长"}}
idx_m_all = idx_px.reindex(idx_ret.index).groupby(pd.Grouper(freq="ME")).last().pct_change()
anchors = {STYLE_CN[s]: {nm: round(float((idx_m_all[c] - idx_m_all[BENCH]).corr(ex_m[s])), 3) for c, nm in mp.items() if c in idx_m_all.columns}
           for s, mp in ANCH.items()}

# ════════════════════════ 9. H4 估值扩张 → 未来扩表 ════════════════════════
print("[9] H4 ...", flush=True)
ta_fy = A.get_matrix("ricequant_cn_eq_stock_fin_bs_all_total_assets")
if ta_fy.index.nlevels > 1:
    ta_fy = ta_fy.droplevel([n for n in ta_fy.index.names if n != "biz_date"])
ta_fy = ta_fy.sort_index().reindex(columns=cols)
ta_fy = ta_fy[ta_fy.index.month == 12]
ta_fy.index = ta_fy.index.year
h4_rows = []
for Y in range(2011, 2025):
    cand = month_last[(month_last.index.get_level_values(0) == Y) & (month_last.index.get_level_values(1) == 4)]
    if cand.empty or (Y - 1) not in ta_fy.index or Y not in ta_fy.index:
        continue
    t = pd.Timestamp(cand.values[0])
    t0 = days[days <= t - pd.DateOffset(years=1)][-1]
    pb_now, pb_prev = pb.reindex([t]).iloc[0], pb.reindex(pb.index.union([t0])).ffill().loc[t0]
    dpb = np.log(pb_now.where(pb_now > 0) / pb_prev.where(pb_prev > 0))
    g_prev = ta_fy.loc[Y - 1] / ta_fy.loc[Y - 2] - 1 if (Y - 2) in ta_fy.index else pd.Series(np.nan, index=cols)
    for h in (0, 1):     # h=0: 信号当年 (FY Y, 与估值窗口有 4 个月重叠); h=1: 次年 (FY Y+1, 完全在信号之后)
        if (Y + h) not in ta_fy.index or (Y + h - 1) not in ta_fy.index:
            continue
        yv = np.log(ta_fy.loc[Y + h] / ta_fy.loc[Y + h - 1])
        d = pd.DataFrame({"y": yv, "dpb": dpb, "roe": roe.loc[t], "size": B["size"].loc[t], "g_prev": g_prev,
                          "ind": ind_s.loc[t]}).replace([np.inf, -np.inf], np.nan).dropna()
        if len(d) < 500:
            continue
        for c in ("y", "dpb", "roe", "g_prev"):
            d[c] = d[c].clip(d[c].quantile(0.01), d[c].quantile(0.99))
        for c in ("dpb", "roe", "size", "g_prev"):
            d[c] = (d[c] - d[c].mean()) / d[c].std()
        Dm = pd.get_dummies(d["ind"].astype(int)).values.astype(float)
        for tag, xc in (("base", ["dpb", "roe", "size"]), ("with_lagged_growth", ["dpb", "roe", "size", "g_prev"])):
            X = np.hstack([Dm, d[xc].values])
            beta, *_ = np.linalg.lstsq(X, d["y"].values, rcond=None)
            h4_rows.append({"year": Y, "horizon": h, "model": tag, "n": len(d), "coef_dpb": float(beta[Dm.shape[1]]),
                            "coef_roe": float(beta[Dm.shape[1] + 1])})
h4 = pd.DataFrame(h4_rows)
h4.to_csv(OUT / "h4_yearly_coefs.csv", index=False, encoding="utf-8")
h4_sum = {}
for (h, tag), g in h4.groupby(["horizon", "model"]):
    c = g["coef_dpb"]
    h4_sum[f"h{h}|{tag}"] = {"years": int(len(c)), "mean_coef_对数资产增速每1σ估值变化": round(float(c.mean()), 4),
                             "t": round(float(c.mean() / c.std() * np.sqrt(len(c))), 2), "positive_years": int((c > 0).sum()),
                             "mean_coef_roe": round(float(g["coef_roe"].mean()), 4)}

# ════════════════════════ 10. 汇总 ════════════════════════
mean_r2 = r2_df[models].mean().round(4).to_dict()
ft = {s: {"ann_ret_pct": round(float(fret[s].mean() * 12 * 100), 2), "t": round(float(fret[s].mean() / fret[s].std() * np.sqrt(len(fret))), 2),
          "ann_vol_pct": round(float(fret[s].std() * np.sqrt(12) * 100), 2)} for s in STYLES}
broad_r2 = ts_df[ts_df.group == "broad"].set_index("name")["r2"].round(3).to_dict()
sw_r2 = ts_df[ts_df.group == "sw1"]["r2"]
summary = {
    "sample": {"signal_months": len(sig), "first_signal": str(sig[0].date()), "last_signal": str(sig[-1].date()),
               "universe_n_first_mid_last": [int(univ.iloc[0].sum()), int(univ.iloc[len(sig) // 2].sum()), int(univ.iloc[-1].sum())]},
    "descriptor_coverage": desc_cov, "score_coverage": score_cov,
    "xs_r2_mean": mean_r2,
    "xs_r2_ratio_four_vs_barra10": round(mean_r2["M4_four_style"] / mean_r2["MB_barra10"], 3),
    "xs_r2_incremental": {"barra10_plus_four_minus_barra10": round(mean_r2["MB4_barra10_four"] - mean_r2["MB_barra10"], 4),
                          "industry_plus_four_minus_industry": round(mean_r2["MI4_industry_four"] - mean_r2["MI_industry"], 4),
                          "industry_plus_barra10_minus_industry": round(mean_r2["MIB_industry_barra10"] - mean_r2["MI_industry"], 4)},
    "xs_r2_by_period": {p: r2_df.loc[a:b, ["M4_four_style", "MB_barra10"]].mean().round(4).to_dict()
                        for p, (a, b) in {"2010-2014": ("2010", "2014"), "2015-2019": ("2015", "2019"), "2020-2026": ("2020", "2026")}.items()},
    "style_factor_returns": ft,
    "style_factor_return_corr": fret[STYLES].corr().round(3).to_dict(),
    "style_index_perf": index_perf, "index_variants": variants,
    "ts_r2_broad": broad_r2, "ts_r2_broad_median": round(float(np.nanmedian(list(broad_r2.values()))), 3),
    "ts_r2_sw1": {"n": int(sw_r2.notna().sum()), "median": round(float(sw_r2.median()), 3), "p25": round(float(sw_r2.quantile(.25)), 3),
                  "p75": round(float(sw_r2.quantile(.75)), 3), "min": round(float(sw_r2.min()), 3), "max": round(float(sw_r2.max()), 3)},
    "residual": resid_stats,
    "index_excess_pair_corr": pair_corr.to_dict(), "score_pair_corr": score_corr.to_dict(),
    "max_abs_pair_corr": round(float(pair_corr.where(~np.eye(4, dtype=bool)).abs().max().max()), 3),
    "industry_prior_check": ind_check,
    "stage_hit": {"hits": int(hits), "total": int(total), "rate": round(hits / total, 3)},
    "anchors_excess_corr": anchors,
    "H4": h4_sum,
}
(OUT / "r2_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
pd.concat({s: S[s] for s in STYLES}).to_parquet(OUT / "style_scores_monthly.parquet")
idx_ret.assign(bench=bench_ret).to_csv(OUT / "style_index_ret_daily.csv", encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=1))
print(stage_df.to_string(index=False))
