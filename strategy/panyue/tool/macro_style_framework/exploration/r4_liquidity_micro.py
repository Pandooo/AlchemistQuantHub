"""r4 (SPEC.4.5): 高波低流的宏观基础 —— 估值支撑 (L1) / 估值来自流动性 (L2) / 流动性是资金空转 (L3) / 规模放大 (L4) / 出口 (L5)。
四风格用现行采用版第三版 (style_index_monitor/rounds/r12/results)。季度、不重叠。描述性检验, 不改风格定义。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "style_index_monitor" / "exploration"))
import style_lib as L  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

SRC = HERE.parents[2] / "style_index_monitor" / "rounds" / "r12" / "results"
OUT = HERE.parents[1] / "rounds" / "r4" / "results"
OUT.mkdir(parents=True, exist_ok=True)
STY, CN, KS = L.STYLES, L.CN, [-1, 0, 1, 2]
KCN = {-1: "宏观领先一季", 0: "同季", 1: "市场领先一季", 2: "市场领先两季"}
A = MatrixAdapter()
P = L.build_cache()
E = L.Engine(P)
sig, cols, entry = P["sig"], P["cols"], P["entry"]
U, MV, RET, DL = E.univ, E.mv, P["ret"].values.astype(float), P["dlnpb"].values.astype(float)
S = {s: pd.read_parquet(SRC / f"style_score_{s}.parquet").reindex(index=sig, columns=cols) for s in STY}
PICK = {s: E.picks(S[s]) for s in STY}
T = len(sig)


def port(k, p, w):
    w = w / w.sum()
    r = RET[k, p]; ok = ~np.isnan(r)
    ret = float(np.log1p((r[ok] * w[ok]).sum() / w[ok].sum()))
    v = DL[k, p]; okv = ~np.isnan(v)
    val = float((v[okv] * w[okv]).sum() / w[okv].sum()) if okv.any() else 0.0
    return ret, val


rows = []
for k in range(T):
    r = {"date": entry[k] + pd.offsets.MonthEnd(0)}
    uu = np.flatnonzero(U[k])
    r["all|ret"], r["all|val"] = port(k, uu, np.sqrt(MV[k, uu]))
    for s in STY:
        p = PICK[s][k]
        r[f"{s}|ret"], r[f"{s}|val"] = port(k, p, np.sqrt(MV[k, p]))
    order = uu[np.argsort(MV[k, uu], kind="stable")]
    for g, idx in enumerate(np.array_split(order, 10), 1):
        r[f"d{g}|ret"], r[f"d{g}|val"] = port(k, idx, np.ones(len(idx)))
    r["eq|ret"], r["eq|val"] = port(k, uu, np.ones(len(uu)))
    r["micro_mv_share"] = MV[k, PICK["micro"][k]].sum() / MV[k, uu].sum()
    r["d1_mv_share"] = MV[k, np.array_split(order, 10)[0]].sum() / MV[k, uu].sum()
    rows.append(r)
Mth = pd.DataFrame(rows).set_index("date")
Q = Mth.drop(columns=["micro_mv_share", "d1_mv_share"]).groupby(pd.Grouper(freq="QE")).sum().loc["2010-03-31":"2026-06-30"]
for nm in ["all", "eq"] + STY + [f"d{g}" for g in range(1, 11)]:
    Q[f"{nm}|fund"] = Q[f"{nm}|ret"] - Q[f"{nm}|val"]
X = {}                                                  # 相对全市场 (风格: 同为市值平方根加权; 十组: 等权)
for s in STY:
    for part in ("ret", "val", "fund"):
        X[(s, part)] = Q[f"{s}|{part}"] - Q[f"all|{part}"]
for g in range(1, 11):
    for part in ("ret", "val"):
        X[(f"d{g}", part)] = Q[f"d{g}|{part}"] - Q[f"eq|{part}"]

# ── L1 收益分解 ──
yrs = len(Q) / 4
L1 = pd.DataFrame([{"组合": "全市场" if nm == "all" else CN[nm], "年化对数收益%": Q[f"{nm}|ret"].sum() / yrs * 100, "其中估值变动%": Q[f"{nm}|val"].sum() / yrs * 100,
                    "其中基本面累积%": Q[f"{nm}|fund"].sum() / yrs * 100} for nm in ["all"] + STY])
L1["相对全市场: 收益%"] = L1["年化对数收益%"] - L1["年化对数收益%"].iloc[0]
L1["相对全市场: 估值%"] = L1["其中估值变动%"] - L1["其中估值变动%"].iloc[0]
L1["相对全市场: 基本面%"] = L1["其中基本面累积%"] - L1["其中基本面累积%"].iloc[0]
L1["超额波动里估值的占比"] = [np.nan] + [float(np.cov(X[(s, "val")], X[(s, "ret")])[0, 1] / X[(s, "ret")].var()) for s in STY]
L1.round(3).to_csv(OUT / "l1_decomposition.csv", index=False, encoding="utf-8")


# ── 宏观 ──
def load(name):
    df = A.get_matrix(name)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df[df.index.notna()].sort_index()
    return df[~df.index.duplicated(keep="last")]


def monthly(s):
    return s.dropna().asfreq("ME")


def fill_jan(s):
    s = monthly(s).copy()
    for y in sorted(set(s.index.year)):
        j, f = pd.Timestamp(y, 1, 31), pd.Timestamp(y, 2, 1) + pd.offsets.MonthEnd(0)
        if j in s.index and f in s.index:
            if pd.isna(s[j]) and pd.notna(s[f]):
                s[j] = s[f]
            elif pd.notna(s[j]) and pd.notna(s[f]):
                s[j] = s[f] = (s[j] + s[f]) / 2
    return s


Em = "mkt_cn_macro_edb_"
cred, act, odc, gdp = (load(Em + n) for n in ("credit_1m_indicator", "activity_1m_indicator", "odc_bs_1m_indicator", "gdp_1q_indicator"))
yld = load("ricequant_cn_macro_yield_1d_tenor")
ngdp = (gdp["nominal_gdp"].dropna().pct_change(4) * 100).asfreq("QE")
qe = lambda s: s.resample("QE").last()  # noqa: E731
idle = monthly(odc["claims_on_nonbank_fin"]); real = monthly(odc["claims_on_nonfin_corp"]) + monthly(odc["claims_on_households"]); ta = monthly(odc["total_assets"])
MQL = pd.DataFrame({
    "M1同比": qe(monthly(cred["m1_yoy"])), "M1减M2剪刀差": qe(monthly(cred["m1_yoy"]) - monthly(cred["m2_yoy"])),
    "M2同比减名义GDP同比": qe(monthly(cred["m2_yoy"])) - ngdp, "社融同比减名义GDP同比": qe(monthly(cred["tsf_stock_yoy"])) - ngdp,
    "资金空转: 银行对其他金融机构债权同比": qe(idle.pct_change(12) * 100), "资金空转: 该项占银行总资产比例": qe(idle / ta * 100),
    "进实体的信用: 对企业与居民债权同比": qe(real.pct_change(12) * 100),
    "10年国债收益率": qe(yld["10Y"].dropna() * 100), "1年国债收益率": qe(yld["1Y"].dropna() * 100),
    "出口同比(3月均)": qe(fill_jan(act["exports_yoy"]).rolling(3).mean()), "名义GDP同比": ngdp,
})
MQL.round(3).to_csv(OUT / "macro_quarterly_levels.csv", encoding="utf-8")
MQ = MQL.diff().loc["2009-12-31":"2026-12-31"]
LIQ = ["M1同比", "M1减M2剪刀差", "M2同比减名义GDP同比", "社融同比减名义GDP同比", "资金空转: 银行对其他金融机构债权同比", "资金空转: 该项占银行总资产比例",
       "进实体的信用: 对企业与居民债权同比", "10年国债收益率", "1年国债收益率"]
EXPECT = {v: (-1 if "收益率" in v else 1) for v in LIQ}


def leadlag(y: pd.Series, x: pd.Series, k: int):
    d = pd.concat([y.rename("y"), x.shift(-k).rename("x")], axis=1).dropna()
    r = d.y.corr(d.x)
    h1, h2 = d.loc[:"2017"], d.loc["2018":]
    return {"n": len(d), "corr": r, "t": r * np.sqrt((len(d) - 2) / (1 - r * r)), "前半": h1.y.corr(h1.x), "后半": h2.y.corr(h2.x)}


# ── L2 估值对流动性 (+ 安慰剂: 基本面) ──
rows = []
for part, tag in (("val", "估值变动"), ("fund", "基本面累积(安慰剂)"), ("ret", "超额收益")):
    for v in LIQ:
        for k in KS:
            r = leadlag(X[("micro", part)], MQ[v], k)
            ok = bool(np.sign(r["corr"]) == EXPECT[v] and abs(r["t"]) >= 2 and np.sign(r["前半"]) == np.sign(r["后半"]) == EXPECT[v])
            rows.append({"对象": tag, "指标": v, "时间关系": KCN[k], "k": k, "预期": "+" if EXPECT[v] > 0 else "−", **r, "成立": ok})
L2 = pd.DataFrame(rows)
L2.round(3).to_csv(OUT / "l2_valuation_vs_liquidity.csv", index=False, encoding="utf-8")
# 对照: 其余三个风格的估值变动对同一组指标 (同季与市场领先一季)
rows = []
for s in STY:
    for v in LIQ:
        for k in (0, 1):
            rows.append({"风格": CN[s], "指标": v, "时间关系": KCN[k], **leadlag(X[(s, "val")], MQ[v], k)})
L2S = pd.DataFrame(rows)
L2S.round(3).to_csv(OUT / "l2_all_styles.csv", index=False, encoding="utf-8")

# ── L3 空转不产生增长 ──
rows = []
lv = MQL.loc["2005-03-31":"2026-06-30"]
for v in ("资金空转: 银行对其他金融机构债权同比", "进实体的信用: 对企业与居民债权同比", "M2同比减名义GDP同比", "M1同比"):
    for h in range(0, 5):
        d = pd.concat([lv[v].rename("x"), lv["名义GDP同比"].shift(-h).rename("y")], axis=1).dropna()
        dd = pd.concat([lv[v].diff(4).rename("x"), lv["名义GDP同比"].diff(4).shift(-h).rename("y")], axis=1).dropna()
        r, r2 = d.x.corr(d.y), dd.x.corr(dd.y)
        rows.append({"指标": v, "领先季度数": h, "n": len(d), "水平相关": r, "水平t": r * np.sqrt((len(d) - 2) / (1 - r * r)), "年变化相关": r2,
                     "年变化: 2005–2015": dd.loc[:"2015"].x.corr(dd.loc[:"2015"].y), "年变化: 2016–2026": dd.loc["2016":].x.corr(dd.loc["2016":].y)})
L3 = pd.DataFrame(rows)
L3.round(3).to_csv(OUT / "l3_idle_vs_growth.csv", index=False, encoding="utf-8")

# ── L4 规模放大 ──
cand = L2[(L2["对象"] == "估值变动") & L2.k.isin([0, 1]) & (np.sign(L2["corr"]) == L2["指标"].map(EXPECT))].sort_values("t", key=abs, ascending=False)
top2 = list(dict.fromkeys(cand["指标"]))[:2]
sel = list(dict.fromkeys(top2 + ["M1同比"]))
rows = []
for v in sel:
    for k in (0, 1):
        z = (MQ[v] - MQ[v].mean()) / MQ[v].std()
        for part in ("ret", "val"):
            betas = []
            for g in range(1, 11):
                d = pd.concat([X[(f"d{g}", part)].rename("y"), z.shift(-k).rename("x")], axis=1).dropna()
                betas.append(float(np.polyfit(d.x, d.y, 1)[0] * 100))
            rho = float(pd.Series(betas).corr(pd.Series(range(1, 11)), method="spearman"))
            rows.append({"指标": v, "时间关系": KCN[k], "对象": "超额收益" if part == "ret" else "估值变动", **{f"第{g}组": b for g, b in enumerate(betas, 1)}, "系数与组序的秩相关": rho})
L4 = pd.DataFrame(rows)
L4.round(3).to_csv(OUT / "l4_size_amplification.csv", index=False, encoding="utf-8")
share = {"高波低流成分流通市值占全市场%": float(Mth["micro_mv_share"].mean() * 100), "最近12月%": float(Mth["micro_mv_share"].iloc[-12:].mean() * 100),
         "最小十分之一股票的流通市值占全市场%": float(Mth["d1_mv_share"].mean() * 100)}

# ── L5 出口 ──
rows = []
for s in STY:
    for part, tag in (("ret", "超额收益"), ("val", "估值变动"), ("fund", "基本面累积")):
        for k in KS:
            rows.append({"风格": CN[s], "对象": tag, "时间关系": KCN[k], "k": k, **leadlag(X[(s, part)], MQ["出口同比(3月均)"], k)})
L5 = pd.DataFrame(rows)
L5.round(3).to_csv(OUT / "l5_exports.csv", index=False, encoding="utf-8")

# ── 事后检验 (不在 SPEC.4.5 的事前登记之内): 高波低流的相对估值是否走在名义增长之前 ──
pd.DataFrame({f"{CN.get(a, a)}|{b}": v for (a, b), v in X.items()}).round(5).to_csv(OUT / "relative_quarterly.csv", encoding="utf-8")
rows = []
for tgt in ("M1同比", "名义GDP同比"):
    for h in range(0, 7):
        r = leadlag(X[("micro", "val")], MQ[tgt], h)
        v4_ = pd.concat([X[("micro", "val")].rolling(4).sum().rename("y"), MQL[tgt].diff(4).shift(-h).rename("x")], axis=1).dropna()
        rows.append({"目标": tgt, "市场领先季度数": h, "n": r["n"], "季度变化的相关": r["corr"], "t": r["t"], "前半": r["前半"], "后半": r["后半"], "四季变化的相关(窗口重叠)": v4_.y.corr(v4_.x)})
PH = pd.DataFrame(rows)
PH.round(3).to_csv(OUT / "posthoc_micro_leads_growth.csv", index=False, encoding="utf-8")

# ── 图 ──
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 2, figsize=(15, 9.8))
ax = axes[0, 0]
ax.plot(Q.index, X[("micro", "ret")].cumsum() * 100, color="#14181d", lw=2.2, label="相对全市场的累计超额")
ax.plot(Q.index, X[("micro", "val")].cumsum() * 100, color="#eb6834", lw=1.8, label="其中: 估值变动")
ax.plot(Q.index, X[("micro", "fund")].cumsum() * 100, color="#2a78d6", lw=1.8, label="其中: 基本面累积")
ax.axhline(0, color="#b9bec4", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper left")
ax.set_title("高波低流相对全市场的累计超额及其分解 (对数, %)", fontsize=11, loc="left")
ax = axes[0, 1]
zs = lambda s: (s - s.mean()) / s.std()  # noqa: E731
v4 = X[("micro", "val")].rolling(4).sum()
ax.plot(v4.index, zs(v4), color="#eb6834", lw=2.2, label="高波低流相对估值的四季变化")
for v, c in ((top2[0], "#2a78d6"), ("M1同比", "#1baf7a") if top2[0] != "M1同比" else (top2[1], "#1baf7a")):
    y = MQL[v].diff(4).loc[v4.index[0]:v4.index[-1]]
    ax.plot(y.index, zs(y), color=c, lw=1.5, label=v + " 的四季变化")
ax.axhline(0, color="#b9bec4", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=8.5, frameon=False, loc="upper right")
ax.set_title("高波低流的相对估值与流动性指标 (各自标准化)", fontsize=11, loc="left")
ax = axes[1, 0]
x = np.arange(1, 11)
show = L4[(L4["对象"] == "超额收益") & (L4["时间关系"] == "同季")]
for i, (_, r) in enumerate(show.iterrows()):
    ax.bar(x + (i - (len(show) - 1) / 2) * 0.26, [r[f"第{g}组"] for g in x], width=0.25, color=["#2a78d6", "#eb6834", "#1baf7a"][i % 3], edgecolor="white",
           label=f"{r['指标']} (秩相关 {r['系数与组序的秩相关']:+.2f})")
ax.axhline(0, color="#7a838d", lw=0.8); ax.set_xticks(x); ax.set_xticklabels(["最小"] + [str(g) for g in range(2, 10)] + ["最大"])
ax.grid(alpha=0.25, axis="y"); ax.legend(fontsize=8.5, frameon=False, loc="upper right")
ax.set_title("流通市值十组的季度超额对流动性指标的敏感度 (指标每变动一个标准差, 超额变动的百分点)", fontsize=10.5, loc="left")
ax = axes[1, 1]
h = np.arange(0, 5)
for i, (v, c) in enumerate((("进实体的信用: 对企业与居民债权同比", "#2a78d6"), ("资金空转: 银行对其他金融机构债权同比", "#eb6834"))):
    d = L3[L3["指标"] == v]
    ax.bar(h + (i - 0.5) * 0.38, d["年变化相关"], width=0.36, color=c, edgecolor="white", label=v.split(":")[0])
ax.axhline(0, color="#7a838d", lw=0.8); ax.set_xticks(h); ax.set_xticklabels([f"领先 {k} 季" if k else "同季" for k in h]); ax.grid(alpha=0.25, axis="y")
ax.legend(fontsize=9, frameon=False, loc="upper right"); ax.set_title("两类信用扩张与之后名义 GDP 同比的相关 (年变化对年变化, 2005–2026)", fontsize=11, loc="left")
fig.suptitle("高波低流的宏观基础: 估值、流动性、资金空转与规模放大", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97))
fig.savefig(OUT / "liquidity_micro.png", dpi=130)

summ = {"sample": [str(Q.index[0].date()), str(Q.index[-1].date()), len(Q)], "L1": L1.to_dict("records"), "L2_hits": L2[L2["成立"]].to_dict("records"),
        "L2_n_sig": {tag: int((L2[L2["对象"] == tag]["t"].abs() >= 2).sum()) for tag in L2["对象"].unique()}, "L4_selected": sel, "L4": L4.to_dict("records"), "share": share,
        "L3": L3.to_dict("records"), "L5_micro": L5[L5["风格"] == "高波低流"].to_dict("records")}
(OUT / "r4_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 60)
print("样本:", summ["sample"])
print("\n[L1 收益分解 (年化, 对数, %)]\n", L1.round(2).to_string(index=False))
for tag in ("估值变动", "基本面累积(安慰剂)", "超额收益"):
    g = L2[L2["对象"] == tag]
    print(f"\n[L2 高波低流的{tag} 对流动性指标: 相关 (t)]  |t|≥2: {int((g.t.abs() >= 2).sum())} 个 / 36, 成立 {int(g['成立'].sum())} 个")
    pv = g.assign(c=[f"{c:+.2f}({t:+.1f}){'*' if ok else ''}" for c, t, ok in zip(g["corr"], g["t"], g["成立"])]).pivot(index="指标", columns="k", values="c").reindex(LIQ)
    pv.columns = [KCN[k] for k in pv.columns]; print(pv.to_string())
print("\n[L2 对照: 四个风格的估值变动对流动性指标 (同季 / 市场领先一季)]")
print(L2S.assign(c=[f"{c:+.2f}({t:+.1f})" for c, t in zip(L2S["corr"], L2S["t"])]).pivot_table(index="指标", columns=["时间关系", "风格"], values="c", aggfunc="first").reindex(LIQ).to_string())
print("\n[L3 两类信用与之后名义 GDP]\n", L3.round(2).to_string(index=False))
print("\n[L4 规模放大] 选用指标:", sel, "\n", L4.round(2).to_string(index=False)); print("占比:", {k: round(v, 2) for k, v in share.items()})
print("\n[L5 出口]\n", L5.assign(c=[f"{c:+.2f}({t:+.1f})" for c, t in zip(L5["corr"], L5["t"])]).pivot_table(index=["风格", "对象"], columns="k", values="c", aggfunc="first").rename(columns=KCN).to_string())
print("\n[事后: 高波低流相对估值 → 之后的 M1 / 名义 GDP]\n", PH.round(2).to_string(index=False))
print("DONE")
