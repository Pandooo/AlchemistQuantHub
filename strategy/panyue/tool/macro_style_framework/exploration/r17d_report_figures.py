"""r17d: 第一项的汇报图 (读 r17a–r17c 的结果, 不重算)。
图一: 每个风格三档增强 ÷ 风格指数的相对净值; 图二: 九种选因子方案在五个风格范围内的秩相关信息比率与月胜率。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 .../r17d_report_figures.py ["方案名"]"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_lib as PL  # noqa: E402
from port_lib import CN, STY  # noqa: E402

OUT = PL.ROUNDS / "r17" / "results"
plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
S17 = json.loads((OUT / "r17b_summary.json").read_text(encoding="utf-8"))
NAME = sys.argv[1] if len(sys.argv) > 1 else S17["pick"]
TT = pd.read_csv(OUT / "tier_pick.csv"); TT = TT[TT["方案"] == NAME]
NAV = pd.read_csv(OUT / "tier_relative_nav.csv", index_col=0, parse_dates=True)
TC = {"相对回撤 ≤ 2%": "#2a78d6", "相对回撤 ≤ 5%": "#1baf7a", "相对回撤 ≤ 10%": "#eb6834"}
fig, axes = plt.subplots(3, 3, figsize=(21, 18.5))
axs = axes.ravel()
for ax, s in zip(axs, STY):
    g = TT[TT["风格"] == CN[s]]; seen = set()
    for _, r in g.iterrows():
        if not r["有解"] or r["配置"] in seen:
            continue
        same = g[g["配置"] == r["配置"]]["档"].tolist(); seen.add(r["配置"])
        v = NAV[f"{NAME} | {CN[s]} | {r['配置']}"].dropna()
        lab = " 与 ".join(x.replace("相对回撤 ", "") for x in same) + f" 档: 每年 {r['年化相对%']:+.1f}%, 最大回撤 {r['相对最大回撤%']:.1f}%, 月度跑赢 {r['月度跑赢%']:.0f}%\n   {r['配置'].replace('·', ' · ')}"
        ax.plot(v.index, v, color=TC[same[-1]], lw=2.4, label=lab)
    ax.axhline(1, color="#14181d", lw=0.8); ax.grid(alpha=0.25)
    ax.legend(fontsize=9.2, frameon=True, framealpha=0.9, edgecolor="none", loc="upper left")
    ax.set_title(f"{CN[s]}: 增强组合 ÷ {CN[s]}风格指数 (都扣费)", loc="left", fontsize=13)
    lo, hi = ax.get_ylim(); ax.set_ylim(lo, hi + (hi - lo) * 0.42)
[a.axis("off") for a in axs[len(STY) + 1:]]; ax = axs[len(STY)]; ax.axis("off")
txt = ["读法", "", "· 纵轴 = 增强组合净值 ÷ 风格指数净值; 向上 = 跑赢风格指数。", "· 三条线对应相对回撤 2% / 5% / 10% 三档;", "  同一个配置落在两档时只画一条。", "· 选因子: 每月按过去 60 个月的月度秩相关,",
       "  取最显著的 40 个因子, 按「最大化信息比率」配权。", "· 样本 2015-02 至 2026-07 (138 个月),", "  单边千分之 1.5, 个股层面换手。", "", "· 回撤上限是事后统计量: 只用 2020 年以前选配置,", f"  2021 年以后 15 档里守住 {int(TT['样本外: 后段守住'].sum())} 档。"]
ax.text(0.02, 0.95, "\n".join(txt), va="top", fontsize=12.5, color="#3a4048", linespacing=1.6)
fig.suptitle("风格增强三档: 相对风格指数的净值", fontsize=16, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(OUT / "report_tiers.png", dpi=105)

# 图二: 选因子方案比较
TAB = pd.read_csv(OUT / "scheme_compare.csv"); full = TAB[TAB["分段"] == "全样本"]
order = ["A0 基线", "A1 范围内评估", "A2 秩相关+回撤", "A3 长短期综合", "A4 动量+失效概率", "A5 门槛交集", "A6 按多头端选", "A7 最大化信息比率加权", "A8a 标签: 本风格正向", "A8b 标签: 残差型或其他风格", "A0 剔除模型类因子", "A7 剔除模型类因子"]
PLAIN = {"A0 基线": "基线: 60 个月秩相关的 t 值最大的 40 个", "A1 范围内评估": "改在风格范围内评估因子", "A2 秩相关+回撤": "秩相关均值 ÷ 累计秩相关的最大回撤", "A3 长短期综合": "12 / 36 / 60 个月三个窗口综合打分",
         "A4 动量+失效概率": "近期动量 + 失效概率 (华福做法)", "A5 门槛交集": "三个门槛同时满足才入选", "A6 按多头端选": "按头部 10% 的超额选 (不看秩相关)", "A7 最大化信息比率加权": "基线名单, 按最大化信息比率配权  ← 采用",
         "A8a 标签: 本风格正向": "只用滚动标签为本风格的因子", "A8b 标签: 残差型或其他风格": "只用标签为残差型或其他风格的因子", "A0 剔除模型类因子": "基线, 剔除模型类因子", "A7 剔除模型类因子": "最大化信息比率配权, 剔除模型类因子"}
fig, axes = plt.subplots(1, 2, figsize=(22, 8.6))
for ax, col, ttl in ((axes[0], "去风格: 信息比率", "合成分在风格范围内的秩相关信息比率 (年化; 合成分已去掉行业、市值、风格)\n虚线 = 基线的五风格平均"), (axes[1], "成分内: 月胜率%", "合成分在风格指数成分内的秩相关月胜率 (%)\n虚线 = 目标 65%")):
    P = full.pivot(index="方案", columns="风格", values=col).reindex(order)[[CN[s] for s in STY]]
    y = np.arange(len(order)); h = 0.15
    for k, s in enumerate(STY):
        ax.barh(y + (k - 2) * h, P[CN[s]].values, h, color=PL.COL[s], label=CN[s])
    ax.set_yticks(y); ax.set_yticklabels([PLAIN[o] for o in order] if ax is axes[0] else [""] * len(order), fontsize=11.5); ax.invert_yaxis(); ax.grid(alpha=0.25, axis="x"); ax.set_title(ttl, loc="left", fontsize=12.5)
    if col.endswith("月胜率%"):
        ax.axvline(65, color="#14181d", lw=1.2, ls="--"); ax.set_xlim(50, 95)
    else:
        ax.axvline(P.loc["A0 基线"].mean(), color="#14181d", lw=1.0, ls="--")
fig.legend(*axes[0].get_legend_handles_labels(), ncol=5, frameon=False, fontsize=12, loc="upper right", bbox_to_anchor=(0.99, 0.985))
fig.suptitle("选因子方案的比较 (2015-02 至 2026-07, 每月只用当时已知的数据)", fontsize=16, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.94)); fig.savefig(OUT / "report_schemes.png", dpi=105)
print("DONE", NAME)
