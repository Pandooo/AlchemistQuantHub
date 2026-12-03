"""r13 之四 (SPEC.4.36): 把「非线性」归入高波低流 —— 凸化 (H1) / 尾部 + 腰部 (H2), 对照现行 (H0) 与「五风格 + Barra 非线性规模」。
风格个数不变, 高波低流的定义不动, 只改它进入解释的方式。两种口径: 纯因子收益、多头指数。"""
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
zm = S["micro"]
# 尾部 / 腰部: 按高波低流得分在全市场内的排序分位
rk = np.array([pd.Series(np.where(U[t], zm[t], np.nan)).rank(pct=True, ascending=False).values for t in range(T)])
tail, waist = (rk <= 0.10), (rk > 0.10) & (rk <= 0.30)
conv = np.where(U, np.maximum(zm, 0) ** 2, np.nan)
conv = (conv - np.nanmean(conv, axis=1, keepdims=True)) / np.nanstd(conv, axis=1, keepdims=True)
others = [S[s] for s in FIVE if s != "micro"]
SETS = {"H0 现行五风格": others + [zm], "H1 高波低流凸化": others + [conv], "H2 高波低流 = 得分 + 尾部": others + [zm, tail.astype(float)],
        # 事后 (不在 SPEC.4.36 的登记之内): 事件里得分最高三成整体受冲击, 拐点不在 10% 处, 补两种切法
        "H3 高波低流 = 得分 + 范围内(最高三成) [事后]": others + [zm, (rk <= 0.30).astype(float)], "H4 高波低流 = 得分 + 尾部 + 腰部 [事后]": others + [zm, tail.astype(float), waist.astype(float)],
        "对照: 五风格 + Barra 非线性规模": others + [zm, B["non_linear_size"]], "Barra 全部十个": [B[k] for k in L.BARRA]}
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


def rolling(X, codes=BROAD):
    out = []
    for e in ends:
        m = np.zeros(len(wk_idx), dtype=bool); m[e - WIN:e] = True
        out.append(np.nanmedian([r2(Y[c], X, m) for c in codes]))
    return pd.Series(out, index=wk_idx[[e - 1 for e in ends]])


# ── 纯因子收益口径 ──
FR = {nm: factor_returns(e) for nm, e in SETS.items()}
rows, ROLL = [], {}
for nm, X in FR.items():
    rows.append({"做法": nm, "口径": "纯因子收益", "宽基: 2013–2023": float(np.median([r2(Y[c], X, pre) for c in BROAD])), "宽基: 2024 之后": float(np.median([r2(Y[c], X, post) for c in BROAD])),
                 "宽基: 全期": float(np.median([r2(Y[c], X, allm) for c in BROAD])), "行业: 全期": float(np.nanmedian([r2(Y[c], X, allm) for c in SWI])), "行业: 2024 之后": float(np.nanmedian([r2(Y[c], X, post) for c in SWI])),
                 "事件周没解释掉的幅度(百分点)": ev_resid(X), **{f"2024后·{L.BROAD[c]}": r2(Y[c], X, post) for c in BROAD}})
    ROLL[nm] = rolling(X)
    print("[因子收益]", nm, {k: round(v, 3) for k, v in rows[-1].items() if isinstance(v, float)}, flush=True)
# 尾部这一项的周收益与 Barra 非线性规模周收益
tail_ret = FR["H2 高波低流 = 得分 + 尾部"][:, -1]; nls_ret = FR["Barra 全部十个"][:, L.BARRA.index("non_linear_size")]
conv_ret = FR["H1 高波低流凸化"][:, -1]; micro_ret = FR["H0 现行五风格"][:, -1]
corr_tail = {"尾部项 对 Barra 非线性规模": float(np.corrcoef(tail_ret, nls_ret)[0, 1]), "同上, 2024 之后": float(np.corrcoef(tail_ret[post], nls_ret[post])[0, 1]),
             "现行高波低流 对 Barra 非线性规模": float(np.corrcoef(micro_ret, nls_ret)[0, 1]), "凸化后的高波低流 对 Barra 非线性规模": float(np.corrcoef(conv_ret, nls_ret)[0, 1]),
             "尾部项在 2024-02-08 / 02-23 偏离自身历史(标准差)": [float((tail_ret[i] - tail_ret[~ev].mean()) / tail_ret[~ev].std()) for i in np.flatnonzero(ev)[-2:]]}

# ── 个股截面 ──
xs = {nm: [] for nm in SETS}
for t in range(K0, T):
    ok = OK[t] & ~np.isnan(RET[t]); y, w = RET[t][ok], np.sqrt(np.sqrt(MV[t][ok]))
    for nm, e in SETS.items():
        X = np.hstack([np.ones((int(ok.sum()), 1)), np.column_stack([v[t][ok] for v in e])]); b, *_ = np.linalg.lstsq(X * w[:, None], y * w, rcond=None)
        res = y - X @ b; xs[nm].append(1 - np.sum(w ** 2 * res ** 2) / np.sum(w ** 2 * (y - np.average(y, weights=w ** 2)) ** 2))
