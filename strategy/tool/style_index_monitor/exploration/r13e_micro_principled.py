"""r13 之五 (SPEC.4.38): 高波低流的非线性 —— 不靠人为切点的表达。
候选: 冲击系数类连续量 (A1–A4, 由平方根冲击定律 / 规模放大命题推出) 与天然二值 (B1–B4); 对照: 现行、得分 + 最高三成、加 Barra 非线性规模。
口径同 r13d (纯因子收益: 逐周截面回归, 暴露取该周开始前最近月末)。高波低流的定义不动, 只在得分之外加一项。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402
import nation_lib as N  # noqa: E402
from quant_core.matrix import MatrixAdapter  # noqa: E402

OUT, K0 = N.R13, 36
P = L.build_cache()
S5, _ = N.five_style(P)
FIVE = list(L.STYLES)
sig, cols, days, T = P["sig"], P["cols"], P["days"], len(P["sig"])
U, MV, RET = P["univ"].values, P["mv"].values.astype(float), P["ret"].values.astype(float)
S = {s: S5[s].values.astype(float) for s in FIVE}
B = {k: P["B"][k].values.astype(float) for k in L.BARRA}
OK = U & ~np.isnan(MV) & np.all([~np.isnan(v) for v in B.values()], axis=0) & np.all([~np.isnan(v) for v in S.values()], axis=0)
zm = S["micro"]
others = [S[s] for s in FIVE if s != "micro"]
rk = np.array([pd.Series(np.where(U[t], zm[t], np.nan)).rank(pct=True, ascending=False).values for t in range(T)])

# ── 候选量 ──
a = MatrixAdapter()
amt = L._mat(a, "ricequant_cn_eq_stock_quote_1d_total_turnover").reindex(index=days, columns=cols)
amt = amt.where(amt > 0)
dret = P["px"].pct_change().where(amt.notna())


def impact(win):
    mp = win // 2
    sd, am = dret.rolling(win, min_periods=mp).std(), amt.rolling(win, min_periods=mp).mean()
    return L._at(sd / np.sqrt(am), sig, cols).values.astype(float), L._at((dret.abs() / amt).rolling(win, min_periods=mp).mean(), sig, cols).values.astype(float)


def zcap(x, q=0.99):
    """全市场内标准化; 只对最高 q 分位以上截尾 (q=None 不截)。缺失记为截面均值, 保证各候选的样本相同。"""
    x = np.where(U, x, np.nan).astype(float)
    if q is not None:
        x = np.minimum(x, np.nanquantile(x, q, axis=1, keepdims=True))
    z = (x - np.nanmean(x, axis=1, keepdims=True)) / np.nanstd(x, axis=1, keepdims=True)
    return np.nan_to_num(z)


def member(name):
    m = a.get_matrix(f"gild_cn_eq_stock_universe_1d_{name}_member")
    if m.index.nlevels > 1:
        m = m.droplevel([n for n in m.index.names if n != m.index.names[-1]])
    return L._at(m.reindex(columns=cols), sig, cols, 5).fillna(0).values > 0


IMP = {w: impact(w) for w in (20, 60, 120)}
RAW = {"A1": IMP[20][0], "A2": IMP[20][1], "A3": 1 / MV, "A4": 1 / np.sqrt(MV)}
in300, in500, in1000, in2000 = member("hs300"), member("csi500"), member("csi1000"), member("csi2000")
has1000, has2000 = in1000.sum(axis=1, keepdims=True) > 0, in2000.sum(axis=1, keepdims=True) > 0
out800 = ~(in300 | in500)
out1800 = np.where(has1000, ~(in300 | in500 | in1000), out800)
out_all = np.where(has2000, ~(in300 | in500 | in1000 | in2000), out1800)        # SPEC.4.39 补登记: 不在任何已发布的中证规模指数内
BIN = {"B1": out800, "B2": out1800, "B3": P["D"]["M4"].values > 0.5, "B4": np.nan_to_num(P["D"]["M9"].values.astype(float)) <= 0, "B5": out_all}
CN = {"A1": "平方根冲击系数", "A2": "线性冲击系数", "A3": "1 ÷ 流通市值", "A4": "1 ÷ √流通市值",
      "B1": "不在中证800内", "B2": "不在沪深300/中证500/中证1000内", "B3": "无分析师覆盖", "B4": "机构持股为零", "B5": "不在任何规模指数内 [补登记]"}
X1 = {k: zcap(v) for k, v in RAW.items()} | {k: v.astype(float) for k, v in BIN.items()}
SETS = {"现行 (只有得分)": others + [zm]}
SETS |= {f"得分 + {CN[k]}": others + [zm, X1[k]] for k in CN}
SETS |= {f"得分 + 是否在最高 {int(q * 100)}% [排序切点]": others + [zm, (rk <= q).astype(float)] for q in (0.2, 0.4, 0.5)}
SETS |= {"替换: 只用平方根冲击系数": others + [X1["A1"]], "得分 + 是否在最高三成 [排序切点]": others + [zm, (rk <= 0.30).astype(float)],
         "对照: 五风格 + Barra 非线性规模": others + [zm, B["non_linear_size"]], "Barra 全部十个": [B[k] for k in L.BARRA]}
# SPEC.4.40 第三步: 两头分开 (折点 = 截面平均) 及两个弯曲对照
SETS |= {"两头分开: 高波低流一头 + 反面一头 [形状]": others + [np.minimum(zm, 0), np.maximum(zm, 0)], "得分 + 得分的平方 [形状]": others + [zm, zm ** 2], "得分 + 得分的立方 [形状]": others + [zm, zm ** 3]}
KEY = {f"得分 + {CN[k]}": k for k in CN}

ser = pd.Series(days, index=days)
wk = pd.DatetimeIndex(ser.groupby(pd.Grouper(freq="W-FRI")).last().dropna().values)
PX = P["px"].reindex(wk).values.astype(float)
sig_pos = np.searchsorted(sig.values, wk.values, side="right") - 1
WEEKS = [(i, sig_pos[i - 1]) for i in range(1, len(wk)) if sig_pos[i - 1] >= K0 and wk[i] <= P["exit"][-1]]
wk_idx = pd.DatetimeIndex([wk[i] for i, _ in WEEKS])


def factor_returns(expos):
    out = []
    for i, k in WEEKS:
        y = PX[i] / PX[i - 1] - 1; ok = OK[k] & ~np.isnan(y)
        w = np.sqrt(np.sqrt(MV[k][ok])); X = np.hstack([np.ones((int(ok.sum()), 1)), np.column_stack([e[k][ok] for e in expos])])
        b, *_ = np.linalg.lstsq(X * w[:, None], y[ok] * w, rcond=None)
        out.append(b[1:])
    return np.array(out)


idx_w = P["idx_px"].reindex(wk).pct_change().reindex(wk_idx)
ref = idx_w["000985.XSHG"]
BROAD = [c for c in L.BROAD if c in idx_w.columns]
SWI = [f"{c}.INDX" for c in P["sw_codes"] if f"{c}.INDX" in idx_w.columns]
Y = {c: (idx_w[c] - ref).values for c in BROAD + SWI}
pre, post = np.asarray(wk_idx < "2024-01-01"), np.asarray(wk_idx >= "2024-01-01")
ev = np.asarray((wk_idx >= "2024-01-22") & (wk_idx <= "2024-02-29"))
allm = np.ones(len(wk_idx), dtype=bool)


def r2(y, X, m):
    mm = m & ~np.isnan(y)
    if mm.sum() < 60:
        return np.nan
    Xm = np.hstack([np.ones((int(mm.sum()), 1)), X[mm]]); b, *_ = np.linalg.lstsq(Xm, y[mm], rcond=None)
    return 1 - (y[mm] - Xm @ b).var() / y[mm].var()


def ev_resid(X):
    out = []
    for c in ("000852.XSHG", "000905.XSHG", "000300.XSHG", "932000.INDX"):
        m = ~np.isnan(Y[c]) & ~ev
        Xm = np.hstack([np.ones((int(m.sum()), 1)), X[m]]); b, *_ = np.linalg.lstsq(Xm, Y[c][m], rcond=None)
        out.append(np.abs(Y[c][ev] - np.hstack([np.ones((int(ev.sum()), 1)), X[ev]]) @ b).mean() * 100)
    return float(np.mean(out))


WIN, STEP = 156, 4
ends = list(range(WIN, len(wk_idx) + 1, STEP))


def rolling(X):
    out = []
    for e in ends:
        m = np.zeros(len(wk_idx), dtype=bool); m[e - WIN:e] = True
        out.append(np.nanmedian([r2(Y[c], X, m) for c in BROAD]))
    return pd.Series(out, index=wk_idx[[e - 1 for e in ends]])


def broad(X, m):
    return float(np.median([r2(Y[c], X, m) for c in BROAD]))


FR = {nm: factor_returns(e) for nm, e in SETS.items()}
nls_ret = FR["Barra 全部十个"][:, L.BARRA.index("non_linear_size")]
rows, ROLL = [], {}
for nm, X in FR.items():
    extra = X[:, -1] if nm in KEY or "排序切点" in nm or "形状" in nm else None
    rows.append({"做法": nm, "宽基: 2013–2023": broad(X, pre), "宽基: 2024 之后": broad(X, post), "宽基: 全期": broad(X, allm), "行业: 全期": float(np.nanmedian([r2(Y[c], X, allm) for c in SWI])),
                 "滚动三年最新": np.nan, "滚动三年最低": np.nan, "事件周没解释掉的幅度(百分点)": ev_resid(X),
                 "该项周收益 对 Barra 非线性规模": float(np.corrcoef(extra, nls_ret)[0, 1]) if extra is not None else np.nan,
                 "该项周收益 对 高波低流得分项": float(np.corrcoef(extra, X[:, -2])[0, 1]) if extra is not None else np.nan})
    ROLL[nm] = rolling(X); rows[-1]["滚动三年最新"], rows[-1]["滚动三年最低"] = float(ROLL[nm].iloc[-1]), float(ROLL[nm].min())
    print(nm, {k: round(v, 3) for k, v in rows[-1].items() if isinstance(v, float)}, flush=True)
TAB = pd.DataFrame(rows).set_index("做法")
two = FR["两头分开: 高波低流一头 + 反面一头 [形状]"]; neg_ret, pos_ret = two[:, -2], two[:, -1]
ends_corr = {"两头周收益相关: 2013–2023": float(np.corrcoef(pos_ret[pre], neg_ret[pre])[0, 1]), "两头周收益相关: 2024 之后": float(np.corrcoef(pos_ret[post], neg_ret[post])[0, 1]),
             "两头周收益相关: 2024 之后剔除事件周": float(np.corrcoef(pos_ret[post & ~ev], neg_ret[post & ~ev])[0, 1]),
             "高波低流一头: 周波动% 2013–2023 / 2024 之后": [float(pos_ret[pre].std() * 100), float(pos_ret[post].std() * 100)], "反面一头: 周波动% 2013–2023 / 2024 之后": [float(neg_ret[pre].std() * 100), float(neg_ret[post].std() * 100)],
             "事件周 (2024-01-22 至 02-29) 两头逐周收益%": [[str(d.date()), round(float(p_ * 100), 2), round(float(n_ * 100), 2)] for d, p_, n_ in zip(wk_idx[ev], pos_ret[ev], neg_ret[ev])]}
ROLLC = pd.Series(pos_ret, index=wk_idx).rolling(52).corr(pd.Series(neg_ret, index=wk_idx))
ends_by_year = pd.DataFrame({"高波低流一头": pos_ret, "反面一头": neg_ret}, index=wk_idx).groupby(wk_idx.year).apply(lambda d: pd.Series({"相关": d.corr().iloc[0, 1], "高波低流一头年收益%": d["高波低流一头"].sum() * 100, "反面一头年收益%": d["反面一头"].sum() * 100}))

# ── 个股截面 (月度) ──
xs = {nm: [] for nm in SETS}
for t in range(K0, T):
    ok = OK[t] & ~np.isnan(RET[t]); y, w = RET[t][ok], np.sqrt(np.sqrt(MV[t][ok]))
    for nm, e in SETS.items():
        X = np.hstack([np.ones((int(ok.sum()), 1)), np.column_stack([v[t][ok] for v in e])]); b, *_ = np.linalg.lstsq(X * w[:, None], y * w, rcond=None)
        res = y - X @ b; xs[nm].append(1 - np.sum(w ** 2 * res ** 2) / np.sum(w ** 2 * (y - np.average(y, weights=w ** 2)) ** 2))
TAB["个股截面解释比例%"] = pd.DataFrame(xs).mean() * 100

# ── 截面占比与同高波低流得分的关系 (该量在全市场的分布) ──
shape = {}
for k in CN:
    v = X1[k]
    cs = [np.corrcoef(v[t][OK[t]], zm[t][OK[t]])[0, 1] for t in range(K0, T)]
    shape[CN[k]] = {"与高波低流得分的截面相关": float(np.mean(cs)), "取 1 的占比%" if k in BIN else "偏度": float(np.mean([BIN[k][t][U[t]].mean() * 100 for t in range(K0, T)])) if k in BIN
                    else float(np.mean([pd.Series(v[t][U[t]]).skew() for t in range(K0, T)]))}

# ── 事件: 2024-01-26 收盘 至 02-07 收盘 的个股收益, 暴露取 2023-12 月末 ──
k_ev = int(np.searchsorted(sig.values, np.datetime64("2024-01-26"), side="right") - 1)
p0, p1 = P["px"].loc["2024-01-26"].values.astype(float), P["px"].loc["2024-02-07"].values.astype(float)
yev = p1 / p0 - 1; okv = OK[k_ev] & ~np.isnan(yev); wv = np.sqrt(np.sqrt(MV[k_ev][okv]))


def ev_xs(expos):
    X = np.hstack([np.ones((int(okv.sum()), 1)), np.column_stack([e[k_ev][okv] for e in expos])]); b, *_ = np.linalg.lstsq(X * wv[:, None], yev[okv] * wv, rcond=None)
    res = yev[okv] - X @ b
    return float(1 - np.sum(wv ** 2 * res ** 2) / np.sum(wv ** 2 * (yev[okv] - np.average(yev[okv], weights=wv ** 2)) ** 2))


TAB["事件期间个股跌幅被解释的比例%"] = pd.Series({nm: ev_xs(e) * 100 for nm, e in SETS.items()})


def profile(v, n=20):
    """按 v 分 n 组: 组内 v 的均值、事件收益均值 (等权)。"""
    d = pd.DataFrame({"v": v[k_ev][okv], "r": yev[okv]}); d["g"] = pd.qcut(d["v"].rank(method="first"), n, labels=False)
    return d.groupby("g").agg(v=("v", "mean"), r=("r", "mean"))


PROF = {"高波低流得分": profile(zm), **{CN[k]: profile(X1[k]) for k in ("A1", "A2", "A3", "A4")}}
prof_lin = {nm: float(np.corrcoef(d["v"], d["r"])[0, 1] ** 2) for nm, d in PROF.items()}
ev_bin = {CN[k]: {"取 1 的股票事件收益%": float(yev[okv][BIN[k][k_ev][okv]].mean() * 100), "取 0 的股票事件收益%": float(yev[okv][~BIN[k][k_ev][okv]].mean() * 100),
                  "取 1 的占比%": float(BIN[k][k_ev][okv].mean() * 100)} for k in BIN}

# ── 「得分最高三成」与「四个指数都不在」的重合 ──
top30 = rk <= 0.30
ov = pd.DataFrame({"指数外占全市场%": [out_all[t][U[t]].mean() * 100 for t in range(T)], "最高三成里在指数外的比例%": [out_all[t][U[t] & top30[t]].mean() * 100 for t in range(T)],
                   "指数外里在最高三成的比例%": [top30[t][U[t] & out_all[t]].mean() * 100 for t in range(T)],
                   "指数外占全市场流通市值%": [np.nansum(MV[t][U[t] & out_all[t]]) / np.nansum(MV[t][U[t]]) * 100 for t in range(T)]}, index=sig)
ov.round(2).to_csv(OUT / "micro_principled_overlap.csv", encoding="utf-8")
overlap = {"2013–2014-09 (只有中证800)": ov.loc["2013":"2014-09"].mean().round(1).to_dict(), "2014-10–2023-07 (至中证1000)": ov.loc["2014-10":"2023-07"].mean().round(1).to_dict(),
           "2023-08 之后 (至中证2000)": ov.loc["2023-08":].mean().round(1).to_dict()}

# ── 多头指数口径: 五条风格指数 + 「高波低流反面」指数 ──
def slice_panel(k0):
    Q = dict(P)
    for key in ("sig", "entry", "exit"):
        Q[key] = P[key][k0:]
    for key in ("univ", "mv", "ret", "dlnpb", "ind"):
        Q[key] = P[key].iloc[k0:]
    Q["B"] = {k: v.iloc[k0:] for k, v in P["B"].items()}
    return Q


Eo = L.Engine(slice_panel(K0))
IDX = pd.DataFrame({s: Eo.index(Eo.picks(S5[s].iloc[K0:])) for s in FIVE})
anti = Eo.index(Eo.picks(-S5["micro"].iloc[K0:]))
lrows, LROLL = [], {}
for nm, df in {"现行五条风格指数": IDX, "五条 + 高波低流反面指数": IDX.assign(anti=anti)}.items():
    ex = Eo._period(df, "W-FRI").sub(Eo.ref_w, axis=0).dropna(); Xl, di = ex.values, ex.index
    Yd = {c_: (Eo.idx_w[c_] - Eo.ref_w).reindex(di).values for c_ in BROAD + SWI if c_ in Eo.idx_w.columns}
    lpre, lpost = np.asarray(di < "2024-01-01"), np.asarray(di >= "2024-01-01")

    def rr(c_, m, Xl=Xl, Yd=Yd):
        y = Yd[c_]; mm = m & ~np.isnan(y)
        if mm.sum() < 60:
            return np.nan
        Xm = np.hstack([np.ones((int(mm.sum()), 1)), Xl[mm]]); b, *_ = np.linalg.lstsq(Xm, y[mm], rcond=None)
        return 1 - (y[mm] - Xm @ b).var() / y[mm].var()
    e_ = list(range(WIN, len(di) + 1, STEP))
    LROLL[nm] = pd.Series([np.nanmedian([rr(c_, np.isin(np.arange(len(di)), np.arange(e - WIN, e))) for c_ in BROAD]) for e in e_], index=di[[e - 1 for e in e_]])
    lrows.append({"做法": nm, "宽基: 2013–2023": float(np.median([rr(c_, lpre) for c_ in BROAD])), "宽基: 2024 之后": float(np.median([rr(c_, lpost) for c_ in BROAD])),
                  "宽基: 全期": float(np.median([rr(c_, np.ones(len(di), dtype=bool)) for c_ in BROAD])), "行业: 全期": float(np.nanmedian([rr(c_, np.ones(len(di), dtype=bool)) for c_ in SWI if c_ in Yd])),
                  "滚动三年最新": float(LROLL[nm].iloc[-1]), "滚动三年最低": float(LROLL[nm].min()), **{f"2024后·{L.BROAD[c_]}": rr(c_, lpost) for c_ in BROAD}})
LTAB = pd.DataFrame(lrows).set_index("做法")
exm = Eo._period(IDX.assign(anti=anti), "ME").sub(Eo.bench_m, axis=0).dropna()
anti_info = {"反面指数年化超额%": float((np.log1p(Eo._period(anti, "ME")) - np.log1p(Eo.bench_m)).dropna().mean() * 1200), "与高波低流指数月超额相关": float(exm["anti"].corr(exm["micro"])),
             "与其余四条指数月超额相关": {L.CN[s]: float(exm["anti"].corr(exm[s])) for s in FIVE if s != "micro"},
             "被五条风格指数月超额解释的比例": float(1 - np.linalg.lstsq(np.hstack([np.ones((len(exm), 1)), exm[FIVE].values]), exm["anti"].values, rcond=None)[1][0] / ((exm["anti"] - exm["anti"].mean()) ** 2).sum())}

# ── 稳健性 (只看结论是否依赖选择, 不用来挑参数) ──
rob = []
for w in (20, 60, 120):
    for j, code in enumerate(("A1", "A2")):
        X = factor_returns(others + [zm, zcap(IMP[w][j])]); rob.append({"项": CN[code], "窗口": w, "截尾": "1%", "宽基: 2013–2023": broad(X, pre), "宽基: 2024 之后": broad(X, post)})
for q, lab in ((None, "不截"), (0.995, "0.5%"), (0.975, "2.5%")):
    for code in ("A1", "A2", "A3", "A4"):
        X = factor_returns(others + [zm, zcap(RAW[code], q)]); rob.append({"项": CN[code], "窗口": 20 if code in ("A1", "A2") else "—", "截尾": lab, "宽基: 2013–2023": broad(X, pre), "宽基: 2024 之后": broad(X, post)})
for kp in (-0.5, 0.5):        # 两头分开: 折点不取截面平均而取 ±0.5 个标准差 (描述性, 看结论是否依赖折点)
    X = factor_returns(others + [np.minimum(zm - kp, 0), np.maximum(zm - kp, 0)]); rob.append({"项": "两头分开", "窗口": "—", "截尾": f"折点 {kp:+.1f}", "宽基: 2013–2023": broad(X, pre), "宽基: 2024 之后": broad(X, post)})
ROB = pd.DataFrame(rob)

base, refn = TAB.loc["现行 (只有得分)"], TAB.loc["对照: 五风格 + Barra 非线性规模"]
TAB["2024 之后与对照相差"] = refn["宽基: 2024 之后"] - TAB["宽基: 2024 之后"]
TAB["判据①: 相差 ≤ 0.05"] = TAB["2024 之后与对照相差"] <= 0.05
TAB["判据②: 2013–2023 不低于现行"] = TAB["宽基: 2013–2023"] >= base["宽基: 2013–2023"] - 1e-9
TAB["成立"] = TAB["判据①: 相差 ≤ 0.05"] & TAB["判据②: 2013–2023 不低于现行"]
passed = [nm for nm in list(KEY) + [n for n in TAB.index if "形状" in n] if TAB.loc[nm, "成立"]]
TAB.round(4).to_csv(OUT / "micro_principled.csv", encoding="utf-8")
ROB.round(4).to_csv(OUT / "micro_principled_robust.csv", index=False, encoding="utf-8")
pd.concat({k: v for k, v in PROF.items()}).round(5).to_csv(OUT / "micro_principled_event_profile.csv", encoding="utf-8")
pd.DataFrame(ROLL).round(4).to_csv(OUT / "micro_principled_rolling.csv", encoding="utf-8")
(OUT / "micro_principled_summary.json").write_text(json.dumps({"table": TAB.reset_index().to_dict("records"), "passed_in_priority_order": passed, "shape": shape, "event_profile_linearity_r2": prof_lin,
                                                               "event_binary": ev_bin, "overlap": overlap, "two_ends": ends_corr, "two_ends_by_year": ends_by_year.round(3).reset_index().to_dict("records"),
                                                               "long_only": LTAB.reset_index().to_dict("records"), "anti_index": anti_info, "robust": ROB.to_dict("records")}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
TWO = "两头分开: 高波低流一头 + 反面一头 [形状]"
fig, axes = plt.subplots(2, 2, figsize=(16, 11), gridspec_kw={"width_ratios": [1, 1.05]})
ST = {"现行 (只有得分)": ("#14181d", 2.0, "-", "现行: 一根直线"), TWO: ("#eb6834", 2.6, "-", "两头分开"), "得分 + 是否在最高三成 [排序切点]": ("#eda100", 1.4, "-", "得分 + 是否在最高三成 (上一轮)"),
      "对照: 五风格 + Barra 非线性规模": ("#2a78d6", 1.4, "-", "五风格 + Barra 非线性规模"), "Barra 全部十个": ("#9aa1a9", 1.4, "--", "Barra 十个")}
ax = axes[0, 0]
for nm, (col, lw_, ls, lb) in ST.items():
    ax.plot(ROLL[nm].index, ROLL[nm], color=col, lw=lw_, ls=ls, label=lb)
ax.set_ylim(0.5, 1.0); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="lower left"); ax.set_title("① 宽基指数周超额被解释的比例 (滚动三年; 纯因子收益口径)", fontsize=11, loc="left")
ax = axes[0, 1]
GR = [("现行", ["现行 (只有得分)"], "#14181d"), ("连续量", [f"得分 + {CN[k]}" for k in ("A1", "A2", "A3", "A4")], "#8a5cd6"), ("天然二值", [f"得分 + {CN[k]}" for k in ("B1", "B2", "B5", "B3", "B4")], "#1baf7a"),
      ("排序切点", [f"得分 + 是否在最高 20% [排序切点]", "得分 + 是否在最高三成 [排序切点]", "得分 + 是否在最高 40% [排序切点]", "得分 + 是否在最高 50% [排序切点]"], "#eda100"),
      ("形状", [TWO, "得分 + 得分的平方 [形状]", "得分 + 得分的立方 [形状]"], "#eb6834"), ("对照", ["对照: 五风格 + Barra 非线性规模"], "#2a78d6")]
SHORT = {"现行 (只有得分)": "现行: 只有得分", TWO: "两头分开 (折点 = 截面平均)", "得分 + 是否在最高三成 [排序切点]": "得分 + 是否在最高 30%", "对照: 五风格 + Barra 非线性规模": "加 Barra 非线性规模"}
names, vals, cs = [], [], []
for _, lst, col in GR:
    for n in lst:
        names.append(SHORT.get(n, n.replace(" [排序切点]", "").replace(" [形状]", "").replace(" [补登记]", "*"))); vals.append(TAB.loc[n, "宽基: 2024 之后"]); cs.append(col)
yy = np.arange(len(names))[::-1]
ax.barh(yy, vals, color=cs, edgecolor="white", height=0.72)
for y_, v in zip(yy, vals):
    ax.text(v + 0.008, y_, f"{v:.2f}", va="center", fontsize=8.5)
line = refn["宽基: 2024 之后"] - 0.05
ax.axvline(line, color="#2a78d6", lw=1, ls=":"); ax.text(line - 0.008, yy.max() + 0.75, f"判据线 {line:.3f}", fontsize=8.5, color="#2a78d6", ha="right", va="center")
ax.set_yticks(yy); ax.set_yticklabels(names, fontsize=8.8); ax.set_xlim(0.4, 1.0); ax.set_ylim(-0.7, yy.max() + 1.3); ax.grid(alpha=0.25, axis="x")
ax.set_title("② 2024 年之后的宽基解释比例: 各种表达 (紫 连续量 / 绿 天然二值 / 黄 排序切点 / 橙 形状)", fontsize=10.5, loc="left")
ax = axes[1, 0]
cum = pd.DataFrame({"高波低流一头 (得分为正的一半)": pos_ret, "反面一头 (得分为负的一半)": neg_ret}, index=wk_idx).cumsum() * 100
ax.plot(cum.index, cum.iloc[:, 0], color="#eb6834", lw=2.0, label=cum.columns[0]); ax.plot(cum.index, cum.iloc[:, 1], color="#2a78d6", lw=2.0, label=cum.columns[1])
ax.axvspan(pd.Timestamp("2024-01-22"), pd.Timestamp("2024-02-29"), color="#b9bec4", alpha=0.35, lw=0)
ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper left"); ax.set_ylabel("累计收益 (每一个标准差的得分, 百分点)", fontsize=9)
ax.set_title(f"③ 两头各自的收益 (同一根直线则两条线重合; 周收益相关 2013–2023 {ends_corr['两头周收益相关: 2013–2023']:+.2f}, 2024 年之后 {ends_corr['两头周收益相关: 2024 之后']:+.2f})", fontsize=10.5, loc="left")
ax = axes[1, 1]
for nm, col, lb in (("现行五条风格指数", "#14181d", "现行: 五条风格指数"), ("五条 + 高波低流反面指数", "#eb6834", "五条 + 高波低流反面指数 (得分最低 10%)")):
    ax.plot(LROLL[nm].index, LROLL[nm], color=col, lw=2.3, label=lb)
ax.set_ylim(0.5, 1.0); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="lower left"); ax.set_title("④ 同一件事在多头指数口径下 (滚动三年)", fontsize=11, loc="left")
fig.suptitle("高波低流的非线性: 不是尾部的切点, 而是两头各走各的", fontsize=13.5, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97))
fig.savefig(OUT / "micro_principled.png", dpi=125)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 30)
print(TAB.round(3).to_string())
print("成立 (按取舍顺序):", passed)
print("分布:", json.dumps(shape, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print("事件跌幅对该量的直线拟合优度:", {k: round(v, 3) for k, v in prof_lin.items()})
print("两头:", json.dumps(ends_corr, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print(ends_by_year.round(2).to_string())
print(LTAB.round(3).to_string())
print("反面指数:", json.dumps(anti_info, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print("重合:", json.dumps(overlap, ensure_ascii=False))
print("事件·二值:", json.dumps(ev_bin, ensure_ascii=False, default=lambda v: round(float(v), 2)))
print(ROB.round(3).to_string(index=False))
print("DONE")
