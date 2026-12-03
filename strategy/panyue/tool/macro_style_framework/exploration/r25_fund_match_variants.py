"""r25 (SPEC.4.45 的「匹配目标基金」): 头部基金在域内复现, 模型的五个风格部分分别用三种选因子口径的增强
(全 A 选 / 域内选 / 域内分风格选); 市场部分用域内因子组合 (全 A 选的口径用全 A 选的, 其余用域内选的)。两种定域 (合同域 / 持仓域) 都做。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r25_fund_match_variants.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
import fund_lib as FL  # noqa: E402
from fund_lib import END, G, GWK, PL, POS, T0, TR, ann, ext, sig, span, wkx  # noqa: E402
from r17_lib import CN, STY  # noqa: E402

OUT = PL.ROUNDS / "r25" / "results"
OUT.mkdir(parents=True, exist_ok=True)
GROUPS = {"近 10 年前 5%": (pd.Timestamp("2016-07-29"), 10), "近 5 年前 5%": (pd.Timestamp("2021-07-30"), 5), "近 3 年前 5%": (pd.Timestamp("2023-07-31"), 3)}
SN = [CN[s] for s in STY]; DCOLS = SN + ["域基准", "现金"]; V = list(DL.VARIANTS); MODES = ("合同域", "持仓域")
ARC = FL.A.set_index("fundcode")
DOM = {}
for nm, mk in DL.DOMAINS.items():
    d, d2 = DL.build_domain(nm, mk), DL.build_domain_styles(nm, mk)
    wk_d = ((1 + d["daily"][SN + ["域基准"]].fillna(0)).groupby(pd.Grouper(freq="W-FRI")).prod() - 1).where(d["daily"][SN + ["域基准"]].notna().groupby(pd.Grouper(freq="W-FRI")).sum() > 0)
    DOM[nm] = {"X": wk_d.reindex(wkx.index).assign(现金=0.0)[DCOLS].values, "RB": d["base_net"].assign(域基准=d["bench_net"], 现金=0.0)[DCOLS],
               "RM": {v: d2["enh_net"][v].assign(域基准=d2["alpha_net"]["全A选" if v == "全A选" else "域内选"], 现金=0.0)[DCOLS] for v in V}}
HG = DL.holding_coverage_table()


def cum(lo, hi):
    return (1 + G.loc[(G.index > lo) & (G.index <= hi)].fillna(0)).prod() - 1


rng = np.random.default_rng(20261124)
ROWS, SER, SUMM = [], {}, {}
for gn, (w0, yrs) in GROUPS.items():
    alive = span.index[(span["min"] <= w0) & (span["max"] >= END)]
    ar = ((1 + cum(w0, END)) ** (1 / yrs) - 1).reindex(alive).dropna()
    pick = list(ar.index[ar >= float(ar.quantile(0.95))])
    ks = [k for k in range(T0, TR) if sig[k] >= w0]; lo_w = max(0, POS[ks[0]] - FL.WIN)
    acc = {(m_, v): {} for m_ in MODES for v in V}
    for f in pick:
        info = DL.fund_domain(ARC.at[f, "performancebenchmark"], ARC.at[f, "investfield"]); cov = DL.coverage(HG.get(f), w0)
        dom = {"合同域": info["域"], "持仓域": DL.holding_domain(cov)}
        yv = GWK[f].values; res, common = {}, None
        for m_ in MODES:
            for v in V:
                dd, rr = FL.attribute(yv, ks, DOM[dom[m_]]["X"], DOM[dom[m_]]["RM"][v], DOM[dom[m_]]["RB"], f, rng, lo_w)
                res[(m_, v)] = (dd, rr)
                if rr is not None:
                    common = dd.index if common is None else common.intersection(dd.index)
        if any(r[1] is None for r in res.values()):
            continue
        rec = {"组": gn, "基金": f, "简称": ARC.at[f, "fundabbr"], "合同域": dom["合同域"], "持仓域": dom["持仓域"], "窗口年化%": float(ar[f] * 100)}
        for (m_, v), (dd, rr) in res.items():
            rec |= {f"{m_}·{v}: {k}": rr[k] for k in ("基金年化%", "模型年化%", "月度相关", "超额%", "选股%", "仓位择时%", "风格择时%", "跑赢模型")}; acc[(m_, v)][f] = dd.loc[common]
        ROWS.append(rec)
    g = pd.DataFrame([r for r in ROWS if r["组"] == gn])
    cc = ["基金", "模型", "超额", "选股", "择时偏差"]
    out = {}
    for key, a_ in acc.items():
        e = pd.concat({f: d[cc] for f, d in a_.items()}, axis=1).T.groupby(level=1).mean().T[cc].astype(float); e["选股(扣偏差)"] = e["选股"] + e["择时偏差"]
        pre = f"{key[0]}·{key[1]}: "; sv = e["选股(扣偏差)"]
        out[f"{key[0]} | {key[1]}"] = {"模型年化 (组内等权)%": ann(e["模型"]), "模型年化中位%": float(g[pre + "模型年化%"].median()), "跑赢模型的基金%": float(g[pre + "跑赢模型"].mean() * 100), "月度相关中位": float(g[pre + "月度相关"].median()),
                                         "超额 (每年%)": float(e["超额"].mean() * 1200), "选股 (每年%)": float(sv.mean() * 1200), "选股t": float(sv.mean() / sv.std() * np.sqrt(len(sv))), "选股为正的基金%": float((g[pre + "选股%"] > 0).mean() * 100)}
        SER[(gn,) + key] = e
    SUMM[gn] = {"头部只数": int(len(g)), "头部等权年化%": ann(next(iter(SER[(gn, MODES[0], V[0])][["基金"]].items()))[1]), "对比": out}
    print(gn, "头部", len(g), "只; 等权年化", round(SUMM[gn]["头部等权年化%"], 1)); print(pd.DataFrame(out).round(2).to_string(), flush=True)
RT = pd.DataFrame(ROWS); RT.round(4).to_csv(OUT / "fund_match_variants.csv", index=False, encoding="utf-8")
(OUT / "r25_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
VC = {"全A选": "#9aa1a9", "域内选": "#2a78d6", "域内分风格选": "#eb6834"}
xd = lambda idx: ext[[list(sig).index(d) for d in idx]]  # noqa: E731
fig, axes = plt.subplots(2, 3, figsize=(24, 12.5))
for i, m_ in enumerate(MODES):
    for j, gn in enumerate(GROUPS):
        ax = axes[i, j]; e0 = SER[(gn, m_, V[0])]
        ax.plot(xd(e0.index), (1 + e0["基金"]).cumprod(), color="#14181d", lw=2.6, label=f"头部基金等权  年化 {ann(e0['基金']):+.1f}%")
        for v in V:
            e = SER[(gn, m_, v)]; c = SUMM[gn]["对比"][f"{m_} | {v}"]
            ax.plot(xd(e.index), (1 + e["模型"]).cumprod(), color=VC[v], lw=2.3 if v == "域内分风格选" else 1.8, label=f"模型 · {v}  年化 {ann(e['模型']):+.1f}%, 基金跑赢 {c['跑赢模型的基金%']:.0f}%")
        ax.set_yscale("log"); ax.grid(alpha=0.25, which="both"); ax.legend(fontsize=9.8, frameon=False, loc="upper left"); ax.set_title(f"{gn} · 按{m_}: 实际净值 对 三种选因子口径的模型", loc="left", fontsize=12.5)
fig.suptitle(f"头部基金 对 域内风格增强模型: 三种选因子口径 (至 {ext[TR - 1].date()}; 对数坐标)", fontsize=15, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(OUT / "fund_match_variants.png", dpi=105)
print("DONE")
