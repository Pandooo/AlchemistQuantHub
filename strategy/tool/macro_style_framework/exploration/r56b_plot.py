"""第五十六轮作图: 8 种构造的收力度增量累计时序、各构造的增量与 t、三个因素的主效应。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r56b_plot.py"""
import pickle
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = Path(__file__).resolve().parent.parent / "live" / "rounds" / "r56" / "results"
RES = pd.read_csv(R / "construction_grid.csv"); EFF = pd.read_csv(R / "factor_effects.csv", index_col=0); S = pickle.load(open(R / "series.pkl", "rb"))
MAIN = "有下限 · 前10% · 平方根市值"; DOM = "无下限 · 前100只 · 等权"
pal = {MAIN: "#d6452a", DOM: "#8a5cd6", "有下限 · 前10% · 等权": "#eda100", "有下限 · 前100只 · 平方根市值": "#2a78d6", "无下限 · 前10% · 平方根市值": "#3aa37a"}

fig = plt.figure(figsize=(13, 14)); gs = fig.add_gridspec(3, 2, height_ratios=[1.1, 0.9, 0.8], hspace=0.38, wspace=0.3)
ax = fig.add_subplot(gs[0, :])
for k, v in S.items():
    c = v["收力度−固定"].cumsum() * 100
    lab = {MAIN: "主线: 有下限 · 前10% · 平方根市值", DOM: "≈ 全市场域: 无下限 · 前100只 · 等权"}.get(k, k)
    if k in pal:
        ax.plot(c.index, c, color=pal[k], lw=2.4 if k == MAIN else 1.5, label=lab + ("  (只改一项)" if k not in (MAIN, DOM) else ""))
    else:
        ax.plot(c.index, c, color="#b8c0cc", lw=0.9, label=k)
ax.axhline(0, color="#999", lw=0.8); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=8.5, loc="upper left", ncol=2); ax.set_ylabel("累计, 个点")
ax.set_title("按波动收倾斜相对同平均力度固定的累计增量: 8 种风格组合构造", loc="left", fontsize=11)
ax = fig.add_subplot(gs[1, :]); d = RES.iloc[::-1]
ax.barh(d["域"], d["收力度−固定 年化%"], color=[pal.get(k, "#9aa6b5") for k in d["域"]])
for i, (v, t) in enumerate(zip(d["收力度−固定 年化%"], d["收力度−固定 t"])):
    ax.text(v + (0.03 if v >= 0 else -0.03), i, f"t {t:.2f}", va="center", ha="left" if v >= 0 else "right", fontsize=8.5)
ax.axvline(0, color="#999", lw=0.8); ax.grid(alpha=0.25, axis="x"); ax.set_xlim(-0.8, 2.0); ax.set_xlabel("每年, 个点")
ax.set_title("各构造的收力度增量: 只有主线这一种显著; 任改一项都掉到 t < 1.2", loc="left", fontsize=11)
for j, m in enumerate(("收力度−固定 年化%", "崩盘频率 高组%")):
    ax = fig.add_subplot(gs[2, j]); e = EFF[m]
    ax.barh([i.replace("主效应 · ", "").replace("交互 · ", "交互: ").replace("−", "-") for i in e.index[::-1]], e.values[::-1], color=["#5b6b7f" if "交互" in i else "#2a78d6" for i in e.index[::-1]])
    ax.axvline(0, color="#999", lw=0.8); ax.grid(alpha=0.25, axis="x"); ax.tick_params(axis="y", labelsize=8.5)
    ax.set_title(f"因素效应 · {m.replace('%', '').replace('−', '-')} (8 种构造的平均差)", loc="left", fontsize=10)
    if j == 1:
        ax.set_yticklabels([])
fig.savefig(R / "r56_construction_decomp.png", dpi=150, bbox_inches="tight"); print(R / "r56_construction_decomp.png")
