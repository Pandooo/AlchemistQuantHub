"""第五十一轮作图: 等权与朴素对照的累计超额、各策略累计超额与回撤 (均扣指数内部调仓费)。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r51b_plot.py"""
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
import pandas as pd

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = Path(__file__).resolve().parent.parent / "live" / "rounds" / "r51" / "results"
C = pd.read_csv(R / "ew_controls_monthly.csv", index_col=0, parse_dates=True)
S = pd.read_csv(R / "strategy_monthly_excess.csv", index_col=0, parse_dates=True)
fmt = matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}")

fig = plt.figure(figsize=(13, 14)); gs = fig.add_gridspec(3, 1, height_ratios=[1, 1.15, 0.9], hspace=0.32)
ax = fig.add_subplot(gs[0])
for c, col, ls, lab in (("六风格等权 毛", "#9aa6b5", "--", "六风格等权 · 不扣指数内部调仓费 (此前口径)"), ("六风格等权 净", "#2f3b4c", "-", "六风格等权 · 扣费"),
                        ("教科书六风格", "#eda100", "-", "朴素 · 教科书方向六风格 (小市值/低贝塔/动量/低残差波动/高账面市值比/高盈利收益率)"),
                        ("朴素 20 条", "#b04a8a", "-", "朴素 · Barra 十因子两端 20 条 (不带方向)")):
    ax.plot(C.index, np.exp(C[c].cumsum()), color=col, ls=ls, lw=1.7, label=lab)
ax.set_yscale("log"); ax.yaxis.set_major_formatter(fmt); ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
ax.set_yticks([0.8, 1.0, 1.2, 1.4, 1.6, 1.8]); ax.axhline(1, color="#999", lw=0.8); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left")
ax.set_title("六风格等权与朴素对照: 相对中证全指全收益的累计超额 (同一引擎, 对数坐标)", loc="left", fontsize=11)
ax = fig.add_subplot(gs[1])
SC = {"六风格等权": ("#2f3b4c", "-", 2.2), "跟踪 12 个月 · 满仓": ("#eb6834", "-", 1.3), "跟踪 12 个月 · 按波动收倾斜": ("#2a78d6", "-", 1.8),
      "跟踪 3 个月 · 满仓": ("#d9a3e8", "-", 1.2), "跟踪 3 个月 · 按波动收倾斜": ("#8a5cd6", "-", 1.6), "反风格价差倾斜": ("#3aa37a", "-", 1.6)}
for c, (col, ls, lw) in SC.items():
    ax.plot(S.index, np.exp(S[c].cumsum()), color=col, ls=ls, lw=lw, label=c)
ax.set_yscale("log"); ax.yaxis.set_major_formatter(fmt); ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
ax.set_yticks([0.8, 1.0, 1.2, 1.4, 1.6, 2.0, 2.4]); ax.axhline(1, color="#999", lw=0.8); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left", ncol=2)
ax.set_title("各策略单独: 累计超额 (扣指数内部调仓费 + 配置换手费, 对数坐标)", loc="left", fontsize=11)
ax = fig.add_subplot(gs[2])
for c, (col, ls, lw) in SC.items():
    nav = S[c].cumsum(); ax.plot(S.index, (nav - nav.cummax()) * 100, color=col, ls=ls, lw=lw)
ax.grid(alpha=0.25); ax.set_ylabel("对数超额, 个点"); ax.set_title("各策略单独: 超额回撤", loc="left", fontsize=11)
fig.savefig(R / "r51_strategies.png", dpi=150, bbox_inches="tight"); print(R / "r51_strategies.png")
