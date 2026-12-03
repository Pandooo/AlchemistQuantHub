"""第五十四轮作图: 倾斜月收益与两类崩盘、熊市里的不对称暴露、按事前变量分组的崩盘频率。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r54b_plot.py"""
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = Path(__file__).resolve().parent.parent / "live" / "rounds" / "r54" / "results"
F = pd.read_csv(R / "monthly_features.csv", index_col=0, parse_dates=True); F["崩盘月"] = F["崩盘月"].astype(bool)
bear = F["市场过去12月%"] < 0; lvd = F["持有"].str.contains("低波红利")
typeA = F["崩盘月"] & (F["λ"] >= 0.8); typeB = F["崩盘月"] & (F["λ"] < 0.8)
y = F["次月倾斜收益%"]

fig = plt.figure(figsize=(13, 15)); gs = fig.add_gridspec(3, 2, height_ratios=[1.1, 1.0, 0.9], hspace=0.38, wspace=0.22)
ax = fig.add_subplot(gs[0, :])
col = np.where(typeA, "#d6452a", np.where(typeB, "#eda100", "#b8c0cc"))
ax.bar(F.index, y, width=25, color=col)
in_bear = False
for t, b in bear.items():
    if b and not in_bear:
        st = t; in_bear = True
    if not b and in_bear:
        ax.axvspan(st, t, color="#5b6b7f", alpha=0.08); in_bear = False
if in_bear:
    ax.axvspan(st, F.index[-1], color="#5b6b7f", alpha=0.08)
ax2 = ax.twinx(); ax2.plot(F.index, y.cumsum(), color="#2f3b4c", lw=1.4); ax2.set_ylabel("累计, 个点")
ax.axhline(0, color="#999", lw=0.8); ax.set_ylabel("倾斜月收益, 个点"); ax.grid(alpha=0.2)
from matplotlib.patches import Patch  # noqa: E402
ax.legend(handles=[Patch(color="#d6452a", label="甲类崩盘: 熊市反弹 (收力度没管住, λ≥0.8)"), Patch(color="#eda100", label="乙类崩盘: 高位换挡 (波动已升高, λ<0.8)"),
                   Patch(color="#5b6b7f", alpha=0.25, label="熊市 (中证全指过去 12 个月为负)")], frameon=False, fontsize=9, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3)
ax.set_title("风格动量倾斜 (过去 12 个月最强 2 个 - 等权, 满仓) 的月收益与累计 (黑线); 信号 2011-01 起", loc="left", fontsize=11, pad=28)
for j, (nm, m, c) in enumerate((("熊市且持有低波红利 (54 个月)", bear & lvd, "#d6452a"), ("其余月份 (135 个月)", ~(bear & lvd), "#5b6b7f"))):
    ax = fig.add_subplot(gs[1, j]); x, yy = F.loc[m, "次月市场收益%"].to_numpy(), y[m].to_numpy()
    ax.scatter(x, yy, s=14, color=c, alpha=0.7)
    X = np.c_[np.ones(len(x)), x * (x > 0), x * (x <= 0)]; b = np.linalg.lstsq(X, yy, rcond=None)[0]
    xs = np.linspace(x.min(), 0, 20); ax.plot(xs, b[0] + b[2] * xs, color="#111", lw=1.4)
    xs = np.linspace(0, x.max(), 20); ax.plot(xs, b[0] + b[1] * xs, color="#111", lw=1.4)
    ax.axhline(0, color="#999", lw=0.8); ax.axvline(0, color="#999", lw=0.8); ax.grid(alpha=0.25)
    ax.set_xlabel("持有月中证全指收益, %"); ax.set_ylabel("倾斜月收益, 个点")
    ax.set_title(f"{nm}: 市场涨时斜率 {b[1]:+.2f} / 跌时 {b[2]:+.2f}", loc="left", fontsize=10)
for j, v in enumerate(("倾斜63日波动%", "市场过去12月%")):
    ax = fig.add_subplot(gs[2, j]); g = pd.qcut(F[v].rank(method="first"), 5, labels=["最低", "2", "3", "4", "最高"])
    fr = F.groupby(g, observed=True)["崩盘月"].mean() * 100; mu = F.groupby(g, observed=True)["次月倾斜收益%"].mean()
    ax.bar(range(5), fr, color="#d6452a", alpha=0.75, label="崩盘频率 %")
    for i, (a_, b_) in enumerate(zip(fr, mu)):
        ax.text(i, a_ + 0.6, f"月均 {b_:+.2f}", ha="center", fontsize=8.5)
    ax.axhline(F["崩盘月"].mean() * 100, color="#111", ls="--", lw=1, label="全样本 10%")
    ax.set_xticks(range(5)); ax.set_xticklabels([f"{x}" for x in fr.index]); ax.set_ylim(0, 32); ax.grid(alpha=0.25, axis="y"); ax.legend(frameon=False, fontsize=8.5, loc="upper left")
    ax.set_title(f"按信号日「{v.replace('%', '')}」五分组: 次月崩盘频率", loc="left", fontsize=10)
fig.savefig(R / "r54_momentum_crash.png", dpi=150, bbox_inches="tight"); print(R / "r54_momentum_crash.png")
