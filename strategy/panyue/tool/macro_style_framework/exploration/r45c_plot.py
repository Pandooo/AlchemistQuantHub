"""第四十五轮出图: ① 六条风格指数与内部的日相关 (现行 vs 我方成分换成内部指数写法); ② 逐月主导风格三条序列; ③④ 全市场 / 沪深300 累计池子增量 (内部逐月 vs 我方数据上的三种主导风格序列)。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r45c_plot.py"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

R45 = Path(__file__).resolve().parents[1] / "live" / "rounds" / "r45"; IN, OUT = R45 / "inputs", R45 / "results"
plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
IX = pd.read_csv(OUT / "index_recon.csv"); SQ = pd.read_csv(OUT / "dominant_sequences.csv", index_col=0, parse_dates=True)
NETS = pd.read_pickle(OUT / "r45_nets.pkl")
fig = plt.figure(figsize=(13, 15)); gs = fig.add_gridspec(4, 1, height_ratios=[0.9, 0.75, 1, 1])

ax = fig.add_subplot(gs[0]); q = IX[IX["段"] == "全期"].pivot(index="风格", columns="写法", values="日相关").loc[["大市值", "价值", "低波红利", "成长", "小微", "国家"]]
x = np.arange(len(q)); ax.bar(x - 0.2, q["现行"], 0.38, color="#9aa1a9", label="我方现行指数")
ax.bar(x + 0.2, q["两处都按内部"], 0.38, color="#2a6fdb", label="我方成分 + 内部指数写法 (权重乘后复权价格水平)")
for i, (a, b) in enumerate(zip(q["现行"], q["两处都按内部"])):
    ax.text(i - 0.2, a + 0.004, f"{a:.3f}", ha="center", fontsize=8.5); ax.text(i + 0.2, b + 0.004, f"{b:.3f}", ha="center", fontsize=8.5)
ax.axhline(0.99, color="#d1495b", ls="--", lw=1); ax.text(5.45, 0.992, "内部自定门槛 0.99", color="#d1495b", ha="right", fontsize=9)
ax.set_xticks(x); ax.set_xticklabels(q.index); ax.set_ylim(0.8, 1.02); ax.set_ylabel("与内部风格指数日收益相关"); ax.legend(fontsize=9, loc="lower left"); ax.grid(axis="y", alpha=0.2)
ax.set_title("一、风格指数: 换成内部的权重写法后, 大市值 / 价值 / 低波红利 / 成长 与内部指数基本重合 —— 差异主要来自内部指数脚本", loc="left", fontsize=11.5)

ax = fig.add_subplot(gs[1]); COL = {"大市值": "#2a6fdb", "成长": "#eb6834", "国家": "#eda100", "小微": "#d1495b", "价值": "#8a5cd6", "低波红利": "#1baf7a"}
ROWS = [("内部锚点 C 序列", "内部 (锚点)"), ("我方成分 + 内部指数写法", "我方成分 + 内部指数写法"), ("我方现行指数", "我方现行指数")]
for j, (k, lab) in enumerate(ROWS):
    ser = SQ[k].dropna(); nxt = list(ser.index[1:]) + [ser.index[-1] + pd.offsets.MonthEnd(1)]
    for (t, s), t2 in zip(ser.items(), nxt):
        ax.axvspan(t, t2,ymin=(2 - j) / 3 + 0.03, ymax=(3 - j) / 3 - 0.03, color=COL.get(str(s).split("、")[0], "#ddd"), lw=0)
ax.set_yticks([5 / 6, 1 / 2, 1 / 6]); ax.set_yticklabels([r[1] for r in ROWS]); ax.set_ylim(0, 1)
ax.set_xlim(SQ.index.min(), SQ.index.max() + pd.offsets.MonthEnd(1))
for s, c in COL.items():
    ax.plot([], [], color=c, lw=8, label=s)
ax.legend(ncol=6, fontsize=9, loc="upper center", bbox_to_anchor=(0.5, -0.12), frameon=False)
ax.set_title("二、逐月主导风格 (同一程序): 与内部一致率 —— 我方现行指数 6.6%, 换成内部指数写法 65.7%", loc="left", fontsize=11.5)


def cum(a, b):
    return ((np.log1p(a) - np.log1p(b)).dropna().cumsum() * 100)


for gi, dom in ((2, "全市场"), (3, "沪深300")):
    ax = fig.add_subplot(gs[gi])
    I = pd.read_csv(IN / "internal_rot6_all19_q40_monthly" / f"{dom}.csv", encoding="utf-8-sig"); I.index = pd.to_datetime(I["sig"].astype(str))
    xi = cum(I["netA"], I["netB"]); ax.plot(xi.index, xi, color="#14181d", lw=2.4, label=f"内部报出 (每年 {xi.diff().fillna(xi.iloc[0]).mean() * 12:+.1f})")
    for k, lab, col in (("内部锚点 C 序列", "我方数据 + 内部主导风格序列", "#2a6fdb"), ("我方成分 + 内部指数写法", "我方数据 + 内部指数写法求主导风格", "#eb6834"), ("单风格", "我方数据 + 我方指数 (第四十四轮复刻)", "#9aa1a9")):
        a, b = NETS[(dom, k)]; c = cum(a, b)
        ax.plot(c.index, c, color=col, lw=1.6, label=f"{lab} (每年 {c.diff().fillna(c.iloc[0]).mean() * 12:+.1f})")
    ax.axhline(0, color="#999", lw=0.6); ax.grid(alpha=0.2); ax.legend(fontsize=9, loc="upper left"); ax.set_ylabel("累计池子增量 (个点)")
    ax.set_title(f"{'三' if gi == 2 else '四'}、{dom}: 风格池内选 减 不加池 的累计差", loc="left", fontsize=11.5)
fig.tight_layout(); fig.savefig(OUT / "r45_recon.png", dpi=115); plt.close(fig)
print("DONE")