XS = pd.DataFrame(xs, index=sig[K0:])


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
waist_idx = Eo.index_from_mask(waist[K0:], "sqrt_mv")
conv_idx = Eo.index(Eo.picks(pd.DataFrame(conv, index=sig, columns=cols).iloc[K0:]))        # 凸化不改变排序, 指数与现行相同 (留作核对)
LSETS = {"H0 现行五风格": IDX, "H2 高波低流 = 尾部指数 + 腰部指数": IDX.assign(waist=waist_idx)}
lw = Eo.idx_w
lrows, LROLL = [], {}
for nm, df in LSETS.items():
    ex = Eo._period(df, "W-FRI").sub(Eo.ref_w, axis=0).dropna()
    Yd = {c: (lw[c] - Eo.ref_w).reindex(ex.index).values for c in BROAD + SWI if c in lw.columns}
    X = ex.values; di = ex.index
    lpre, lpost, lall = np.asarray(di < "2024-01-01"), np.asarray(di >= "2024-01-01"), np.ones(len(di), dtype=bool)
    lev = np.asarray((di >= "2024-01-22") & (di <= "2024-02-29"))

    def rr(c, m):
        y = Yd[c]; mm = m & ~np.isnan(y)
        if mm.sum() < 60:
            return np.nan
        Xm = np.hstack([np.ones((int(mm.sum()), 1)), X[mm]]); b, *_ = np.linalg.lstsq(Xm, y[mm], rcond=None)
        return 1 - (y[mm] - Xm @ b).var() / y[mm].var()
    res = []
    for c in ("000852.XSHG", "000905.XSHG", "000300.XSHG", "932000.INDX"):
        m = ~np.isnan(Yd[c]) & ~lev; Xm = np.hstack([np.ones((int(m.sum()), 1)), X[m]]); b, *_ = np.linalg.lstsq(Xm, Yd[c][m], rcond=None)
        res.append(np.abs(Yd[c][lev] - np.hstack([np.ones((int(lev.sum()), 1)), X[lev]]) @ b).mean() * 100)
    lrows.append({"做法": nm, "口径": "多头指数", "宽基: 2013–2023": float(np.median([rr(c, lpre) for c in BROAD])), "宽基: 2024 之后": float(np.median([rr(c, lpost) for c in BROAD])),
                  "宽基: 全期": float(np.median([rr(c, lall) for c in BROAD])), "行业: 全期": float(np.nanmedian([rr(c, lall) for c in SWI if c in Yd])), "行业: 2024 之后": float(np.nanmedian([rr(c, lpost) for c in SWI if c in Yd])),
                  "事件周没解释掉的幅度(百分点)": float(np.mean(res)), **{f"2024后·{L.BROAD[c]}": rr(c, lpost) for c in BROAD}})
    e_ = list(range(WIN, len(di) + 1, STEP))
    LROLL[nm] = pd.Series([np.nanmedian([rr(c, np.isin(np.arange(len(di)), np.arange(e - WIN, e))) for c in BROAD]) for e in e_], index=di[[e - 1 for e in e_]])
    print("[多头指数]", nm, {k: round(v, 3) for k, v in lrows[-1].items() if isinstance(v, float)}, flush=True)
ex_m = Eo._period(IDX.assign(waist=waist_idx), "ME").sub(Eo.bench_m, axis=0).dropna()
waist_info = {"腰部指数年化超额%": float((np.log1p(Eo._period(waist_idx, "ME")) - np.log1p(Eo.bench_m)).dropna().mean() * 1200), "腰部与尾部月超额相关": float(ex_m["waist"].corr(ex_m["micro"])),
              "尾部指数年化超额%": float((np.log1p(Eo._period(IDX["micro"], "ME")) - np.log1p(Eo.bench_m)).dropna().mean() * 1200),
              "事件: 2024-02 第一周至 02-08 尾部 / 腰部 / 基准 的收益%": [float(((1 + s.loc["2024-01-29":"2024-02-08"]).prod() - 1) * 100) for s in (IDX["micro"], waist_idx, Eo.bench)]}
TAB = pd.DataFrame(rows + lrows)
TAB.round(4).to_csv(OUT / "micro_nonlinear.csv", index=False, encoding="utf-8")
base, refn = TAB.iloc[0], TAB[TAB["做法"].str.startswith("对照")].iloc[0]
verdict = {nm: {"2024 之后与对照相差 ≤ 0.05": bool(refn["宽基: 2024 之后"] - r["宽基: 2024 之后"] <= 0.05), "2013–2023 不低于现行": bool(r["宽基: 2013–2023"] >= base["宽基: 2013–2023"] - 1e-9)}
           for nm, r in TAB[TAB["口径"] == "纯因子收益"].set_index("做法").iterrows() if nm.startswith("H1") or nm.startswith("H2")}

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 2, figsize=(15.5, 10))
ST = {"H0 现行五风格": ("#14181d", 2.2, "-"), "H1 高波低流凸化": ("#1baf7a", 1.4, "-"), "H2 高波低流 = 得分 + 尾部": ("#eb6834", 2.2, "-"), "H3 高波低流 = 得分 + 范围内(最高三成) [事后]": ("#eda100", 1.4, "-"), "H4 高波低流 = 得分 + 尾部 + 腰部 [事后]": ("#8a5cd6", 1.6, "-"), "对照: 五风格 + Barra 非线性规模": ("#2a78d6", 1.4, "-"), "Barra 全部十个": ("#b9bec4", 1.4, "--")}
ax = axes[0, 0]
for nm, (c, lw_, ls) in ST.items():
    ax.plot(ROLL[nm].index, ROLL[nm], color=c, lw=lw_, ls=ls, label=nm)
