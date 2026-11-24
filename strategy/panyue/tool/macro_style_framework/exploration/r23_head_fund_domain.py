"""r23 (SPEC.4.43 之四): 头部基金在各自的投资域里复现与归因。
每只基金用它自己域里的资产 (域内五个风格组合、域基准、现金) 做收益法风格分解; 量化模型 = 按权重持有该域的五个风格增强 + 域内因子组合 + 现金
(因子只在域内评估与选择, 多头侧限持 N 只)。超额拆成选股 / 仓位择时 / 风格择时并扣除估计偏差 (同 SPEC.4.41)。
同一只基金同时算上一轮的不分域模型 (全市场), 逐项对比。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r23_head_fund_domain.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
import fund_lib as FL  # noqa: E402
from fund_lib import END, FP, G, GWK, PL, POS, SL, T0, TR, Xall, ann, ext, sig, span, split_general, style_weights, wkx  # noqa: E402
from r17_lib import CN, STY  # noqa: E402

OUT = PL.ROUNDS / "r23" / "results"
OUT.mkdir(parents=True, exist_ok=True)
GROUPS = {"近 10 年前 5%": (pd.Timestamp("2016-07-29"), 10), "近 5 年前 5%": (pd.Timestamp("2021-07-30"), 5), "近 3 年前 5%": (pd.Timestamp("2023-07-31"), 3)}
SN = [CN[s] for s in STY]; DCOLS = SN + ["域基准", "现金"]
ARC = FL.A.set_index("fundcode")

# 各域: 回归用的周收益 (域内风格组合 + 域基准 + 现金) 与模型各部分的持有期净收益
DOM = {}
for nm, mk in DL.DOMAINS.items():
    d = DL.build_domain(nm, mk)
    wk_d = ((1 + d["daily"][SN + ["域基准"]].fillna(0)).groupby(pd.Grouper(freq="W-FRI")).prod() - 1).where(d["daily"][SN + ["域基准"]].notna().groupby(pd.Grouper(freq="W-FRI")).sum() > 0)
    Xd = wk_d.reindex(wkx.index).assign(现金=0.0)[DCOLS].values
    RM = d["enh_net"].assign(域基准=d["alpha_net"], 现金=0.0)[DCOLS]                 # 市场部分换成域内因子组合
    RB = d["base_net"].assign(域基准=d["bench_net"], 现金=0.0)[DCOLS]               # 对照: 只持有域内风格组合与域基准
    DOM[nm] = {"X": Xd, "RM": RM, "RB": RB, "N": d["N"]}
RM_ALL, RS_ALL = SL["加强模型"], SL["只持有风格指数"]


def cum(lo, hi):
    return (1 + G.loc[(G.index > lo) & (G.index <= hi)].fillna(0)).prod() - 1


HG = DL.holding_coverage_table()
coverage = lambda f, w0: DL.coverage(HG.get(f), w0)  # noqa: E731
holding_domain = DL.holding_domain
attribute = FL.attribute


rng = np.random.default_rng(20261124)
MODES = ("合同域", "持仓域")
ROWS, SER, SUMM = [], {}, {}
for gn, (w0, yrs) in GROUPS.items():
    alive = span.index[(span["min"] <= w0) & (span["max"] >= END)]
    ar = ((1 + cum(w0, END)) ** (1 / yrs) - 1).reindex(alive).dropna()
    pick = list(ar.index[ar >= float(ar.quantile(0.95))])
    ks = [k for k in range(T0, TR) if sig[k] >= w0]; lo_w = max(0, POS[ks[0]] - FL.WIN)
    acc = {m_: {} for m_ in MODES + ("不分域",)}
    for f in pick:
        info = DL.fund_domain(ARC.at[f, "performancebenchmark"], ARC.at[f, "investfield"]); cov = coverage(f, w0)
        dom = {"合同域": info["域"], "持仓域": holding_domain(cov)}
        yv = GWK[f].values
        dA, rA = attribute(yv, ks, Xall, RM_ALL, RS_ALL, f, rng, lo_w)
        res = {m_: attribute(yv, ks, DOM[dom[m_]]["X"], DOM[dom[m_]]["RM"], DOM[dom[m_]]["RB"], f, rng, lo_w) for m_ in MODES}
        if rA is None or any(v[1] is None for v in res.values()):
            continue
        common = dA.index
        for m_ in MODES:
            common = common.intersection(res[m_][0].index)
        rec = {"组": gn, "基金": f, "简称": ARC.at[f, "fundabbr"], "合同域": dom["合同域"], "持仓域": dom["持仓域"], "依据": info["依据"], "主指数": info["主指数"], "主题句": info["主题句"], "港股权重": info["港股权重"],
               "合同域内的持仓占比": float(cov.get(dom["合同域"], np.nan)), "持仓域内的持仓占比": float(cov.get(dom["持仓域"], np.nan)), "窗口年化%": float(ar[f] * 100),
               **{f"不分域: {k}": v for k, v in rA.items()}}
        for m_ in MODES:
            rec |= {f"{m_}: {k}": v for k, v in res[m_][1].items()}; acc[m_][f] = res[m_][0].loc[common]
        acc["不分域"][f] = dA.loc[common]; ROWS.append(rec)
    g = pd.DataFrame([r for r in ROWS if r["组"] == gn])
    cc = ["基金", "模型", "标准模型", "超额", "选股", "择时", "仓位择时", "风格择时", "择时偏差", "仓位偏差", "风格偏差"]
    EQ = {}
    for m_ in acc:
        e = pd.concat({f: d[cc] for f, d in acc[m_].items()}, axis=1).T.groupby(level=1).mean().T[cc].astype(float)
        e["选股(扣偏差)"] = e["选股"] + e["择时偏差"]; e["仓位择时(扣偏差)"] = e["仓位择时"] - e["仓位偏差"]; e["风格择时(扣偏差)"] = e["风格择时"] - e["风格偏差"]
        EQ[m_] = e; e.round(6).to_csv(OUT / f"head_series_{yrs}y_{m_}.csv", encoding="utf-8")
    SER[gn] = EQ
    st = lambda s_: {"每年%": float(s_.mean() * 1200), "t": float(s_.mean() / s_.std() * np.sqrt(len(s_))), "月度为正%": float((s_ > 0).mean() * 100)}  # noqa: E731
    cmp_ = {}
    for m_ in ("不分域",) + MODES:
        e, pre = EQ[m_], f"{m_}: "
        cmp_[m_] = {"月度相关 (中位)": float(g[pre + "月度相关"].median()), "回归解释比例 (中位)": float(g[pre + "回归解释比例"].median()), "模型年化中位%": float(g[pre + "模型年化%"].median()),
                    "只持有风格组合年化中位%": float(g[pre + "只持有风格组合年化%"].median()), "跑赢模型的占比%": float(g[pre + "跑赢模型"].mean() * 100), "组内等权: 模型年化%": ann(e["模型"]),
                    "超额 (每年%)": float(e["超额"].mean() * 1200), "选股": st(e["选股(扣偏差)"]), "仓位择时": st(e["仓位择时(扣偏差)"]), "风格择时": st(e["风格择时(扣偏差)"]),
                    "选股占超额的比例": float(e["选股(扣偏差)"].mean() / e["超额"].mean()), "选股为正的基金占比%": float((g[pre + "选股%"] > 0).mean() * 100)}
    BYD = {}
    for m_ in MODES:
        BYD[m_] = g.groupby(m_).agg(只数=("基金", "size"), 域内持仓占比中位=(f"{m_}内的持仓占比", "median"), 基金年化中位=(f"{m_}: 基金年化%", "median"), 域内模型年化中位=(f"{m_}: 模型年化%", "median"),
                                    不分域模型年化中位=("不分域: 模型年化%", "median"), 域内相关中位=(f"{m_}: 月度相关", "median"), 不分域相关中位=("不分域: 月度相关", "median"),
                                    跑赢域内模型占比=(f"{m_}: 跑赢模型", lambda x: float(x.mean() * 100)), 域内选股中位=(f"{m_}: 选股%", "median")).sort_values("只数", ascending=False)
    SUMM[gn] = {"头部只数": int(len(g)), "组内等权: 基金年化%": ann(EQ["不分域"]["基金"]), "合同域内的持仓占比 (中位)": float(g["合同域内的持仓占比"].median()), "合同域内持仓 ≥ 80% 的基金占比%": float((g["合同域内的持仓占比"] >= 0.8).mean() * 100),
                "两种定域相同的基金占比%": float((g["合同域"] == g["持仓域"]).mean() * 100), "对比": cmp_,
                "相关高于不分域的基金占比%": {m_: float((g[f"{m_}: 月度相关"] > g["不分域: 月度相关"]).mean() * 100) for m_ in MODES},
                "按域": {m_: json.loads(BYD[m_].reset_index().round(2).to_json(orient="records", force_ascii=False)) for m_ in MODES},
                "分年度%": {m_: {int(y): {c: float(v) for c, v in r.items()} for y, r in (EQ[m_][["超额", "选股(扣偏差)", "仓位择时(扣偏差)", "风格择时(扣偏差)"]].groupby(EQ[m_].index.year).sum() * 100).iterrows()} for m_ in MODES}}
    print(gn, json.dumps({k: v for k, v in SUMM[gn].items() if k not in ("按域", "分年度%", "对比")}, ensure_ascii=False), flush=True)
    print(pd.DataFrame({m_: {"月度相关中位": v["月度相关 (中位)"], "解释比例中位": v["回归解释比例 (中位)"], "模型年化(等权)%": v["组内等权: 模型年化%"], "只持有风格组合中位%": v["只持有风格组合年化中位%"], "跑赢模型%": v["跑赢模型的占比%"],
                             "超额%": v["超额 (每年%)"], "选股%": v["选股"]["每年%"], "选股t": v["选股"]["t"], "仓位择时%": v["仓位择时"]["每年%"], "风格择时%": v["风格择时"]["每年%"], "选股占比": v["选股占超额的比例"]} for m_, v in cmp_.items()}).round(2).to_string(), flush=True)
    for m_ in MODES:
        print("--", m_); print(BYD[m_].round(2).to_string(), flush=True)
RT = pd.DataFrame(ROWS); RT.round(4).to_csv(OUT / "head_fund_domain.csv", index=False, encoding="utf-8")
(OUT / "r23_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
xd = lambda idx: ext[[list(sig).index(d) for d in idx]]  # noqa: E731
CL = {"选股(扣偏差)": "#eb6834", "风格择时(扣偏差)": "#2a78d6", "仓位择时(扣偏差)": "#1baf7a", "超额": "#14181d"}
LB = {"选股(扣偏差)": "选股", "风格择时(扣偏差)": "风格择时", "仓位择时(扣偏差)": "仓位择时", "超额": "相对模型的超额 (合计)"}
MC = {"不分域": "#2a78d6", "合同域": "#9aa1a9", "持仓域": "#eb6834"}
fig, axes = plt.subplots(3, 3, figsize=(24, 18.5))
for j, gn in enumerate(GROUPS):
    EQ = SER[gn]; g = RT[RT["组"] == gn]
    ax = axes[0, j]; nav = (1 + EQ["不分域"]["基金"]).cumprod()
    ax.plot(xd(nav.index), nav, color="#14181d", lw=2.6, label=f"头部基金等权 ({len(g)} 只)  年化 {ann(EQ['不分域']['基金']):+.1f}%")
    for m_, lab in (("持仓域", "按实际持仓定域的模型"), ("合同域", "按合同基准定域的模型"), ("不分域", "上一轮的不分域模型")):
        v = (1 + EQ[m_]["模型"]).cumprod(); ax.plot(xd(v.index), v, color=MC[m_], lw=2.3 if m_ == "持仓域" else 1.8, label=f"{lab}  年化 {ann(EQ[m_]['模型']):+.1f}%")
    ax.set_yscale("log"); ax.grid(alpha=0.25, which="both"); ax.legend(fontsize=9.6, frameon=False, loc="upper left"); ax.set_title(f"{gn}: 实际净值 对 三种模型的净值", loc="left", fontsize=12.5)
    ax = axes[1, j]; e = EQ["持仓域"]
    for c_ in ("超额", "选股(扣偏差)", "风格择时(扣偏差)", "仓位择时(扣偏差)"):
        v = e[c_].cumsum() * 100
        ax.plot(xd(v.index), v, color=CL[c_], lw=2.6 if c_ in ("超额", "选股(扣偏差)") else 2.0, ls="--" if c_ == "超额" else "-", label=f"{LB[c_]}: 每年 {e[c_].mean() * 1200:+.1f}%")
    ax.axhline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=10, frameon=False, loc="upper left"); ax.set_ylabel("累计贡献 (%, 各期相加)")
    ax.set_title(f"{gn}: 相对持仓域模型的超额拆分 (组内等权, 已扣估计偏差)", loc="left", fontsize=12.5)
    ax = axes[2, j]
    bins = np.linspace(0, 1, 21)
    ax.hist(g["合同域内的持仓占比"].dropna(), bins=bins, color=MC["合同域"], alpha=0.75, label=f"落在合同域内: 中位 {g['合同域内的持仓占比'].median() * 100:.0f}%, 八成以上在域内的基金占 {(g['合同域内的持仓占比'] >= 0.8).mean() * 100:.0f}%")
    ax.hist(g["持仓域内的持仓占比"].dropna(), bins=bins, color=MC["持仓域"], alpha=0.55, label=f"落在持仓域内: 中位 {g['持仓域内的持仓占比'].median() * 100:.0f}%")
    ax.axvline(0.8, color="#14181d", lw=1, ls="--"); ax.grid(alpha=0.25); ax.legend(fontsize=9.6, frameon=False, loc="upper left"); ax.set_xlabel("窗口内各期 A 股持仓落在域内的比例 (按市值, 平均)"); ax.set_ylabel("基金只数")
    ax.set_title(f"{gn}: 实际持仓有多少落在域里", loc="left", fontsize=12.5)
fig.suptitle(f"头部基金在投资域内的复现与归因 (因子限制在域内, 多头侧限持 N 只; 至 {ext[TR - 1].date()})", fontsize=15.5, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97)); fig.savefig(OUT / "head_fund_domain.png", dpi=100)
print(RT["合同域"].value_counts().to_string()); print(RT["持仓域"].value_counts().to_string())
print("DONE")
