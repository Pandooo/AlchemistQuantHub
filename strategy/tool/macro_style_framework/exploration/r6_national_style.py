"""r6 (SPEC.4.10): 能否构建一个「国家制造」风格来承接出口。五个候选 (占比 / 规模 / 出海能力 / 出海能力 + 创新 / 制造业内的出海能力),
沿用 SPEC.4.8 的四个条件 + 三个先验阶段。复用 r5 的全部口径 (导入即重跑 r5)。"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r5_exports as R  # noqa: E402

L, A, P, E, Eo, sig, cols, U, MV, RET, ind, T, K0, STY, CN, SV, WT, XB, SW = R.L, R.A, R.P, R.E, R.Eo, R.sig, R.cols, R.U, R.MV, R.RET, R.ind, R.T, R.K0, R.STY, R.CN, R.SV, R.WT, R.XB, R.SW
OUT = Path(__file__).resolve().parents[1] / "rounds" / "r6" / "results"
OUT.mkdir(parents=True, exist_ok=True)
MANU = [801080, 801730, 801890, 801880, 801110, 801030, 801140, 801130, 801740, 801770, 801150, 801050, 801040, 801710, 801070, 801090, 801100, 801060]
STAGES = [("2018-03-01", "2018-12-31", -1, "2018 贸易摩擦升级 (应落后)"), ("2020-07-01", "2021-09-30", 1, "2020–2021 出口高增 (应占优)"), ("2023-11-01", "2024-05-31", 1, "2023–2024 出海主线 (应占优)")]


def asof(name):
    f = OUT / f"{name}_sig.parquet"
    if f.exists():
        return pd.read_parquet(f).values.astype(float)
    a = L._AsOf(A, f"gild_cn_eq_stock_mainoper_pit_{name}", cols)
    rows = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for T_ in sig:
            C = a.advance(T_)
            g = int(np.flatnonzero((~np.isnan(C)).any(axis=1)).max())
            rows.append(L._lastvalid(C[list(range(g - 5, g + 1))]))
    df = pd.DataFrame(np.array(rows, dtype="float64"), index=sig, columns=cols)
    df.to_parquet(f)
    return df.values


share = R.ov                                                     # 未披露记 0
amt = np.where(U, np.nan_to_num(asof("overseas_income_annualized")), np.nan)
gap = np.where(U, asof("overseas_margin_gap"), np.nan)
rd = np.where(U, P["D"]["G7"].values.astype(float), np.nan)
z0 = lambda x: np.where(U, np.nan_to_num(R.rank_z(x, U)), np.nan)  # noqa: E731  排序标准化, 缺失取中性
zs, za, zg, zr = z0(share), z0(amt), z0(gap), z0(rd)
manu = np.isin(ind, MANU)
C_score = (zs + za + zg) / 3
CAND = {"A 境外收入占比": share, "B 境外收入规模": amt, "C 出海能力 (占比+规模+毛利率差)": C_score, "D 出海能力 + 研发强度": (zs + za + zg + zr) / 4,
        "E 制造业内的出海能力": np.where(manu, C_score, np.nan),
        # 事后稳健性 (不在 SPEC.4.10 的事前登记之内): B 通过后, 看它的独立性是否来自金融业与非制造业的大市值公司
        "F 境外收入规模, 剔除金融 (事后)": np.where(np.isin(ind, [801780, 801790, 801190]), np.nan, amt),
        "G 境外收入规模, 只在制造业内 (事后)": np.where(manu, amt, np.nan),
        # 安慰剂: 只按流通市值取制造业里最大的 —— 若它与 G 表现相同, 起作用的是「大」而不是「境外收入」
        "H 安慰剂: 制造业内流通市值最大 (事后)": np.where(manu & U, MV, np.nan),
        "I 制造业内境外收入占比 (事后)": np.where(manu, share, np.nan)}
# 参考用的制造业宏观量 (季内变化)
act = R.act
MQ2 = pd.DataFrame({"工业增加值同比": R.fill_jan(act["industrial_output_yoy"]).rolling(3).mean().resample("QE").last(),
                    "制造业投资累计同比": R.fill_jan(act["fai_manufacturing_ytd_yoy"]).resample("QE").last(),
                    "制造业PMI": act["pmi_manufacturing"].dropna().asfreq("ME").rolling(3).mean().resample("QE").last()}).diff()
size_rank = np.array([pd.Series(MV[t]).where(U[t]).rank(pct=True).values for t in range(T)])
bx_size = P["B"]["size"].values.astype(float)
idx4 = pd.DataFrame({s: Eo.index(Eo.picks(R.S[s].iloc[K0:])) for s in STY})
ex4 = Eo._period(idx4, "ME").sub(Eo.bench_m, axis=0).dropna()
ts4 = Eo.ts_r2(Eo._period(idx4, "W-FRI").sub(Eo.ref_w, axis=0).dropna())
NAV, rows, detail, IDX5 = {}, [], {}, {}
for name, sc in CAND.items():
    df = pd.DataFrame(sc, index=sig, columns=cols)
    picks = E.picks(df)
    m_rows, comp, pct = [], [], []
    for k in range(T):
        uu = np.flatnonzero(U[k]); p = picks[k]
        a_ret, a_val = R.port(k, uu, np.sqrt(MV[k, uu])); e_ret, e_val = R.port(k, p, np.sqrt(MV[k, p]))
        sp = []
        for c in np.unique(ind[k, uu][~np.isnan(ind[k, uu])]):
            ix = uu[(ind[k, uu] == c) & ~np.isnan(sc[k, uu])]
            if len(ix) < 20:
                continue
            hi = sc[k, ix] > np.median(sc[k, ix])
            if hi.sum() >= 5 and (~hi).sum() >= 5:
                sp.append(np.nanmean(RET[k, ix[hi]]) - np.nanmean(RET[k, ix[~hi]]))
        m_rows.append({"date": R.entry[k] + pd.offsets.MonthEnd(0), "x": e_ret - a_ret, "within": float(np.mean(sp)) if sp else np.nan})
        if k >= K0:
            w = np.sqrt(MV[k, p]); w = w / w.sum()
            comp.append(pd.Series(w).groupby(ind[k, p]).sum()); pct.append(float((size_rank[k, p] * w).sum()))
    Qx = pd.DataFrame(m_rows).set_index("date").groupby(pd.Grouper(freq="QE")).sum().loc["2010-03-31":"2026-06-30"]
    ll = {(obj, k): R.leadlag(Qx[col], R.MQ["出口同比"], k) for obj, col in (("指数", "x"), ("行业内", "within")) for k in (0, 1)}
    ok_i = {key: bool(v["corr"] > 0 and abs(v["t"]) >= 2 and v["前半"] > 0 and v["后半"] > 0) for key, v in ll.items()}
    ref = {m: round(float(max((R.leadlag(Qx["x"], MQ2[m], k) for k in (0, 1)), key=lambda v: abs(v["t"]))["corr"]), 2) for m in MQ2.columns}
    # 截面
    z = z0(sc); xr = []
    for t in range(K0, T):
        ok = U[t] & ~np.isnan(RET[t]) & ~np.isnan(WT[t]) & ~np.isnan(z[t]) & np.all([~np.isnan(SV[s][t]) for s in STY], axis=0) & ~np.isnan(XB[t]).any(axis=1) & ~np.isnan(ind[t])
        y, w, one = RET[t][ok], WT[t][ok], np.ones((int(ok.sum()), 1))
        X4 = np.column_stack([SV[s][t][ok] for s in STY]); zz = z[t][ok]
        within = zz - pd.Series(zz).groupby(ind[t][ok]).transform("mean").values
        xr.append({"r4": R.wls_r2(y, np.hstack([one, X4]), w), "r5": R.wls_r2(y, np.hstack([one, X4, zz[:, None]]), w), "rb": R.wls_r2(y, np.hstack([one, XB[t][ok]]), w),
                   "ind_share": 1 - within.var() / zz.var(), **{f"c|{s}": np.corrcoef(zz, SV[s][t][ok])[0, 1] for s in STY}, "c|size": np.corrcoef(zz, bx_size[t][ok])[0, 1]})
    xr = pd.DataFrame(xr)
    # 时序: 被四风格解释的比例 / 第五个指数的增量
    idx5 = Eo.index(Eo.picks(df.iloc[K0:]))
    em = (Eo._period(idx5, "ME") - Eo.bench_m).reindex(ex4.index)
    Xr = np.column_stack([np.ones(len(ex4)), ex4[STY].values]); b, *_ = np.linalg.lstsq(Xr, em.values, rcond=None)
    res = em.values - Xr @ b; se = np.sqrt(np.diag(np.linalg.inv(Xr.T @ Xr)) * res.var(ddof=5))
    ts5 = Eo.ts_r2(Eo._period(idx4.assign(n5=idx5), "W-FRI").sub(Eo.ref_w, axis=0).dropna())
    # 先验阶段 (全样本指数)
    full = E.index(picks); hits, st_txt = 0, []
    for a_, b_, sg, nm in STAGES:
        exs = float((1 + full.loc[a_:b_]).prod() - (1 + E.bench.loc[a_:b_]).prod())
        hit = bool(np.sign(exs) == sg); hits += hit; st_txt.append(f"{nm.split(' (')[0]} {exs * 100:+.1f}%{'✓' if hit else '✗'}")
    comp = pd.DataFrame(comp).fillna(0).mean().sort_values(ascending=False)
    span_r2 = float(1 - res.var() / em.values.var())
    ratio4, ratio5 = float(xr["r4"].mean() / xr["rb"].mean()), float(xr["r5"].mean() / xr["rb"].mean())
    b4, b5, s4, s5 = float(pd.Series(ts4["broad"]).median()), float(pd.Series(ts5["broad"]).median()), float(pd.Series(ts4["sw1"]).median()), float(pd.Series(ts5["sw1"]).median())
    c1 = bool(any(ok_i.values())); c2 = bool(span_r2 < 0.5); c3 = bool(ratio5 - ratio4 >= 0.01 and b5 >= b4 and s5 >= s4)
    c4 = bool(xr["ind_share"].mean() < 0.5 or ok_i[("行业内", 0)] or ok_i[("行业内", 1)])
    NAV[name] = (1 + idx5).cumprod() / (1 + Eo.bench).cumprod()
    te = float((Eo._period(idx5, "ME") - Eo.bench_m).dropna().std() * np.sqrt(12) * 100)
    IDX5[name] = idx5
    rows.append({"候选": name, "超额年化波动%": te, "年化超额%": float((np.log1p(Eo._period(idx5, "ME")) - np.log1p(Eo.bench_m)).dropna().mean() * 1200), "成分市值分位": float(np.mean(pct)),
                 "前四大行业": "、".join(f"{SW.get(int(c), int(c))} {v * 100:.0f}%" for c, v in comp.head(4).items()),
                 "指数超额对出口: 同季": ll[("指数", 0)]["corr"], "同季t": ll[("指数", 0)]["t"], "指数超额对出口: 市场领先一季": ll[("指数", 1)]["corr"], "领先t": ll[("指数", 1)]["t"],
                 "行业内高减低对出口: 同季": ll[("行业内", 0)]["corr"], "行业内同季t": ll[("行业内", 0)]["t"], "行业内: 市场领先一季": ll[("行业内", 1)]["corr"], "行业内领先t": ll[("行业内", 1)]["t"],
                 "参考: 对工业增加值": ref["工业增加值同比"], "参考: 对制造业投资": ref["制造业投资累计同比"], "参考: 对制造业PMI": ref["制造业PMI"],
                 "四风格对它的解释比例": span_r2, "剩余部分年化%": float(b[0] * 1200), "剩余t": float(b[0] / se[0]),
                 **{f"载荷 {CN[s]}": float(b[i + 1]) for i, s in enumerate(STY)}, **{f"与{CN[s]}得分相关": float(xr[f"c|{s}"].mean()) for s in STY}, "与Barra规模相关": float(xr["c|size"].mean()),
                 "行业差异占截面方差": float(xr["ind_share"].mean()), "截面解释力比: 四风格": ratio4, "加入后": ratio5, "宽基: 四风格": b4, "宽基: 加入后": b5, "行业: 四风格": s4, "行业: 加入后": s5,
                 "中证500: 四风格": float(ts4["broad"]["000905.XSHG"]), "中证500: 加入后": float(ts5["broad"]["000905.XSHG"]),
                 "先验阶段": "；".join(st_txt), "先验命中": hits, "i 宏观联系": c1, "ii 未被吸收": c2, "iii 有增量": c3, "iv 公司特征": c4, "四条全过": bool(c1 and c2 and c3 and c4)})
    print(f"[done] {name}: 解释比例 {span_r2:.2f} | 条件 {c1, c2, c3, c4} | 先验 {hits}/3", flush=True)
TAB = pd.DataFrame(rows).set_index("候选")
pd.DataFrame(IDX5).assign(bench=Eo.bench).to_csv(OUT / "candidate_index_ret_daily.csv", encoding="utf-8")
exm = pd.DataFrame({k: Eo._period(v, "ME") - Eo.bench_m for k, v in IDX5.items()}).dropna()
exm.corr().round(2).to_csv(OUT / "candidate_excess_corr.csv", encoding="utf-8")
TAB.round(4).to_csv(OUT / "national_style_candidates.csv", encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
COLS = ["#7a838d", "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#8a5cd6", "#14181d", "#b9bec4", "#c0392b"]
short = [n.split(" ")[0] + ("*" if "事后" in n else "") for n in TAB.index]
fig, axes = plt.subplots(2, 2, figsize=(15, 9.6))
ax = axes[0, 0]
for (n, s), c in zip(NAV.items(), COLS):
    ax.plot(s.index, s, color=c, lw=1.7, label=n.replace(" (占比+规模+毛利率差)", ""))
ax.axhline(1, color="#b9bec4", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper left")
ax.set_title("五个候选指数相对中证全指全收益的净值 (2013-01 = 1)", fontsize=11, loc="left")
x = np.arange(len(TAB))
ax = axes[0, 1]
bars = ax.bar(x, TAB["四风格对它的解释比例"], color=COLS, edgecolor="white")
for b_, v in zip(bars, TAB["四风格对它的解释比例"]):
    ax.text(b_.get_x() + b_.get_width() / 2, v + 0.01, f"{v:.2f}", ha="center", fontsize=9)
ax.axhline(0.5, color="#14181d", lw=1, ls="--"); ax.text(len(TAB) - 0.5, 0.51, "门槛 0.5 (低于才算独立)", ha="right", fontsize=8.5)
ax.set_xticks(x); ax.set_xticklabels(short, fontsize=8.5); ax.set_ylim(0, 1); ax.grid(alpha=0.25, axis="y")
ax.set_title("现有四个风格能解释候选指数月超额的比例", fontsize=11, loc="left")
ax = axes[1, 0]
for i, (col, lab, c) in enumerate((("指数超额对出口: 同季", "指数超额 · 同季", "#2a78d6"), ("指数超额对出口: 市场领先一季", "指数超额 · 市场领先一季", "#9ec5f4"),
                                   ("行业内高减低对出口: 同季", "行业内高减低 · 同季", "#eb6834"), ("行业内: 市场领先一季", "行业内高减低 · 市场领先一季", "#f5b89c"))):
    ax.bar(x + (i - 1.5) * 0.2, TAB[col], width=0.19, color=c, edgecolor="white", label=lab)
for v in (0.25, -0.25):
    ax.axhline(v, color="#b9bec4", lw=0.8, ls=":")
ax.axhline(0, color="#7a838d", lw=0.8); ax.set_xticks(x); ax.set_xticklabels(short, fontsize=8.5); ax.grid(alpha=0.25, axis="y"); ax.set_ylim(-0.3, 0.42); ax.legend(fontsize=8.5, frameon=False, ncol=2, loc="upper left")
ax.set_title("候选对出口同比季内变化的相关 (虚线约为 |t| = 2)", fontsize=11, loc="left")
ax = axes[1, 1]
ax.bar(x - 0.2, TAB["宽基: 加入后"] - TAB["宽基: 四风格"], width=0.38, color="#2a78d6", edgecolor="white", label="宽基解释比例的变化")
ax.bar(x + 0.2, TAB["加入后"] - TAB["截面解释力比: 四风格"], width=0.38, color="#eda100", edgecolor="white", label="截面解释力比的变化")
ax.axhline(0, color="#7a838d", lw=0.8); ax.set_xticks(x); ax.set_xticklabels(short, fontsize=8.5); ax.grid(alpha=0.25, axis="y"); ax.set_ylim(top=0.07); ax.legend(fontsize=9, frameon=False, loc="upper right")
ax.set_title("作为第五个风格加入后, 解释力的变化", fontsize=11, loc="left")
fig.suptitle("能否构建「国家制造」风格: 五个事前登记的候选 (A–E) 与两个事后稳健性检验 (F、G, 带 *)", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97))
fig.savefig(OUT / "national_style.png", dpi=130)
(OUT / "r6_summary.json").write_text(json.dumps({"candidates": TAB.reset_index().to_dict("records"), "stages": [s[3] for s in STAGES]}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 60); pd.set_option("display.max_colwidth", 80)
print("\n", TAB.round(3).T.to_string())
print("DONE")
