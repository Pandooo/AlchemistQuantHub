"""第四十六轮作图: 各判定方法的逐月主导风格 + 风格指数成分占全 A 流通市值 + 与中证全指的 156 周相关。
用法 (项目根目录): .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r46b_plot.py"""
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patches import Patch

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = Path(__file__).resolve().parent.parent / "live" / "rounds" / "r46" / "results"
COL = {"低波红利": "#2a78d6", "小微": "#eb6834", "价值": "#1baf7a", "成长": "#eda100", "国家": "#8a5cd6", "大市值": "#5b6b7f"}
D = pd.read_csv(R / "dominant_by_method.csv", index_col=0, parse_dates=True)
ROWS = [("单风格解释度法·中证全指全收益", "现行: 对中证全指, 单风格解释度 (内部定法)"),
        ("线性贡献法·中证全指全收益", "现行: 对中证全指, 线性贡献 (我方第三十九轮)"),
        ("单风格解释度法·全A可投等权", "只把目标换成全 A 等权"),
        ("截面法(风格收益t最大)", "截面法: 六风格联合回归, 风格收益 t 最大"),
        ("截面法·单风格回归(补充)", "截面法: 各风格单独回归 (补充)")]
EX = pd.read_csv(R / "size_exposure_monthly.csv", parse_dates=["月末"])
CR = pd.read_csv(R / "corr_with_target_monthly.csv", parse_dates=["月末"])

fig = plt.figure(figsize=(13, 10.5)); gs = fig.add_gridspec(3, 2, height_ratios=[2.2, 1.3, 1.3], hspace=0.45, wspace=0.18)
ax = fig.add_subplot(gs[0, :])
idx = D.index; nxt = list(idx[1:]) + [idx[-1] + pd.offsets.MonthEnd(1)]
for j, (c, lab) in enumerate(ROWS):
    y = len(ROWS) - 1 - j
    for a, b, v in zip(idx, nxt, D[c]):
        ax.barh(y, (b - a).days, left=a, height=0.72, color=COL[v], edgecolor="none")
    ax.text(idx[0] - pd.Timedelta(days=30), y, lab, ha="right", va="center", fontsize=9.5)
ax.set_yticks([]); ax.set_xlim(idx[0], nxt[-1]); ax.spines[["left", "top", "right"]].set_visible(False)
ax.legend(handles=[Patch(color=v, label=k) for k, v in COL.items()], ncol=6, loc="upper center", bbox_to_anchor=(0.5, 1.13), frameon=False, fontsize=9.5)
ax.set_title("逐月主导风格 (156 周窗口): 前两行目标是按市值加权的中证全指, 判出来的就是「最像中证全指」的风格", fontsize=11, loc="left", pad=30)

ax2 = fig.add_subplot(gs[1, 0])
m = EX.groupby("风格")["成分市值占全A"].mean().reindex(list(COL)) * 100
ax2.bar(m.index, m.values, color=[COL[k] for k in m.index], width=0.6)
for i, v in enumerate(m.values):
    ax2.text(i, v + 1, f"{v:.0f}%", ha="center", fontsize=9)
ax2.set_title("风格指数成分占全 A 可投流通市值 (全期均值)", fontsize=10.5, loc="left"); ax2.set_ylim(0, 70)
ax2.spines[["top", "right"]].set_visible(False)

ax3 = fig.add_subplot(gs[1, 1])
c = CR[CR["目标"] == "中证全指全收益"].set_index("月末")
for k in COL:
    ax3.plot(c.index, c[k], color=COL[k], lw=1.6, label=k)
ax3.set_title("与中证全指周收益的 156 周相关", fontsize=10.5, loc="left"); ax3.spines[["top", "right"]].set_visible(False)

ax4 = fig.add_subplot(gs[2, :])
t = pd.read_csv(R / "xs_factor_t_monthly.csv", index_col=0, parse_dates=True)
for k in COL:
    ax4.plot(t.index, t[f"{k}·单独"], color=COL[k], lw=1.6, label=k)
ax4.axhline(0, color="#999", lw=0.8); ax4.axhline(2, color="#bbb", lw=0.6, ls="--")
ax4.set_title("截面法 (各风格单独回归): 过去 156 周风格收益的 t 值 —— 大市值全期都不是正向最大", fontsize=10.5, loc="left")
ax4.spines[["top", "right"]].set_visible(False)
fig.savefig(R / "r46_big_dominance.png", dpi=150, bbox_inches="tight")
print(R / "r46_big_dominance.png")
