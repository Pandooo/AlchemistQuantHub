"""第五十七轮作图: 持有类别在高波动 / 其余月份的次月倾斜差 (26 个样本)、合并时序、按市场次月涨跌拆开、条件收仓的累计增量。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r57b_plot.py"""
import pickle
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = Path(__file__).resolve().parent.parent / "live" / "rounds" / "r57" / "results"
PAN = pd.read_parquet(R / "panel.parquet"); SUP = pickle.load(open(R / "supplement_series.pkl", "rb")); H = SUP["H"]
CR = pickle.load(open(R / "conditional_rule_series.pkl", "rb"))
PAN["持有"] = np.where(PAN["进攻风格个数"] == 0, "只持防守", "含进攻")
DEF, OFF = "#d6452a", "#2a78d6"

fig = plt.figure(figsize=(13, 19)); gs = fig.add_gridspec(4, 2, height_ratios=[1.15, 1.0, 0.8, 0.9], hspace=0.45, wspace=0.28)
# 1 合并时序: 高波动月次月倾斜累计 (按持有类别; 各样本同月平均, 当月无该类则记 0)
ax = fig.add_subplot(gs[0, :]); TS = SUP["TS_hold"].fillna(0)
for c, col in (("只持防守", DEF), ("含进攻", OFF)):
    ax.plot(TS.index, TS[c].cumsum(), color=col, lw=2, label=f"高波动月 · {c}")
lo = PAN[~PAN["高波动"]].groupby(["信号日", "持有"])["次月倾斜%"].mean().unstack().fillna(0)
for c, col in (("只持防守", DEF), ("含进攻", OFF)):
    ax.plot(lo.index, lo[c].cumsum(), color=col, lw=1, ls="--", alpha=0.7, label=f"其余月 · {c}")
ax.axhline(0, color="#999", lw=0.8); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left", ncol=2); ax.set_ylabel("次月倾斜收益累计, 个点")
ax.set_title("风格动量倾斜的次月收益累计 (26 个样本同月平均): 波动大时只持防守风格的月份累计亏, 含进攻的累计赚; 波动不大时差别小得多", loc="left", fontsize=11)
# 2 26 个样本: 只持防守 减 含进攻 (高波动月 vs 其余月)
ax = fig.add_subplot(gs[1, 0])
def diff(m):
    g = PAN[PAN["高波动"] == m].groupby(["样本", "持有"])["次月倾斜%"].mean().unstack(); return g["只持防守"] - g["含进攻"]
dh, dl = diff(True), diff(False); order = dh.sort_values().index
lab = [s.replace("构造 · ", "构造: ") for s in order]; y = np.arange(len(order))
ax.barh(y + 0.2, dh[order], 0.4, color=DEF, label="高波动月"); ax.barh(y - 0.2, dl[order], 0.4, color="#9aa6b5", label="其余月")
ax.set_yticks(y); ax.set_yticklabels(lab, fontsize=7.5); ax.axvline(0, color="#999", lw=0.8); ax.grid(alpha=0.25, axis="x"); ax.legend(frameon=False, fontsize=8.5, loc="lower right")
ax.set_xlabel("只持防守 减 含进攻, 次月倾斜 个点"); ax.set_title("各样本: 高波动月 25 / 26 为负", loc="left", fontsize=10.5)
# 3 按市场次月涨跌拆开
ax = fig.add_subplot(gs[1, 1]); M = H.groupby(["持有", "市场"])["次月倾斜%"].mean().unstack()[["市场次月涨", "市场次月跌"]]
x = np.arange(2)
for i, (c, col) in enumerate((("只持防守", DEF), ("含进攻", OFF))):
    b = ax.bar(x + (i - 0.5) * 0.36, M.loc[c], 0.36, color=col, label=c)
    for xx, v in zip(x + (i - 0.5) * 0.36, M.loc[c]):
        ax.text(xx, v + (0.05 if v >= 0 else -0.05), f"{v:+.2f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=9)
ax.set_xticks(x); ax.set_xticklabels(["市场次月涨", "市场次月跌"]); ax.axhline(0, color="#999", lw=0.8); ax.grid(alpha=0.25, axis="y"); ax.legend(frameon=False, fontsize=9)
ax.set_ylim(-1.9, 1.5); ax.set_ylabel("高波动月 次月倾斜, 个点"); ax.set_title("机制: 只持防守 = 反着押市场, 涨时亏得多、跌时赚得少", loc="left", fontsize=10.5)
# 4 按年: 高波动月次月倾斜 (所有样本月份合并平均)
ax = fig.add_subplot(gs[2, :]); yr = H.assign(年=H["信号日"].dt.year).groupby(["年", "持有"])["次月倾斜%"].agg(["mean", "size"]).unstack()
yrs = yr.index.to_numpy(); xx = np.arange(len(yrs))
for i, (c, col) in enumerate((("只持防守", DEF), ("含进攻", OFF))):
    ax.bar(xx + (i - 0.5) * 0.38, yr[("mean", c)].fillna(0), 0.38, color=col, label=c)
for j, n in enumerate(yr[("size", "只持防守")].fillna(0).astype(int)):
    ax.text(xx[j] - 0.19, -2.9, str(n), ha="center", fontsize=8, color=DEF)
ax.set_xticks(xx); ax.set_xticklabels(yrs); ax.axhline(0, color="#999", lw=0.8); ax.grid(alpha=0.25, axis="y"); ax.legend(frameon=False, fontsize=9, loc="upper right"); ax.set_ylim(-5, 3)
ax.set_ylabel("高波动月 次月倾斜, 个点"); ax.set_xlabel("柱下红字 = 当年高波动且只持防守的「样本 × 月」数", fontsize=9, color=DEF)
ax.set_title("按年: 只持防守的亏损集中在 2014–15、2019、2021 等大反弹段; 只持防守最多的 2017、2018、2024 并不吃亏", loc="left", fontsize=10.5)
# 5 条件收仓: 18 域平均累计增量
ax = fig.add_subplot(gs[3, :]); DOMS = [k for k in CR if not k.startswith("构造")]
for key, col, lb in (("条件收−固定", DEF, "只在只持防守时按波动收 (18 域平均)"), ("原规则−固定", "#5b6b7f", "原规则: 波动大就收 (18 域平均)")):
    s = pd.DataFrame({k: CR[k][key] for k in DOMS}).mean(axis=1).dropna(); ax.plot(s.index, s.cumsum() * 100, color=col, lw=2, label=lb)
m = CR["构造 · 有下限 · 前10% · 平方根市值"]
ax.plot(m.index, m["条件收−固定"].cumsum() * 100, color=DEF, lw=1, ls="--", label="主线 · 只在只持防守时收"); ax.plot(m.index, m["原规则−固定"].cumsum() * 100, color="#5b6b7f", lw=1, ls="--", label="主线 · 原规则")
ax.axhline(0, color="#999", lw=0.8); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left", ncol=2); ax.set_ylabel("相对同平均力度固定倾斜的累计增量, 个点")
ax.set_title("描述性 (不采纳): 只在只持防守时收, 18 域全部为正、平均每年 +0.5; 主线上反而不如原规则", loc="left", fontsize=11)
fig.savefig(R / "r57_unified_dimension.png", dpi=150, bbox_inches="tight"); print(R / "r57_unified_dimension.png")
