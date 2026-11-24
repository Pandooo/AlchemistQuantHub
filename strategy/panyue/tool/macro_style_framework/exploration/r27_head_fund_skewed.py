"""r27 (SPEC.4.47 之四): 头部基金 (三个窗口各取前 5%) 按持仓域复现, 模型用 r26 的域内模型 (小域全 A 选因子; 偏科域只做保留的风格)。
对照: 上一轮五个风格都做的两种口径 (全 A 选 / 域内选); 合同域一行。逐只基金的逐期明细存盘, 供看板使用。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r27_head_fund_skewed.py"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
import fund_lib as FL  # noqa: E402
from fund_lib import END, G, GWK, PL, POS, T0, TR, TS, ann, ext, sig, span, wkx  # noqa: E402
from r17_lib import CN, STY  # noqa: E402

OUT = PL.ROUNDS / "r27" / "results"
OUT.mkdir(parents=True, exist_ok=True)
THETA = json.loads((PL.ROUNDS / "r26" / "results" / "r26_summary.json").read_text(encoding="utf-8"))["采用的门槛"]
GROUPS = {"近 10 年前 5%": (pd.Timestamp("2016-07-29"), 10), "近 5 年前 5%": (pd.Timestamp("2021-07-30"), 5), "近 3 年前 5%": (pd.Timestamp("2023-07-31"), 3)}
SN = [CN[s] for s in STY]; DCOLS = SN + ["域基准", "现金"]
NEW, RES_A, RES_R, OLD_D, NOAI, CONTRACT = "新模型·持仓域", "残差也全A选·持仓域", "残差域内按残差收益选·持仓域", "上一轮·五风格域内选·持仓域", "不用AI类因子·持仓域", "新模型·合同域"
KEYS = [NEW, RES_A, RES_R, OLD_D, NOAI, CONTRACT]                                   # 新模型 = 风格部分全 A 选 + 残差部分域内选 (SPEC.4.51)
ARC = FL.A.set_index("fundcode")
DOM = {}
for nm, mk in DL.DOMAINS.items():
    d, d2, v2, vn = DL.build_domain(nm, mk), DL.build_domain_styles(nm, mk), DL.build_domain_v2(nm, mk, THETA), DL.build_domain_v2(nm, mk, THETA, no_ai=True)
    sty = v2["enh_net"][v2["sel"]]
    wk_d = ((1 + d["daily"][SN + ["域基准"]].fillna(0)).groupby(pd.Grouper(freq="W-FRI")).prod() - 1).where(d["daily"][SN + ["域基准"]].notna().groupby(pd.Grouper(freq="W-FRI")).sum() > 0)
    kp, bt = v2["keep"].values, v2["built"].values
    DOM[nm] = {"X": wk_d.reindex(wkx.index).assign(现金=0.0)[DCOLS].values, "RB": d["base_net"].assign(域基准=d["bench_net"], 现金=0.0)[DCOLS],
               "RM": {"new": sty.assign(域基准=v2["alpha_net"][v2["sel_resid"]], 现金=0.0)[DCOLS], "resA": sty.assign(域基准=v2["alpha_net"]["全A选"], 现金=0.0)[DCOLS],
                      "resR": sty.assign(域基准=v2["alpha_net"]["域内选·残差收益"], 现金=0.0)[DCOLS], "oldD": d2["enh_net"]["域内选"].assign(域基准=d2["alpha_net"]["域内选"], 现金=0.0)[DCOLS],
                      "noai": vn["enh_net"][vn["sel"]].assign(域基准=vn["alpha_net"][vn["sel_resid"]], 现金=0.0)[DCOLS]},
               "active": {T0 + i: np.concatenate([kp[i], [True, True]]) for i in range(len(kp)) if bt[i]}}
HG = DL.holding_coverage_table()


def cum(lo, hi):
    return (1 + G.loc[(G.index > lo) & (G.index <= hi)].fillna(0)).prod() - 1


rng = np.random.default_rng(20261124)
ROWS, SER, SUMM, DETAIL = [], {}, {}, {}
for gn, (w0, yrs) in GROUPS.items():
    alive = span.index[(span["min"] <= w0) & (span["max"] >= END)]
    ar = ((1 + cum(w0, END)) ** (1 / yrs) - 1).reindex(alive).dropna()
    pick = list(ar.index[ar >= float(ar.quantile(0.95))])
    ks = [k for k in range(T0, TR) if sig[k] >= w0]; lo_w = max(0, POS[ks[0]] - FL.WIN)
    acc = {k: {} for k in KEYS}; DETAIL[gn] = {}
    for f in pick:
        info = DL.fund_domain(ARC.at[f, "performancebenchmark"], ARC.at[f, "investfield"]); cov = DL.coverage(HG.get(f), w0)
        hd, cd = DL.holding_domain(cov), info["域"]; yv = GWK[f].values
        res = {NEW: FL.attribute(yv, ks, DOM[hd]["X"], DOM[hd]["RM"]["new"], DOM[hd]["RB"], f, rng, lo_w, active=DOM[hd]["active"]),
               RES_A: FL.attribute(yv, ks, DOM[hd]["X"], DOM[hd]["RM"]["resA"], DOM[hd]["RB"], f, rng, lo_w, active=DOM[hd]["active"]),
               RES_R: FL.attribute(yv, ks, DOM[hd]["X"], DOM[hd]["RM"]["resR"], DOM[hd]["RB"], f, rng, lo_w, active=DOM[hd]["active"]),
               NOAI: FL.attribute(yv, ks, DOM[hd]["X"], DOM[hd]["RM"]["noai"], DOM[hd]["RB"], f, rng, lo_w, active=DOM[hd]["active"]),
               OLD_D: FL.attribute(yv, ks, DOM[hd]["X"], DOM[hd]["RM"]["oldD"], DOM[hd]["RB"], f, rng, lo_w),
               CONTRACT: FL.attribute(yv, ks, DOM[cd]["X"], DOM[cd]["RM"]["new"], DOM[cd]["RB"], f, rng, lo_w, active=DOM[cd]["active"])}
        if any(r[1] is None for r in res.values()):
            continue
        common = None
        for dd, _ in res.values():
            common = dd.index if common is None else common.intersection(dd.index)
        rec = {"组": gn, "基金": f, "简称": ARC.at[f, "fundabbr"], "合同域": cd, "持仓域": hd, "持仓域覆盖%": float(cov.get(hd, np.nan) * 100) if hd != "全市场" else 100.0, "窗口年化%": float(ar[f] * 100),
               "业绩基准": str(ARC.at[f, "performancebenchmark"])[:120]}
        for key, (dd, rr) in res.items():
            rec |= {f"{key}: {k}": rr[k] for k in ("月数", "基金年化%", "模型年化%", "只持有风格组合年化%", "月度相关", "回归解释比例", "超额%", "选股%", "择时%", "仓位择时%", "风格择时%", "估计偏差%", "平均仓位", "跑赢模型")}
            acc[key][f] = dd.loc[common]
        ROWS.append(rec); DETAIL[gn][f] = res[NEW][0]
    g = pd.DataFrame([r for r in ROWS if r["组"] == gn])
    cc = ["基金", "模型", "标准模型", "超额", "选股", "择时", "仓位择时", "风格择时", "择时偏差", "仓位偏差", "风格偏差"]
    out = {}
    for key, a_ in acc.items():
        e = pd.concat({f: d[cc] for f, d in a_.items()}, axis=1).T.groupby(level=1).mean().T[cc].astype(float)
        e["选股(扣偏差)"] = e["选股"] + e["择时偏差"]; e["仓位择时(扣偏差)"] = e["仓位择时"] - e["仓位偏差"]; e["风格择时(扣偏差)"] = e["风格择时"] - e["风格偏差"]
        pre = f"{key}: "; sv = e["选股(扣偏差)"]
        out[key] = {"模型年化 (组内等权)%": ann(e["模型"]), "只持有域内风格组合年化%": ann(e["标准模型"]), "模型年化中位%": float(g[pre + "模型年化%"].median()), "被模型跑赢的基金%": float((~g[pre + "跑赢模型"].astype(bool)).mean() * 100),
                    "月度相关中位": float(g[pre + "月度相关"].median()), "回归解释比例中位": float(g[pre + "回归解释比例"].median()), "超额 (每年%)": float(e["超额"].mean() * 1200), "选股 (每年%)": float(sv.mean() * 1200),
                    "选股t": float(sv.mean() / sv.std() * np.sqrt(len(sv))), "仓位择时 (每年%)": float(e["仓位择时(扣偏差)"].mean() * 1200), "风格择时 (每年%)": float(e["风格择时(扣偏差)"].mean() * 1200),
                    "选股为正的基金%": float((g[pre + "选股%"] > 0).mean() * 100)}
        SER[(gn, key)] = e
    e0 = SER[(gn, NEW)]
    SUMM[gn] = {"头部只数": int(len(g)), "头部等权年化%": ann(e0["基金"]), "持仓域分布": g["持仓域"].value_counts().to_dict(), "对比": out,
                "分年(新模型·持仓域)": {str(y): {"基金%": float(((1 + x["基金"]).prod() - 1) * 100), "模型%": float(((1 + x["模型"]).prod() - 1) * 100), "选股%": float(x["选股(扣偏差)"].sum() * 100)} for y, x in e0.groupby(e0.index.year)}}
    print(gn, "头部", len(g), "只; 等权年化", round(SUMM[gn]["头部等权年化%"], 1)); print(pd.DataFrame(out).round(2).to_string(), flush=True)
RT = pd.DataFrame(ROWS); RT.round(4).to_csv(OUT / "head_fund_skewed.csv", index=False, encoding="utf-8")
(OUT / "r27_summary.json").write_text(json.dumps({"采用的门槛": THETA, "各组": SUMM}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
(OUT / "fund_detail.pkl").write_bytes(pickle.dumps({"detail": DETAIL, "series": {f"{k[0]}|{k[1]}": v for k, v in SER.items()}}, protocol=4))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
VC = {NEW: "#eb6834", NOAI: "#9aa1a9", RES_A: "#2a78d6"}
xd = lambda idx: ext[[list(sig).index(d) for d in idx]]  # noqa: E731
fig, axes = plt.subplots(1, 3, figsize=(24, 7))
for j, gn in enumerate(GROUPS):
    ax = axes[j]; e0 = SER[(gn, NEW)]
    ax.plot(xd(e0.index), (1 + e0["基金"]).cumprod(), color="#14181d", lw=2.6, label=f"头部基金等权  年化 {ann(e0['基金']):.1f}%")
    for key in (NOAI, RES_A, NEW):
        e = SER[(gn, key)]; c = SUMM[gn]["对比"][key]
        ax.plot(xd(e.index), (1 + e["模型"]).cumprod(), color=VC[key], lw=2.4 if key == NEW else 1.7, label=f"{key.replace('·持仓域', '')}  年化 {ann(e['模型']):.1f}%, 被它跑赢的基金 {c['被模型跑赢的基金%']:.0f}%")
    ax.set_yscale("log"); ax.grid(alpha=0.25, which="both"); ax.legend(fontsize=10, frameon=False, loc="upper left"); ax.set_title(f"{gn} · 按持仓域复现", loc="left", fontsize=13)
fig.suptitle(f"头部基金 对 域内风格增强模型 (至 {ext[TR - 1].date()}; 对数坐标; 模型 = 滞后的风格配比 × 各部分的增强)", fontsize=15, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.94)); fig.savefig(OUT / "head_fund_skewed.png", dpi=105)
print("DONE")
