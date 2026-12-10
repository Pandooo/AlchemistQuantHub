"""第四十七轮作图: 轮动对六风格等权的累计对数超额; 滚动排名预测力; 截面法主导风格时间线。
用法 (项目根目录): .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r47b_plot.py"""
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Patch

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = Path(__file__).resolve().parent.parent / "live" / "rounds" / "r47" / "results"
NET = pd.read_csv(R / "rotation_monthly_net.csv", index_col=0, parse_dates=True)
EW = pd.read_csv(R / "ew_monthly_net.csv", index_col=0, parse_dates=True).iloc[:, 0]
IC = pd.read_csv(R / "rank_ic_monthly.csv", index_col=0, parse_dates=True)
COL = {"低波红利": "#2a78d6", "小微": "#eb6834", "价值": "#1baf7a", "成长": "#eda100", "国家": "#8a5cd6", "大市值": "#5b6b7f"}

fig = plt.figure(figsize=(13, 11)); gs = fig.add_gridspec(3, 1, height_ratios=[2.0, 1.4, 1.0], hspace=0.42)
ax = fig.add_subplot(gs[0])
LINES = [("联合·156·持有第1", "截面法 (联合回归) 持有主导风格", "#c2410c", 2.2), ("单独·156·持有第1", "截面法 (单独回归) 持有主导风格", "#1d4ed8", 2.2),
         ("联合·156·倾斜", "截面法 (联合) 按名次倾斜", "#c2410c", 1.0), ("旧·单风格解释度法·中证全指全收益", "旧定法: 单风格解释度 (内部)", "#6b7280", 1.2),
         ("旧·线性贡献法·中证全指全收益", "旧定法: 线性贡献 (第三十九轮)", "#9ca3af", 1.2)]
for c, lab, col, lw in LINES:
    x = (np.log1p(NET[c].dropna()) - np.log1p(EW.reindex(NET[c].dropna().index))).cumsum() * 100
    ax.plot(x.index, x, color=col, lw=lw, ls="--" if "倾斜" in c else "-", label=lab)
ax.axhline(0, color="#999", lw=0.8); ax.axvline(pd.Timestamp("2021-01-01"), color="#ccc", lw=0.8, ls=":")
ax.set_ylabel("累计对数超额 (个点)"); ax.legend(fontsize=9, frameon=False, ncol=2, loc="lower left")
ax.set_title("轮动 对 六风格等权 的累计超额 (扣切换费; 信号 2013-01 至 2026-09): 没有一条稳定向上", fontsize=11, loc="left")
ax.spines[["top", "right"]].set_visible(False)

ax2 = fig.add_subplot(gs[1])
roll = lambda s: s.rolling(36, min_periods=24).mean()  # noqa: E731
# rank_ic_monthly 里「写法·窗口」列是对指数超额的秩相关 (可交易口径); 「写法·全历史」列是对截面收益的, 不画
for c, lab, col in [("联合·156", "联合 156 周", "#c2410c"), ("单独·156", "单独 156 周", "#1d4ed8")]:
    ax2.plot(IC.index, roll(IC[c]), color=col, lw=1.8, label=lab)
ax2.axhline(0, color="#999", lw=0.8)
ax2.set_title("排名预测力: 过去 t 与下一期风格指数超额的截面秩相关, 36 个月滚动均值 (全期 0.04 / 0.06, t 1.07 / 1.19)", fontsize=10.5, loc="left")
ax2.legend(fontsize=9, frameon=False); ax2.spines[["top", "right"]].set_visible(False)

ax3 = fig.add_subplot(gs[2])
for j, (m, lab) in enumerate([("联合", "联合回归"), ("单独", "单独回归")]):
    T = pd.read_csv(R / f"xs_t_{m}_156.csv", index_col=0, parse_dates=True)
    dom = T.idxmax(axis=1); idx = dom.index; nxt = list(idx[1:]) + [idx[-1] + pd.offsets.MonthEnd(1)]
    for a, b, v in zip(idx, nxt, dom):
        ax3.barh(1 - j, (b - a).days, left=a, height=0.7, color=COL[v])
    ax3.text(idx[0] - pd.Timedelta(days=25), 1 - j, lab, ha="right", va="center", fontsize=9.5)
ax3.set_yticks([]); ax3.spines[["left", "top", "right"]].set_visible(False)
ax3.legend(handles=[Patch(color=v, label=k) for k, v in COL.items()], ncol=6, loc="upper center", bbox_to_anchor=(0.5, 1.32), frameon=False, fontsize=9)
ax3.set_title("截面法主导风格 (156 周)", fontsize=10.5, loc="left", pad=22)
fig.savefig(R / "r47_predict.png", dpi=150, bbox_inches="tight"); print(R / "r47_predict.png")
