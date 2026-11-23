"""r13 之二 (SPEC.4.33): 解释力的时序 —— 五风格 对 四风格 对 Barra (逐一匹配的四个 / 五个, 全部十个)。
截面: 逐月个股收益的解释比例; 时序: 逐周截面回归得到因子收益, 滚动三年解释宽基与行业指数相对中证全指的周超额。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402
import nation_lib as N  # noqa: E402

OUT, K0 = N.R13, 36
BCN = {"size": "规模", "beta": "Beta", "momentum": "动量", "residual_volatility": "残差波动", "non_linear_size": "非线性规模", "book_to_price": "账面市值比", "liquidity": "流动性",
       "earnings_yield": "盈利收益率", "growth": "成长", "leverage": "杠杆"}
P = L.build_cache()
FOUR = list(L.STYLES)
S5, _ = N.five_style(P)
FIVE = list(L.STYLES)
sig, cols, days, T = P["sig"], P["cols"], P["days"], len(P["sig"])
U, MV, RET = P["univ"].values, P["mv"].values.astype(float), P["ret"].values.astype(float)
S = {s: S5[s].values.astype(float) for s in FIVE}
B = {k: P["B"][k].values.astype(float) for k in L.BARRA}
OK = U & ~np.isnan(MV) & np.all([~np.isnan(v) for v in B.values()], axis=0) & np.all([~np.isnan(v) for v in S.values()], axis=0)


def match(styles):
    C = np.array([[np.mean([np.corrcoef(S[s][t][OK[t]], B[k][t][OK[t]])[0, 1] for t in range(0, K0)]) for k in L.BARRA] for s in styles])
    ri, ci = linear_sum_assignment(-np.abs(C))
    return {styles[i]: L.BARRA[j] for i, j in zip(ri, ci)}


M4, M5 = match(FOUR), match(FIVE)
SETS = {"四风格": [S[s] for s in FOUR], "五风格": [S[s] for s in FIVE], "Barra 最贴近的四个": [B[k] for k in M4.values()], "Barra 最贴近的五个": [B[k] for k in M5.values()],
        "Barra 全部十个": [B[k] for k in L.BARRA]}


def wls(y, X, w):
    sw_ = np.sqrt(w)
    b, *_ = np.linalg.lstsq(X * sw_[:, None], y * sw_, rcond=None)
    res = y - X @ b
    return b, 1 - np.sum(w * res ** 2) / np.sum(w * (y - np.average(y, weights=w)) ** 2)


# ── 截面: 逐月 ──
rows = []
for t in range(K0, T):
    ok = OK[t] & ~np.isnan(RET[t])
    y, w, one = RET[t][ok], np.sqrt(MV[t][ok]), np.ones((int(ok.sum()), 1))
    rows.append({"date": sig[t], **{nm: wls(y, np.hstack([one, np.column_stack([v[t][ok] for v in vs])]), w)[1] for nm, vs in SETS.items()}})
XS = pd.DataFrame(rows).set_index("date")
XS.round(5).to_csv(OUT / "explain_xs_monthly.csv", encoding="utf-8")

# ── 时序: 逐周因子收益 → 滚动三年 ──
ser = pd.Series(days, index=days)
wk = pd.DatetimeIndex(ser.groupby(pd.Grouper(freq="W-FRI")).last().dropna().values)
PX = P["px"].reindex(wk).values.astype(float)
sig_pos = np.searchsorted(sig.values, wk.values, side="right") - 1
fr, wk_idx = {nm: [] for nm in SETS}, []
for i in range(1, len(wk)):
    k = sig_pos[i - 1]
    if k < K0 or wk[i] > P["exit"][-1]:
        continue
    y = PX[i] / PX[i - 1] - 1
    ok = OK[k] & ~np.isnan(y)
    yy, w, one = y[ok], np.sqrt(MV[k][ok]), np.ones((int(ok.sum()), 1))
    for nm, vs in SETS.items():
        fr[nm].append(wls(yy, np.hstack([one, np.column_stack([v[k][ok] for v in vs])]), w)[0][1:])
    wk_idx.append(wk[i])
wk_idx = pd.DatetimeIndex(wk_idx)
FR = {nm: np.array(v) for nm, v in fr.items()}
idx_w = P["idx_px"].reindex(wk).pct_change().reindex(wk_idx)
ref = idx_w["000985.XSHG"]
GROUPS = {"宽基": [c for c in L.BROAD if c in idx_w.columns], "行业": [f"{c}.INDX" for c in P["sw_codes"] if f"{c}.INDX" in idx_w.columns]}
WIN, STEP = 156, 4


def r2(y, X):
    m = ~np.isnan(y)
    if m.sum() < 100:
        return np.nan
    Xm = np.hstack([np.ones((int(m.sum()), 1)), X[m]]); b, *_ = np.linalg.lstsq(Xm, y[m], rcond=None)
    return 1 - (y[m] - Xm @ b).var() / y[m].var()


full, roll = {}, {g: {nm: [] for nm in SETS} for g in GROUPS}
ends = list(range(WIN, len(wk_idx) + 1, STEP))
for g, codes in GROUPS.items():
    Y = {c: (idx_w[c] - ref).values for c in codes}
    for nm in SETS:
        full[(g, nm)] = {c: r2(Y[c], FR[nm]) for c in codes}
        for e in ends:
            v = [r2(Y[c][e - WIN:e], FR[nm][e - WIN:e]) for c in codes]
            roll[g][nm].append(np.nanmedian(v))
ROLL = {g: pd.DataFrame(roll[g], index=wk_idx[[e - 1 for e in ends]]) for g in GROUPS}
for g in GROUPS:
    ROLL[g].round(4).to_csv(OUT / f"explain_ts_rolling_{'broad' if g == '宽基' else 'industry'}.csv", encoding="utf-8")
# ── 多头指数口径 (与判据 ②③ 同一算法): 四风格 / 五风格 / Barra 最贴近的五个 各做成指数, 滚动三年 ──
def slice_panel(k0):
    Q = dict(P)
    for key in ("sig", "entry", "exit"):
        Q[key] = P[key][k0:]
    for key in ("univ", "mv", "ret", "dlnpb", "ind"):
        Q[key] = P[key].iloc[k0:]
    Q["B"] = {k: v.iloc[k0:] for k, v in P["B"].items()}
    return Q


Eo = L.Engine(slice_panel(K0))
sgn5 = {s: float(np.sign(np.mean([np.corrcoef(S[s][t][OK[t]], B[k][t][OK[t]])[0, 1] for t in range(0, K0)]))) for s, k in M5.items()}
IDX = {s: Eo.index(Eo.picks(S5[s].iloc[K0:])) for s in FIVE}
IDXB = {s: Eo.index(Eo.picks(pd.DataFrame(np.where(OK, sgn5[s] * B[k], np.nan), index=sig, columns=cols).iloc[K0:])) for s, k in M5.items()}
LSETS = {"四风格": pd.DataFrame({s: IDX[s] for s in FOUR}), "五风格": pd.DataFrame(IDX), "Barra 最贴近的五个": pd.DataFrame(IDXB)}
lw_idx = Eo.idx_w
lroll, lfull = {g: {} for g in GROUPS}, {}
for nm, df in LSETS.items():
    ex = Eo._period(df, "W-FRI").sub(Eo.ref_w, axis=0).dropna()
    for g, codes in GROUPS.items():
        Yd = pd.DataFrame({c: lw_idx[c] - Eo.ref_w for c in codes if c in lw_idx.columns}).reindex(ex.index)
        lfull[(g, nm)] = {c: r2(Yd[c].values, ex.values) for c in Yd.columns}
        e_ = list(range(WIN, len(ex) + 1, STEP))
        lroll[g][nm] = pd.Series([np.nanmedian([r2(Yd[c].values[e - WIN:e], ex.values[e - WIN:e]) for c in Yd.columns]) for e in e_], index=ex.index[[e - 1 for e in e_]])
LROLL = {g: pd.DataFrame(lroll[g]) for g in GROUPS}
for g in GROUPS:
    LROLL[g].round(4).to_csv(OUT / f"explain_ts_rolling_longonly_{'broad' if g == '宽基' else 'industry'}.csv", encoding="utf-8")
LSUM = pd.DataFrame([{"组": nm, "宽基(多头指数口径, 中位)": float(np.nanmedian(list(lfull[("宽基", nm)].values()))), "行业(中位)": float(np.nanmedian(list(lfull[("行业", nm)].values()))),
                      **{L.BROAD[c]: lfull[("宽基", nm)][c] for c in GROUPS["宽基"] if c in lfull[("宽基", nm)]}} for nm in LSETS])
LSUM.round(4).to_csv(OUT / "explain_summary_longonly.csv", index=False, encoding="utf-8")
# 诊断: 2024 年 2 月初微盘股流动性冲击前后的几周对纯因子收益口径的影响
mask_ev = ~((wk_idx >= "2024-01-22") & (wk_idx <= "2024-02-29"))
diag = {nm: {"全期": float(np.nanmedian([r2((idx_w[c] - ref).values, FR[nm]) for c in GROUPS["宽基"]])),
             "剔除 2024-01-22 ~ 2024-02-29": float(np.nanmedian([r2((idx_w[c] - ref).values[mask_ev], FR[nm][mask_ev]) for c in GROUPS["宽基"]]))} for nm in SETS}

SUM = pd.DataFrame([{"组": nm, "风格个数": len(SETS[nm]), "截面解释比例(月均)%": XS[nm].mean() * 100, "相对 Barra 十个": XS[nm].mean() / XS["Barra 全部十个"].mean(),
                     "宽基(因子收益口径, 中位)": float(np.nanmedian(list(full[("宽基", nm)].values()))), "行业(中位)": float(np.nanmedian(list(full[("行业", nm)].values()))),
                     **{L.BROAD[c]: full[("宽基", nm)][c] for c in GROUPS["宽基"]}} for nm in SETS])
SUM.round(4).to_csv(OUT / "explain_summary.csv", index=False, encoding="utf-8")


def tstat(d):
    d = d.dropna()
    return float(d.mean() / (d.std(ddof=1) / np.sqrt(len(d))))


pair = {f"{a} 减 {b}": {"月均差(百分点)": float((XS[a] - XS[b]).mean() * 100), "t": tstat(XS[a] - XS[b]), "更高的月份占比": float((XS[a] > XS[b]).mean())}
        for a, b in (("五风格", "四风格"), ("五风格", "Barra 最贴近的五个"), ("四风格", "Barra 最贴近的四个"), ("五风格", "Barra 最贴近的四个"))}
yr = XS.groupby(XS.index.year).mean() * 100

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
STYLE = {"Barra 全部十个": ("#b9bec4", 1.4, "--"), "Barra 最贴近的四个": ("#9ec5f4", 1.3, "-"), "Barra 最贴近的五个": ("#2a78d6", 1.5, "-"), "四风格": ("#eb6834", 1.7, "-"), "五风格": ("#14181d", 2.5, "-")}
fig, axes = plt.subplots(3, 2, figsize=(15.5, 14.5))
ax = axes[0, 0]
for nm, (c, lw, ls) in STYLE.items():
    y = XS[nm].rolling(12).mean() * 100
    ax.plot(y.index, y, color=c, lw=lw, ls=ls, label=f"{nm}  (全期 {XS[nm].mean() * 100:.2f}%)")
ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper right"); ax.set_ylabel("%", fontsize=9)
ax.set_title("① 个股月收益差异被风格解释的比例 (滚动 12 个月)", fontsize=11, loc="left")
ax = axes[0, 1]
for nm in ("四风格", "五风格", "Barra 最贴近的五个"):
    c, lw, ls = STYLE[nm]
    y = (XS[nm].rolling(12).mean() / XS["Barra 全部十个"].rolling(12).mean())
    ax.plot(y.index, y, color=c, lw=lw, ls=ls, label=f"{nm}  (全期 {XS[nm].mean() / XS['Barra 全部十个'].mean():.2f})")
ax.axhline(0.6, color="#7a838d", lw=0.9, ls=":"); ax.text(XS.index[13], 0.605, "事前门槛 0.6", fontsize=8.5, color="#4a5158")
ax.set_ylim(0.58, 0.9); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper center", ncol=3); ax.set_title("② 相当于 Barra 全部十个风格的多少 (滚动 12 个月)", fontsize=11, loc="left")
for ax, g, ttl in ((axes[1, 0], "宽基", "③ 宽基指数周超额被解释的比例 · 纯因子收益口径 (5 个取中位, 滚动三年)"), (axes[1, 1], "行业", "④ 行业指数周超额被解释的比例 · 纯因子收益口径 (取中位, 滚动三年)")):
    for nm, (c, lw, ls) in STYLE.items():
        ax.plot(ROLL[g].index, ROLL[g][nm], color=c, lw=lw, ls=ls, label=f"{nm}  (全期 {SUM.set_index('组').at[nm, '宽基(因子收益口径, 中位)' if g == '宽基' else '行业(中位)']:.2f})")
    ax.grid(alpha=0.25); ax.legend(fontsize=8.5, frameon=False, loc="lower left" if g == "宽基" else "upper left"); ax.set_title(ttl, fontsize=11, loc="left")
for ax, g, ttl in ((axes[2, 0], "宽基", "⑤ 宽基指数周超额被解释的比例 · 多头指数口径 (判据所用, 滚动三年)"), (axes[2, 1], "行业", "⑥ 行业指数周超额被解释的比例 · 多头指数口径 (判据所用, 滚动三年)")):
    for nm in ("Barra 最贴近的五个", "四风格", "五风格"):
        c, lw, ls = STYLE[nm]
        ax.plot(LROLL[g].index, LROLL[g][nm], color=c, lw=lw, ls=ls, label=f"{nm}  (全期 {LSUM.set_index('组').at[nm, '宽基(多头指数口径, 中位)' if g == '宽基' else '行业(中位)']:.2f})")
    ax.grid(alpha=0.25); ax.legend(fontsize=8.5, frameon=False, loc="lower left" if g == "宽基" else "upper left"); ax.set_title(ttl, fontsize=11, loc="left")
fig.suptitle("风格解释力的时序: 五风格 (加国家风格) 对 四风格 对 Barra  ·  样本外 2013-01 ~ 2026-06", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.975))
fig.savefig(OUT / "explain_timeseries.png", dpi=120)
(OUT / "explain_summary.json").write_text(json.dumps({"match4": {L.CN[s]: BCN[k] for s, k in M4.items()}, "match5": {L.CN[s]: BCN[k] for s, k in M5.items()}, "summary": SUM.to_dict("records"), "pair": pair,
                                                      "by_year": yr.round(3).to_dict("index"), "latest_rolling": {g: ROLL[g].iloc[-1].round(3).to_dict() for g in GROUPS}, "longonly": LSUM.to_dict("records"), "latest_rolling_longonly": {g: LROLL[g].iloc[-1].round(3).to_dict() for g in GROUPS}, "event_diag": diag}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 30)
print("匹配(四):", {L.CN[s]: BCN[k] for s, k in M4.items()}, "\n匹配(五):", {L.CN[s]: BCN[k] for s, k in M5.items()})
print(SUM.round(3).to_string(index=False)); print(json.dumps(pair, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print(yr.round(2).to_string())
print("滚动三年, 最早与最新:", {g: {"最早": ROLL[g].iloc[0].round(2).to_dict(), "最新": ROLL[g].iloc[-1].round(2).to_dict()} for g in GROUPS})
print("\n[多头指数口径]\n", LSUM.round(3).to_string(index=False)); print("最新滚动三年:", {g: LROLL[g].iloc[-1].round(2).to_dict() for g in GROUPS})
print("事件诊断(宽基, 纯因子收益口径):", json.dumps(diag, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print("DONE")
