"""r13 之六 (SPEC.4.41): 「两头分开」作为五个风格的统一规则 —— 只改高波低流 (U1) / 逐个风格 (U1′) / 五个都分开 (U2) / 五个都只取风格一头 (U3)。
口径同 r13e (纯因子收益: 逐周截面回归, 暴露取该周开始前最近月末); 多头指数口径: 五条 + 反面指数。风格定义不动。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402
import nation_lib as N  # noqa: E402

OUT, K0 = N.R13, 36
P = L.build_cache()
S5, _ = N.five_style(P)
FIVE = list(L.STYLES)
sig, cols, days, T = P["sig"], P["cols"], P["days"], len(P["sig"])
U, MV, RET = P["univ"].values, P["mv"].values.astype(float), P["ret"].values.astype(float)
S = {s: S5[s].values.astype(float) for s in FIVE}
B = {k: P["B"][k].values.astype(float) for k in L.BARRA}
OK = U & ~np.isnan(MV) & np.all([~np.isnan(v) for v in B.values()], axis=0) & np.all([~np.isnan(v) for v in S.values()], axis=0)
POS, NEG = {s: np.maximum(S[s], 0) for s in FIVE}, {s: np.minimum(S[s], 0) for s in FIVE}
TOP = {s: (np.array([pd.Series(np.where(U[t], S[s][t], np.nan)).rank(pct=True, ascending=False).values for t in range(T)]) <= 0.30).astype(float) for s in FIVE}
lin = [S[s] for s in FIVE]


def split_only(which):
    return [e for s in FIVE for e in ((NEG[s], POS[s]) if s in which else (S[s],))]


SETS = {"U0 现行: 五个得分": lin, "U1 只有高波低流两头分开": split_only({"micro"})}
SETS |= {f"U1′ 只有{L.CN[s]}两头分开": split_only({s}) for s in FIVE if s != "micro"}
SETS |= {"U2 五个风格都两头分开": split_only(set(FIVE)), "U3 五个风格都只取风格一头": [POS[s] for s in FIVE],
         "U4 五个风格都: 得分 + 是否在最高三成": [e for s in FIVE for e in (S[s], TOP[s])],
         "对照: 五风格 + Barra 非线性规模": lin + [B["non_linear_size"]], "Barra 全部十个": [B[k] for k in L.BARRA]}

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
allm = np.ones(len(wk_idx), dtype=bool)


def r2(y, X, m, adj=False):
    mm = m & ~np.isnan(y)
    if mm.sum() < 60:
        return np.nan
    Xm = np.hstack([np.ones((int(mm.sum()), 1)), X[mm]]); b, *_ = np.linalg.lstsq(Xm, y[mm], rcond=None)
    v = 1 - (y[mm] - Xm @ b).var() / y[mm].var()
    return 1 - (1 - v) * (mm.sum() - 1) / (mm.sum() - X.shape[1] - 1) if adj else v


def broad(X, m, adj=False):
    return float(np.median([r2(Y[c], X, m, adj) for c in BROAD]))


WIN, STEP = 156, 4
ends = list(range(WIN, len(wk_idx) + 1, STEP))


def rolling(X, yd=None, codes=None, idx=None):
    out = []
    for e in ends:
        m = np.zeros(len(wk_idx), dtype=bool); m[e - WIN:e] = True
        out.append(np.nanmedian([r2(Y[c], X, m) for c in BROAD]))
    return pd.Series(out, index=wk_idx[[e - 1 for e in ends]])


FR = {nm: factor_returns(e) for nm, e in SETS.items()}
rows, ROLL = [], {}
for nm, X in FR.items():
    ROLL[nm] = rolling(X)
    rows.append({"做法": nm, "项数": X.shape[1], "宽基: 2013–2023": broad(X, pre), "宽基: 2024 之后": broad(X, post), "宽基: 全期": broad(X, allm),
                 "宽基: 2024 之后 (按项数调整)": broad(X, post, True), "宽基: 全期 (按项数调整)": broad(X, allm, True),
                 "行业: 全期": float(np.nanmedian([r2(Y[c], X, allm) for c in SWI])), "行业: 全期 (按项数调整)": float(np.nanmedian([r2(Y[c], X, allm, True) for c in SWI])),
                 "滚动三年最新": float(ROLL[nm].iloc[-1]), "滚动三年最低": float(ROLL[nm].min()), **{f"2024后·{L.BROAD[c]}": r2(Y[c], X, post) for c in BROAD}})
    print(nm, {k: round(v, 3) for k, v in rows[-1].items() if isinstance(v, float)}, flush=True)
TAB = pd.DataFrame(rows).set_index("做法")

# ── 个股截面 (月度) ──
xs = {nm: [] for nm in SETS}
for t in range(K0, T):
    ok = OK[t] & ~np.isnan(RET[t]); y, w = RET[t][ok], np.sqrt(np.sqrt(MV[t][ok]))
    for nm, e in SETS.items():
        X = np.hstack([np.ones((int(ok.sum()), 1)), np.column_stack([v[t][ok] for v in e])]); b, *_ = np.linalg.lstsq(X * w[:, None], y * w, rcond=None)
        res = y - X @ b; xs[nm].append(1 - np.sum(w ** 2 * res ** 2) / np.sum(w ** 2 * (y - np.average(y, weights=w ** 2)) ** 2))
TAB["个股截面解释比例%"] = pd.DataFrame(xs).mean() * 100

# ── 每个风格两头的收益 (取自 U2) ──
U2 = FR["U2 五个风格都两头分开"]
ends_tab = []
for j, s in enumerate(FIVE):
    n_, p_ = U2[:, 2 * j], U2[:, 2 * j + 1]
    ends_tab.append({"风格": L.CN[s], "两头周收益相关: 2013–2023": float(np.corrcoef(p_[pre], n_[pre])[0, 1]), "两头周收益相关: 2024 之后": float(np.corrcoef(p_[post], n_[post])[0, 1]),
                     "风格一头周波动%: 2013–2023": float(p_[pre].std() * 100), "风格一头周波动%: 2024 之后": float(p_[post].std() * 100),
                     "反面一头周波动%: 2013–2023": float(n_[pre].std() * 100), "反面一头周波动%: 2024 之后": float(n_[post].std() * 100),
                     "风格一头年化收益%": float(p_.mean() * 5200), "反面一头年化收益%": float(n_.mean() * 5200),
                     "只把它分开: 2024 之后宽基": float(TAB.loc[f"U1′ 只有{L.CN[s]}两头分开" if s != "micro" else "U1 只有高波低流两头分开", "宽基: 2024 之后"]),
                     "只把它分开: 2013–2023 宽基": float(TAB.loc[f"U1′ 只有{L.CN[s]}两头分开" if s != "micro" else "U1 只有高波低流两头分开", "宽基: 2013–2023"])})
ENDS = pd.DataFrame(ends_tab).set_index("风格")


def maxcorr(X):
    c = np.corrcoef(X.T); np.fill_diagonal(c, 0)
    i, j = np.unravel_index(np.abs(c).argmax(), c.shape)
    return float(c[i, j]), (int(i), int(j)), float(np.abs(c[np.triu_indices(len(c), 1)]).mean())


cn5 = [L.CN[s] for s in FIVE]
mc0, mc3, mc2p = maxcorr(FR["U0 现行: 五个得分"]), maxcorr(FR["U3 五个风格都只取风格一头"]), maxcorr(U2[:, 1::2])
pair = {"现行五个得分": {"最大": mc0[0], "是哪两个": [cn5[mc0[1][0]], cn5[mc0[1][1]]], "平均绝对值": mc0[2]},
        "五个风格一头 (U3)": {"最大": mc3[0], "是哪两个": [cn5[mc3[1][0]], cn5[mc3[1][1]]], "平均绝对值": mc3[2]},
        "五个风格一头 (U2 里的, 反面一头另算)": {"最大": mc2p[0], "是哪两个": [cn5[mc2p[1][0]], cn5[mc2p[1][1]]], "平均绝对值": mc2p[2]}}


# ── 多头指数口径 ──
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
ANTI = pd.DataFrame({f"anti_{s}": Eo.index(Eo.picks(-S5[s].iloc[K0:])) for s in FIVE})
lrows, LROLL = [], {}
for nm, df in {"五条风格指数": IDX, "五条 + 高波低流反面指数": IDX.join(ANTI[["anti_micro"]]), "五条 + 五条反面指数": IDX.join(ANTI)}.items():
    ex = Eo._period(df, "W-FRI").sub(Eo.ref_w, axis=0).dropna(); Xl, di = ex.values, ex.index
    Yd = {c_: (Eo.idx_w[c_] - Eo.ref_w).reindex(di).values for c_ in BROAD + SWI if c_ in Eo.idx_w.columns}
    lpre, lpost, lall = np.asarray(di < "2024-01-01"), np.asarray(di >= "2024-01-01"), np.ones(len(di), dtype=bool)

    def rr(c_, m, adj=False, Xl=Xl, Yd=Yd):
        y = Yd[c_]; mm = m & ~np.isnan(y)
        if mm.sum() < 60:
            return np.nan
        Xm = np.hstack([np.ones((int(mm.sum()), 1)), Xl[mm]]); b, *_ = np.linalg.lstsq(Xm, y[mm], rcond=None)
        v = 1 - (y[mm] - Xm @ b).var() / y[mm].var()
        return 1 - (1 - v) * (mm.sum() - 1) / (mm.sum() - Xl.shape[1] - 1) if adj else v
    e_ = list(range(WIN, len(di) + 1, STEP))
    LROLL[nm] = pd.Series([np.nanmedian([rr(c_, np.isin(np.arange(len(di)), np.arange(e - WIN, e))) for c_ in BROAD]) for e in e_], index=di[[e - 1 for e in e_]])
    lrows.append({"做法": nm, "项数": Xl.shape[1], "宽基: 2013–2023": float(np.median([rr(c_, lpre) for c_ in BROAD])), "宽基: 2024 之后": float(np.median([rr(c_, lpost) for c_ in BROAD])),
                  "宽基: 全期": float(np.median([rr(c_, lall) for c_ in BROAD])), "宽基: 全期 (按项数调整)": float(np.median([rr(c_, lall, True) for c_ in BROAD])),
                  "行业: 全期": float(np.nanmedian([rr(c_, lall) for c_ in SWI if c_ in Yd])), "行业: 全期 (按项数调整)": float(np.nanmedian([rr(c_, lall, True) for c_ in SWI if c_ in Yd])),
                  "滚动三年最新": float(LROLL[nm].iloc[-1]), "滚动三年最低": float(LROLL[nm].min())})
LTAB = pd.DataFrame(lrows).set_index("做法")
exm = Eo._period(IDX.join(ANTI), "ME").sub(Eo.bench_m, axis=0).dropna()
anti_tab = pd.DataFrame({L.CN[s]: {"反面指数年化超额%": float((np.log1p(Eo._period(ANTI[f"anti_{s}"], "ME")) - np.log1p(Eo.bench_m)).dropna().mean() * 1200),
                                   "风格指数年化超额%": float((np.log1p(Eo._period(IDX[s], "ME")) - np.log1p(Eo.bench_m)).dropna().mean() * 1200),
                                   "与本风格指数月超额相关": float(exm[f"anti_{s}"].corr(exm[s])),
                                   "被五条风格指数解释的比例": float(1 - np.linalg.lstsq(np.hstack([np.ones((len(exm), 1)), exm[FIVE].values]), exm[f"anti_{s}"].values, rcond=None)[1][0] / ((exm[f"anti_{s}"] - exm[f"anti_{s}"].mean()) ** 2).sum())}
                         for s in FIVE}).T

u1, base, refn = TAB.loc["U1 只有高波低流两头分开"], TAB.loc["U0 现行: 五个得分"], TAB.loc["对照: 五风格 + Barra 非线性规模"]
verdict = {}
for nm in ("U1 只有高波低流两头分开", "U2 五个风格都两头分开", "U3 五个风格都只取风格一头", "U4 五个风格都: 得分 + 是否在最高三成"):
    r = TAB.loc[nm]
    verdict[nm] = {"判据①: 2024 之后与对照相差 ≤ 0.05": bool(refn["宽基: 2024 之后"] - r["宽基: 2024 之后"] <= 0.05), "判据①: 2013–2023 不低于现行": bool(r["宽基: 2013–2023"] >= base["宽基: 2013–2023"] - 1e-9),
                   "判据②: 2024 之后不比只改高波低流低 0.02 以上": bool(u1["宽基: 2024 之后"] - r["宽基: 2024 之后"] <= 0.02), "判据②: 个股截面不低于只改高波低流": bool(r["个股截面解释比例%"] >= u1["个股截面解释比例%"] - 1e-9)}
TAB.round(4).to_csv(OUT / "two_ends_all_styles.csv", encoding="utf-8")
ENDS.round(4).to_csv(OUT / "two_ends_by_style.csv", encoding="utf-8")
LTAB.round(4).to_csv(OUT / "two_ends_long_only.csv", encoding="utf-8")
pd.DataFrame(ROLL).round(4).to_csv(OUT / "two_ends_rolling.csv", encoding="utf-8")
(OUT / "two_ends_summary.json").write_text(json.dumps({"table": TAB.reset_index().to_dict("records"), "verdict": verdict, "ends_by_style": ENDS.reset_index().to_dict("records"), "pairwise_corr": pair,
                                                       "long_only": LTAB.reset_index().to_dict("records"), "anti_index": anti_tab.reset_index().to_dict("records")}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 2, figsize=(16, 11))
ST = {"U0 现行: 五个得分": ("#14181d", 2.0, "-", "现行: 五个得分 (5 项)"), "U1 只有高波低流两头分开": ("#eda100", 1.8, "-", "只有高波低流两头分开 (6 项)"),
      "U2 五个风格都两头分开": ("#eb6834", 2.6, "-", "五个风格都两头分开 (10 项)"), "U3 五个风格都只取风格一头": ("#1baf7a", 2.0, "-", "五个风格都只取风格一头 (5 项)"),
      "对照: 五风格 + Barra 非线性规模": ("#2a78d6", 1.3, "-", "五风格 + Barra 非线性规模 (6 项)"), "Barra 全部十个": ("#9aa1a9", 1.4, "--", "Barra 十个 (10 项)")}
ax = axes[0, 0]
for nm, (col, lw_, ls, lb) in ST.items():
    ax.plot(ROLL[nm].index, ROLL[nm], color=col, lw=lw_, ls=ls, label=lb)
ax.set_ylim(0.5, 1.0); ax.grid(alpha=0.25); ax.legend(fontsize=8.8, frameon=False, loc="lower left"); ax.set_title("① 宽基指数周超额被解释的比例 (滚动三年; 纯因子收益口径)", fontsize=11, loc="left")
ax = axes[0, 1]
x = np.arange(len(FIVE)); g0, g1 = ENDS["只把它分开: 2024 之后宽基"] - base["宽基: 2024 之后"], ENDS["只把它分开: 2013–2023 宽基"] - base["宽基: 2013–2023"]
ax.bar(x - 0.2, g1, width=0.38, color="#b9bec4", edgecolor="white", label="2013–2023"); ax.bar(x + 0.2, g0, width=0.38, color="#eb6834", edgecolor="white", label="2024 之后")
for i in range(len(FIVE)):
    ax.text(i - 0.2, max(g1.iloc[i], 0) + 0.006, f"{g1.iloc[i]:+.3f}", ha="center", fontsize=8.5, color="#6b7280"); ax.text(i + 0.2, max(g0.iloc[i], 0) + 0.006, f"{g0.iloc[i]:+.3f}", ha="center", fontsize=8.5)
ax.axhline(0, color="#14181d", lw=0.8); ax.set_xticks(x); ax.set_xticklabels(ENDS.index, fontsize=10); ax.grid(alpha=0.25, axis="y"); ax.legend(fontsize=9, frameon=False, loc="upper right")
ax.set_title("② 只把一个风格两头分开, 宽基解释比例比现行多出多少", fontsize=11, loc="left")
ax = axes[1, 0]
ax.bar(x - 0.2, ENDS["两头周收益相关: 2013–2023"], width=0.38, color="#b9bec4", edgecolor="white", label="2013–2023"); ax.bar(x + 0.2, ENDS["两头周收益相关: 2024 之后"], width=0.38, color="#2a78d6", edgecolor="white", label="2024 之后")
for i in range(len(FIVE)):
    for dx, col_ in ((-0.2, "两头周收益相关: 2013–2023"), (0.2, "两头周收益相关: 2024 之后")):
        v = ENDS[col_].iloc[i]; ax.text(i + dx, v + (0.02 if v >= 0 else -0.06), f"{v:+.2f}", ha="center", fontsize=8.5)
ax.axhline(0, color="#14181d", lw=0.8); ax.axhline(1, color="#9aa1a9", lw=0.8, ls=":"); ax.set_ylim(min(-0.2, ENDS.iloc[:, :2].values.min() - 0.1), 1.08)
ax.set_xticks(x); ax.set_xticklabels(ENDS.index, fontsize=10); ax.grid(alpha=0.25, axis="y"); ax.legend(fontsize=9, frameon=False, loc="upper right")
ax.set_title("③ 每个风格「这一头」与「反面一头」周收益的相关 (同一根直线 = +1)", fontsize=11, loc="left")
ax = axes[1, 1]
for nm, col, lb in (("五条风格指数", "#14181d", "现行: 五条风格指数"), ("五条 + 高波低流反面指数", "#eda100", "五条 + 高波低流反面指数"), ("五条 + 五条反面指数", "#eb6834", "五条 + 五条反面指数")):
    ax.plot(LROLL[nm].index, LROLL[nm], color=col, lw=2.2, label=lb)
ax.set_ylim(0.5, 1.0); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="lower left"); ax.set_title("④ 多头指数口径 (滚动三年)", fontsize=11, loc="left")
fig.suptitle("「两头分开」作为五个风格的统一规则", fontsize=13.5, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97))
fig.savefig(OUT / "two_ends_all_styles.png", dpi=125)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 40)
print(TAB.round(3).to_string())
print(ENDS.round(3).T.to_string())
print("判定:", json.dumps(verdict, ensure_ascii=False))
print("风格收益两两相关:", json.dumps(pair, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print(LTAB.round(3).to_string())
print(anti_tab.round(3).to_string())
print("DONE")