ax.grid(alpha=0.25); ax.legend(fontsize=8.5, frameon=False, loc="lower left"); ax.set_title("① 宽基指数周超额被解释的比例 · 纯因子收益口径 (滚动三年)", fontsize=11, loc="left")
ax = axes[0, 1]
for nm, c in (("H0 现行五风格", "#14181d"), ("H2 高波低流 = 尾部指数 + 腰部指数", "#eb6834")):
    ax.plot(LROLL[nm].index, LROLL[nm], color=c, lw=2.2, label=nm)
ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="lower left"); ax.set_title("② 宽基指数周超额被解释的比例 · 多头指数口径 (滚动三年)", fontsize=11, loc="left")
ax = axes[1, 0]
sub = TAB[TAB["口径"] == "纯因子收益"]; x = np.arange(len(sub))
ax.bar(x - 0.2, sub["宽基: 2013–2023"], width=0.38, color="#b9bec4", edgecolor="white", label="2013–2023")
ax.bar(x + 0.2, sub["宽基: 2024 之后"], width=0.38, color=[ST[n][0] for n in sub["做法"]], edgecolor="white", label="2024 之后")
for i, (a_, b_) in enumerate(zip(sub["宽基: 2013–2023"], sub["宽基: 2024 之后"])):
    ax.text(i - 0.2, a_ + 0.01, f"{a_:.2f}", ha="center", fontsize=8.5); ax.text(i + 0.2, b_ + 0.01, f"{b_:.2f}", ha="center", fontsize=8.5)
ax.set_xticks(x); ax.set_xticklabels(["现行", "凸化", "得分\n+ 尾部", "得分\n+ 最高三成*", "得分 + 尾部\n+ 腰部*", "+ Barra\n非线性规模", "Barra\n十个"], fontsize=8.5); ax.set_ylim(0, 1.08); ax.grid(alpha=0.25, axis="y"); ax.legend(fontsize=9, frameon=False, loc="upper left", ncol=2)
ax.set_title("③ 宽基解释比例: 2024 年前后 (纯因子收益口径)", fontsize=11, loc="left")
ax = axes[1, 1]
zt = lambda v: (v - v[~ev].mean()) / v[~ev].std()  # noqa: E731
ax.plot(wk_idx, zt(nls_ret), color="#2a78d6", lw=1.3, label="Barra 非线性规模的周收益")
ax.plot(wk_idx, zt(tail_ret), color="#eb6834", lw=1.3, alpha=0.85, label="高波低流尾部项的周收益")
ax.set_xlim(pd.Timestamp("2023-01-01"), wk_idx[-1]); ax.axhline(0, color="#b9bec4", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper right")
ax.set_title(f"④ 两者的周收益 (各自标准化; 全期相关 {corr_tail['尾部项 对 Barra 非线性规模']:+.2f}, 2024 年之后 {corr_tail['同上, 2024 之后']:+.2f})", fontsize=10.5, loc="left")
fig.suptitle("把「非线性」归入高波低流: 尾部与腰部分开表达", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97))
fig.savefig(OUT / "micro_nonlinear.png", dpi=125)
(OUT / "micro_nonlinear_summary.json").write_text(json.dumps({"table": TAB.to_dict("records"), "verdict": verdict, "tail_vs_nls": corr_tail, "xs_r2_pct": (XS.mean() * 100).round(3).to_dict(), "waist": waist_info,
                                                              "rolling_latest": {k: float(v.iloc[-1]) for k, v in ROLL.items()}, "rolling_latest_longonly": {k: float(v.iloc[-1]) for k, v in LROLL.items()}}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 30)
print(TAB.round(3).to_string(index=False))
print("判定:", verdict); print("尾部项与非线性规模:", json.dumps(corr_tail, ensure_ascii=False, default=lambda v: round(float(v), 2)))
print("个股截面解释比例%:", (XS.mean() * 100).round(2).to_dict()); print("腰部:", json.dumps(waist_info, ensure_ascii=False, default=lambda v: round(float(v), 2)))
print("滚动最新:", {k: round(float(v.iloc[-1]), 3) for k, v in ROLL.items()}, {k: round(float(v.iloc[-1]), 3) for k, v in LROLL.items()})
print("DONE")
