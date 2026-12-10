"""第五十三轮作图: 累计超额与回撤、各风格的收力度路径、诊断 (固定风格对与随机风格对上收力度的增量)。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r53b_plot.py"""
import json
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
import pandas as pd

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = Path(__file__).resolve().parent.parent / "live" / "rounds" / "r53" / "results"
X = pd.read_csv(R / "monthly_excess.csv", index_col=0, parse_dates=True)
LAM = pd.read_csv(R / "lambda.csv", index_col=0, parse_dates=True)
PAIRS = pd.read_csv(R / "diag_fixed_pairs.csv"); RAND = pd.read_csv(R / "diag_random_pairs.csv")
SUMM = json.loads((R / "r53_summary.json").read_text(encoding="utf-8"))
ref = SUMM["诊断·跟踪12个月参照"]["跟踪 12 个月 (指数层面计费)"]["收力度−固定 年化%"]
COLS = {"六风格等权": ("#2f3b4c", "-", 2.0), "一·逐风格收": ("#3aa37a", "-", 1.8), "一·逐风格收 固定权重": ("#3aa37a", ":", 1.2),
        "二·整体收主动风险": ("#8a5cd6", "-", 1.8), "二·整体收 固定比例": ("#8a5cd6", ":", 1.2), "跟踪12个月·按波动收倾斜 (第五十二轮)": ("#2a78d6", "-", 1.4)}

fig = plt.figure(figsize=(13, 17)); gs = fig.add_gridspec(4, 2, height_ratios=[1.1, 0.8, 0.8, 0.9], hspace=0.42, wspace=0.2)
ax = fig.add_subplot(gs[0, :])
for c, (col, ls, lw) in COLS.items():
    ax.plot(X.index, np.exp(X[c].cumsum()), color=col, ls=ls, lw=lw, label=c)
ax.set_yscale("log"); ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}"))
ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter()); ax.set_yticks([1.0, 1.2, 1.4, 1.6, 2.0, 2.4]); ax.axhline(1, color="#999", lw=0.8)
ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left", ncol=2)
ax.set_title("相对中证全指全收益的累计超额 (个股层面合并计费; 虚线 = 同平均权重的固定组合; 对数坐标)", loc="left", fontsize=11)
ax = fig.add_subplot(gs[1, :])
for c, (col, ls, lw) in COLS.items():
    nav = X[c].cumsum(); ax.plot(X.index, (nav - nav.cummax()) * 100, color=col, ls=ls, lw=lw)
ax.grid(alpha=0.25); ax.set_ylabel("对数超额, 个点"); ax.set_title("超额回撤", loc="left", fontsize=11)
ax = fig.add_subplot(gs[2, :])
pal = ["#d6452a", "#eda100", "#3aa37a", "#2a78d6", "#8a5cd6", "#5b6b7f"]
for c, col in zip([c for c in LAM.columns if c != "λ 整体"], pal):
    ax.step(LAM.index, LAM[c], where="post", color=col, lw=1.0, alpha=0.85, label=c.replace("λ ", ""))
ax.step(LAM.index, LAM["λ 整体"], where="post", color="#111", lw=1.8, label="整体 (方案二)")
ax.set_ylim(0, 1.08); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=8.5, loc="lower left", ncol=7)
ax.set_title("收力度路径: 各风格按自身超额波动 (方案一) 与等权的整体跟踪波动 (方案二)", loc="left", fontsize=11)
ax = fig.add_subplot(gs[3, 0])
P = PAIRS.sort_values("收力度−固定 年化%")
ax.barh(P["风格对"], P["收力度−固定 年化%"], color=["#2a78d6" if t >= 2 else "#9aa6b5" for t in P["t"]])
ax.axvline(ref, color="#d6452a", ls="--", lw=1.2); ax.axvline(0, color="#999", lw=0.8); ax.grid(alpha=0.25, axis="x"); ax.tick_params(axis="y", labelsize=8.5)
ax.set_title(f"诊断 a · 15 种固定风格对: 收力度 - 固定 (个点/年; 蓝 = t≥2; 红虚线 = 跟踪 12 个月 {ref:.1f})", loc="left", fontsize=9.5)
ax = fig.add_subplot(gs[3, 1])
ax.hist(RAND["收力度−固定 年化%"], bins=40, color="#9aa6b5"); ax.axvline(ref, color="#d6452a", ls="--", lw=1.4, label=f"跟踪 12 个月 {ref:.1f}")
ax.axvline(0, color="#111", lw=0.8); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9)
ax.set_title("诊断 b · 每月随机抽 2 个风格 × 1,000: 收力度 - 固定 (个点/年)", loc="left", fontsize=9.5)
fig.savefig(R / "r53_vol_only.png", dpi=150, bbox_inches="tight"); print(R / "r53_vol_only.png")
