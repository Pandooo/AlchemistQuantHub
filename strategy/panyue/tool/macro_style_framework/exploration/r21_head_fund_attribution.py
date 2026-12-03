"""r21 (SPEC.4.41): 头部基金 (存续满 10 / 5 / 3 年的基金里收益排前 5%) 用风格增强的量化模型对齐复现, 把相对复现的超额
精确拆成 选股 / 仓位择时 / 风格择时。
  滞后权重 = 模型用的 (52 周窗口止于当月末); 同期权重 = 以当月为中心的 52 周估出来的 (事后, 只用于归因)。
  选股 = 基金收益 − 按同期权重持有模型各部分;  择时 = 按同期权重持有 − 按滞后权重持有 = 仓位择时 + 风格择时。
估计偏差的对照: 给每只基金造配比恒定的假基金 (残差在时间上打乱), 同样拆分, 算出来的择时即偏差; 结论以扣除偏差后的为准。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r21_head_fund_attribution.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fund_lib as FL  # noqa: E402
from fund_lib import ASSETS, END, FP, G, GWK, PL, POS, SL, T0, TR, Xall, ann, ext, names, sig, span, style_weights, weights_at, wkx  # noqa: E402

OUT = PL.ROUNDS / "r21" / "results"
OUT.mkdir(parents=True, exist_ok=True)
GROUPS = {"近 10 年前 5%": (pd.Timestamp("2016-07-29"), 10), "近 5 年前 5%": (pd.Timestamp("2021-07-30"), 5), "近 3 年前 5%": (pd.Timestamp("2023-07-31"), 3)}
MODEL, HALF, NPERM = "加强模型", 26, 3
NW = len(wkx)
R_M, R_S = SL[MODEL], SL["标准模型"]
abbr = dict(zip(FL.A["fundcode"], FL.A["fundcode"]))


def cum(lo, hi):
    return (1 + G.loc[(G.index > lo) & (G.index <= hi)].fillna(0)).prod() - 1


def split(yv, ks):
    return FL.split_general(yv, ks, Xall, R_M, R_S, HALF)


rng = np.random.default_rng(20261124)
FUNDS, SER, SUMM = [], {}, {}
for gn, (w0, yrs) in GROUPS.items():
    alive = span.index[(span["min"] <= w0) & (span["max"] >= END)]
    ar = ((1 + cum(w0, END)) ** (1 / yrs) - 1).reindex(alive).dropna()
    cut = float(ar.quantile(0.95)); pick = list(ar.index[ar >= cut])
    ks = [k for k in range(T0, TR) if sig[k] >= w0]
    lo_w = max(0, POS[ks[0]] - FL.WIN)
    acc = {}
    for f in pick:
        yv = GWK[f].values
        d = split(yv, ks)
        if len(d) < 24:
            continue
        rf = FP.loc[d.index, f]
        d["基金"] = rf.values; d["超额"] = d["基金"] - d["模型"]; d["选股"] = d["基金"] - d["同期配比"]; d["择时"] = d["同期配比"] - d["模型"]
        # 估计偏差的对照: 配比恒定的假基金
        wbar = d[[f"滞后_{a}" for a in ASSETS]].mean().values; wbar = wbar / wbar.sum()
        seg = np.arange(lo_w, NW); ys = yv[seg]; okw = ~np.isnan(ys)
        ws, _ = style_weights(ys, Xall[seg]); eps = ys[okw] - Xall[seg][okw] @ ws
        pt, pp, ps = [], [], []
        for _ in range(NPERM):
            yp = np.full(NW, np.nan); yp[seg[okw]] = Xall[seg][okw] @ wbar + rng.permutation(eps)
            dp = split(yp, ks).reindex(d.index)
            pt.append((dp["同期配比"] - dp["模型"]).values); pp.append(dp["仓位择时"].values); ps.append(dp["风格择时"].values)
        d["择时偏差"], d["仓位偏差"], d["风格偏差"] = np.nanmean(pt, axis=0), np.nanmean(pp, axis=0), np.nanmean(ps, axis=0)
        m = d.mean() * 1200; n_ = len(d)
        bias = float(np.nanmean(d["择时偏差"]) * 1200)
        sel_adj = d["选股"] + np.nanmean(d["择时偏差"])
        rec = {"组": gn, "基金": f, "风格分类": names.get(f), "月数": n_, "窗口年化%": float(ar[f] * 100), "基金年化%": ann(d["基金"]), "模型年化%": ann(d["模型"]), "标准模型年化%": ann(d["标准模型"]),
               "超额%": float(m["超额"]), "选股%": float(m["选股"]), "择时%": float(m["择时"]), "仓位择时%": float(m["仓位择时"]), "风格择时%": float(m["风格择时"]), "择时偏差%": bias,
               "仓位偏差%": float(np.nanmean(d["仓位偏差"]) * 1200), "风格偏差%": float(np.nanmean(d["风格偏差"]) * 1200),
               "选股%(扣偏差)": float(m["选股"]) + bias, "择时%(扣偏差)": float(m["择时"]) - bias, "仓位择时%(扣偏差)": float(m["仓位择时"] - np.nanmean(d["仓位偏差"]) * 1200),
               "风格择时%(扣偏差)": float(m["风格择时"] - np.nanmean(d["风格偏差"]) * 1200), "选股t(扣偏差)": float(sel_adj.mean() / d["选股"].std() * np.sqrt(n_)),
               "择时t(扣偏差)": float((d["择时"] - d["择时偏差"]).mean() / (d["择时"] - d["择时偏差"]).std() * np.sqrt(n_)), "月度相关": float(d["基金"].corr(d["模型"])),
               "平均仓位": float(d["同期仓位"].mean()), "仓位的波动": float(d["同期仓位"].std()), **{f"权重_{a}": float(d[f"同期_{a}"].mean()) for a in ASSETS}}
        FUNDS.append(rec); acc[f] = d
    g = pd.DataFrame([r for r in FUNDS if r["组"] == gn])
    cols_ = ["基金", "模型", "标准模型", "超额", "选股", "择时", "仓位择时", "风格择时", "择时偏差", "仓位偏差", "风格偏差"]
    eq = pd.concat({f: d[cols_] for f, d in acc.items()}, axis=1).T.groupby(level=1).mean().T[cols_].astype(float)
    eq["选股(扣偏差)"] = eq["选股"] + eq["择时偏差"]; eq["仓位择时(扣偏差)"] = eq["仓位择时"] - eq["仓位偏差"]; eq["风格择时(扣偏差)"] = eq["风格择时"] - eq["风格偏差"]
    SER[gn] = eq; eq.round(6).to_csv(OUT / f"head_group_series_{yrs}y.csv", encoding="utf-8")
    wavg = pd.concat({f: d[[f"同期_{a}" for a in ASSETS]] for f, d in acc.items()}, axis=1).T.groupby(level=1).mean().T.astype(float)
    wavg.columns = [c.replace("同期_", "") for c in wavg.columns]; wavg[ASSETS].round(4).to_csv(OUT / f"head_group_weights_{yrs}y.csv", encoding="utf-8")
    yr = (eq[["超额", "选股(扣偏差)", "仓位择时(扣偏差)", "风格择时(扣偏差)"]].groupby(eq.index.year).sum() * 100)
    q = lambda c: {"中位": float(g[c].median()), "均值": float(g[c].mean()), "为正的占比%": float((g[c] > 0).mean() * 100)}  # noqa: E731
    SUMM[gn] = {"存续基金只数": int(len(ar)), "入选门槛 (窗口年化%)": cut * 100, "头部只数": int(len(g)), "基金年化中位%": float(g["基金年化%"].median()), "模型年化中位%": float(g["模型年化%"].median()),
                "标准模型年化中位%": float(g["标准模型年化%"].median()), "跑赢模型的占比%": float((g["超额%"] > 0).mean() * 100), "月度相关中位": float(g["月度相关"].median()),
                "超额%": q("超额%"), "选股% (原始)": q("选股%"), "择时% (原始)": q("择时%"), "择时的估计偏差%": q("择时偏差%"), "选股% (扣偏差)": q("选股%(扣偏差)"), "择时% (扣偏差)": q("择时%(扣偏差)"),
                "仓位择时% (扣偏差)": q("仓位择时%(扣偏差)"), "风格择时% (扣偏差)": q("风格择时%(扣偏差)"), "选股显著 (t ≥ 2) 的占比%": float((g["选股t(扣偏差)"] >= 2).mean() * 100),
                "择时显著 (t ≥ 2) 的占比%": float((g["择时t(扣偏差)"] >= 2).mean() * 100), "选股占超额的比例 (均值之比)": float(g["选股%(扣偏差)"].mean() / g["超额%"].mean()),
                "平均仓位": float(g["平均仓位"].mean()), "平均权重%": {a: float(g[f"权重_{a}"].mean() * 100) for a in ASSETS}, "分年度%": {int(y): {c: float(v) for c, v in r.items()} for y, r in yr.iterrows()},
                "组内等权: 年化%": {"基金": ann(eq["基金"]), "模型": ann(eq["模型"]), "标准模型": ann(eq["标准模型"])}}
    print(gn, json.dumps({k: v for k, v in SUMM[gn].items() if k not in ("分年度%", "平均权重%")}, ensure_ascii=False), flush=True)
FT = pd.DataFrame(FUNDS); FT.round(4).to_csv(OUT / "head_fund_attribution.csv", index=False, encoding="utf-8")
(OUT / "r21_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
CL = {"选股(扣偏差)": "#eb6834", "风格择时(扣偏差)": "#2a78d6", "仓位择时(扣偏差)": "#1baf7a", "超额": "#14181d"}
LB = {"选股(扣偏差)": "选股", "风格择时(扣偏差)": "风格择时", "仓位择时(扣偏差)": "仓位择时", "超额": "相对模型的超额 (合计)"}
xd = lambda idx: ext[[list(sig).index(d) for d in idx]]  # noqa: E731
fig, axes = plt.subplots(3, 3, figsize=(24, 18.5))
for j, gn in enumerate(GROUPS):
    eq = SER[gn]; g = FT[FT["组"] == gn]; s_ = SUMM[gn]
    ax = axes[0, j]
    nav = (1 + eq[["基金", "模型", "标准模型"]]).cumprod()
    ax.plot(xd(nav.index), nav["基金"], color="#14181d", lw=2.6, label=f"头部基金等权 ({len(g)} 只)  年化 {ann(eq['基金']):+.1f}%")
    ax.plot(xd(nav.index), nav["模型"], color="#eb6834", lw=2.4, label=f"量化模型 (加强)  年化 {ann(eq['模型']):+.1f}%")
    ax.plot(xd(nav.index), nav["标准模型"], color="#2a78d6", lw=1.6, label=f"量化模型 (标准)  年化 {ann(eq['标准模型']):+.1f}%")
    ax.set_yscale("log"); ax.grid(alpha=0.25, which="both"); ax.legend(fontsize=10, frameon=False, loc="upper left")
    ax.set_title(f"{gn} (入选门槛: 窗口年化 ≥ {s_['入选门槛 (窗口年化%)']:.1f}%): 实际净值 对 模型净值", loc="left", fontsize=12.5)
    ax = axes[1, j]
    for c in ("超额", "选股(扣偏差)", "风格择时(扣偏差)", "仓位择时(扣偏差)"):
        v = eq[c].cumsum() * 100
        ax.plot(xd(v.index), v, color=CL[c], lw=2.6 if c in ("超额", "选股(扣偏差)") else 2.0, ls="--" if c == "超额" else "-", label=f"{LB[c]}: 每年 {eq[c].mean() * 1200:+.1f}%")
    ax.axhline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=10, frameon=False, loc="upper left"); ax.set_ylabel("累计贡献 (%, 各期相加)")
    ax.set_title(f"{gn}: 相对模型的超额拆分 (组内等权, 已扣估计偏差)", loc="left", fontsize=12.5)
    ax = axes[2, j]
    bins = np.linspace(-15, 35, 41)
    ax.hist(g["选股%(扣偏差)"].clip(-15, 35), bins=bins, color=CL["选股(扣偏差)"], alpha=0.65, label=f"选股: 中位 {g['选股%(扣偏差)'].median():+.1f}%, {(g['选股%(扣偏差)'] > 0).mean() * 100:.0f}% 为正")
    ax.hist(g["风格择时%(扣偏差)"].clip(-15, 35), bins=bins, color=CL["风格择时(扣偏差)"], alpha=0.65, label=f"风格择时: 中位 {g['风格择时%(扣偏差)'].median():+.1f}%, {(g['风格择时%(扣偏差)'] > 0).mean() * 100:.0f}% 为正")
    ax.hist(g["仓位择时%(扣偏差)"].clip(-15, 35), bins=bins, color=CL["仓位择时(扣偏差)"], alpha=0.65, label=f"仓位择时: 中位 {g['仓位择时%(扣偏差)'].median():+.1f}%, {(g['仓位择时%(扣偏差)'] > 0).mean() * 100:.0f}% 为正")
    ax.axvline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=10, frameon=False, loc="upper right"); ax.set_xlabel("每年的贡献 (%)"); ax.set_ylabel("基金只数")
    ax.set_title(f"{gn}: 逐只基金的贡献分布", loc="left", fontsize=12.5)
fig.suptitle(f"头部基金 (各窗口收益前 5%) 相对量化模型的超额: 选股与择时各贡献多少 (至 {ext[TR - 1].date()})", fontsize=15.5, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97)); fig.savefig(OUT / "head_fund_attribution.png", dpi=100)
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 50)
for gn in GROUPS:
    g = FT[FT["组"] == gn]
    print("\n==", gn, "| 分年度 %:"); print(pd.DataFrame(SUMM[gn]["分年度%"]).T.round(1).to_string())
    print(g.sort_values("选股%(扣偏差)", ascending=False).head(10)[["基金", "风格分类", "月数", "基金年化%", "模型年化%", "超额%", "选股%(扣偏差)", "风格择时%(扣偏差)", "仓位择时%(扣偏差)", "选股t(扣偏差)", "月度相关", "平均仓位", "权重_成长"]].round(2).to_string(index=False))
print("DONE")
