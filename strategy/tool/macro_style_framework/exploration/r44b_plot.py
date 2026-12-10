"""第四十四轮出图: ① 全市场池子增量从我的口径到内部报出值的逐步瀑布; ② 全市场累计池子增量 (内部原样 vs 六个强制单一风格池), 底色 = 当月主导风格。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r44b_plot.py"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

BASE = Path(__file__).resolve().parents[1] / "live" / "rounds"
OUT = BASE / "r44" / "results"
plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False

# 瀑布 (第四十轮累计消融 + 窗口拆分 + 内部报出值)
STEPS = [("我的口径", -8.08, True), ("主导风格改单风格解释度", -2.34, False), ("单调性改单月", -1.93, False), ("加权改最大化信息比率", -1.47, False),
         ("缺值改记中性", -1.47, False), ("持股改 20 只", -3.91, False), ("池子改各风格并集", -4.97, False), ("去掉期数下限", -2.20, False),
         ("窗口改止于 t-1 (=内部原样复刻)", -2.45, True), ("未解释: 内部数据 / 风格侧", 3.00, False), ("内部报出值", 3.00, True)]
NETS = pd.read_pickle(OUT / "r44_nets.pkl")
DS = pd.read_csv(OUT / "dominant_style_monthly.csv", index_col=0, parse_dates=True)["主导风格"]

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 11), gridspec_kw={"height_ratios": [1, 1.15]})
prev = 0.0
for i, (nm, v, total) in enumerate(STEPS):
    if total:
        ax1.bar(i, v, color="#14181d" if nm != "内部报出值" else "#2a6fdb", width=0.62)
        ax1.text(i, v + (0.35 if v >= 0 else -0.35), f"{v:+.1f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=9.5)
    else:
        d = v - prev; col = "#1baf7a" if d > 0 else ("#d1495b" if d < 0 else "#9aa1a9")
        if nm.startswith("未解释"):
            col = "#eda100"
        ax1.bar(i, d, bottom=prev, color=col, width=0.62)
        ax1.text(i, max(prev, v) + 0.35, f"{d:+.1f}", ha="center", va="bottom", fontsize=9.5)
    prev = v
ax1.axhline(0, color="#999", lw=0.7)
ax1.set_xticks(range(len(STEPS))); ax1.set_xticklabels([s[0] for s in STEPS], rotation=22, ha="right", fontsize=9)
ax1.set_ylabel("全市场池子增量 (每年个点)"); ax1.grid(axis="y", alpha=0.2)
ax1.set_title("一、全市场「风格池内选 减 不加池」: 从我的口径一步步换成内部写法 (绿 = 改善, 红 = 变差, 黄 = 方法之外的剩余差距)", loc="left", fontsize=12)

COL = {"国家": "#fde68a", "大市值": "#bfdbfe", "价值": "#e9d5ff"}
x0 = None
for t, s in DS.items():
    ax2.axvspan(t, t + pd.offsets.MonthEnd(1), color=COL.get(s, "#eee"), alpha=0.55, lw=0)
LINES = [("单风格", "内部原样复刻 (主导风格逐月定)", "#14181d", 2.4)] + [(f"强制{k}", f"强制·{c}", col, 1.3) for k, c, col in
         [("micro", "小微", "#d1495b"), ("growth", "成长", "#eb6834"), ("nation", "国家", "#8a5cd6"), ("big", "大市值", "#2a6fdb"), ("valq", "价值", "#1baf7a"), ("lvd", "低波红利", "#6b7280")]]
for key, lab, col, lw in LINES:
    a, b = NETS[("全市场", key)]; x = (np.log1p(a) - np.log1p(b)).dropna()
    ax2.plot(x.index, x.cumsum() * 100, color=col, lw=lw, label=f"{lab} (每年 {x.mean() * 1200:+.1f})")
ax2.axhline(0, color="#999", lw=0.6); ax2.grid(alpha=0.2); ax2.legend(fontsize=9, loc="lower left", ncol=2)
ax2.set_ylabel("累计池子增量 (个点)")
ax2.set_title("二、全市场累计池子增量: 我方主导风格序列 (底色: 黄 = 国家, 蓝 = 大市值, 紫 = 价值) vs 每月固定用同一个风格做池子", loc="left", fontsize=12)
fig.tight_layout(); fig.savefig(OUT / "r44_gap_waterfall.png", dpi=120); plt.close(fig)
print("DONE")
