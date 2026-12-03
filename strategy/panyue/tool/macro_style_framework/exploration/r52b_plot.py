"""第五十二轮作图: 累计超额、对等权的超额拆成「跟踪选择」与「力度时点」、力度与持有风格、参数剖面。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r52b_plot.py"""
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
import pandas as pd

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = Path(__file__).resolve().parent.parent / "live" / "rounds" / "r52" / "results"
X = pd.read_csv(R / "monthly_excess.csv", index_col=0, parse_dates=True)
LP = pd.read_csv(R / "lambda_path.csv", index_col=0, parse_dates=True)
G = pd.read_csv(R / "param_grid.csv")
EP = pd.read_csv(R / "drawdown_episodes.csv")
fix = [c for c in X.columns if "固定力度" in c][0]
ew, rule, full = X["六风格等权"], X["跟踪12个月·按波动收倾斜"], X["跟踪12个月·满仓"]

fig = plt.figure(figsize=(13, 17)); gs = fig.add_gridspec(4, 2, height_ratios=[1.1, 1.0, 0.8, 0.9], hspace=0.42, wspace=0.18)
ax = fig.add_subplot(gs[0, :])
for s, col, ls, lw, lab in ((ew, "#2f3b4c", "-", 2.0, "六风格等权"), (full, "#eb6834", "-", 1.3, "跟踪 12 个月 · 满仓"),
                            (X[fix], "#eda100", "--", 1.3, "跟踪 12 个月 · 固定力度 (同平均力度 0.79)"), (rule, "#2a78d6", "-", 2.0, "跟踪 12 个月 · 按波动收倾斜")):
    ax.plot(X.index, np.exp(s.cumsum()), color=col, ls=ls, lw=lw, label=lab)
ax.set_yscale("log"); ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}"))
ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter()); ax.set_yticks([1.0, 1.2, 1.4, 1.6, 2.0, 2.4]); ax.axhline(1, color="#999", lw=0.8)
ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left")
ax.set_title("相对中证全指全收益的累计超额 (个股层面合并计费, 扣指数内部调仓费; 对数坐标)", loc="left", fontsize=11)
ax = fig.add_subplot(gs[1, :])
sel, tim = (X[fix] - ew).cumsum() * 100, (rule - X[fix]).cumsum() * 100
ax.plot(X.index, sel, color="#eda100", lw=1.6, label="跟踪选择 (固定力度 - 等权): 每年 +1.1, t 0.55")
ax.plot(X.index, tim, color="#2a78d6", lw=1.6, label="力度时点 (按波动收倾斜 - 固定力度): 每年 +1.9, t 2.76")
ax.plot(X.index, sel + tim, color="#2f3b4c", lw=2.0, label="合计 (规则 - 等权): 每年 +3.0, t 1.67")
for _, r in EP.iterrows():
    a = pd.Timestamp(r["起 (峰值月)"]) if r["起 (峰值月)"] != "起点" else X.index[0]
    ax.axvspan(a, pd.Timestamp(r["谷"]), color="#d6452a", alpha=0.10)
ax.axhline(0, color="#999", lw=0.8); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left"); ax.set_ylabel("累计对数超额, 个点")
ax.set_title("对等权的累计超额拆分 (红色阴影 = 对等权回撤超过 5 个点的区间; 最后一段 2026-05 起尚未收复)", loc="left", fontsize=11)
ax = fig.add_subplot(gs[2, :])
ax.step(LP.index, LP["λ"], where="post", color="#2a78d6", lw=1.5, label="力度 λ")
ax.step(LP.index, LP["波动分位"], where="post", color="#9aa6b5", lw=1.0, label="信号日倾斜波动在历史中的分位")
ax.set_ylim(0, 1.08); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="lower left", ncol=2)
ax.set_title("力度与倾斜波动: 波动高于历史中位数时按比例收回; 2024 年 1 月末波动只在 53% 分位, 力度 0.95, 次月小微急跌", loc="left", fontsize=11)
for j, ver in enumerate(("满仓", "按波动收倾斜")):
    ax = fig.add_subplot(gs[3, j])
    M = G[G["版本"] == ver].pivot(index="持有风格数", columns="跟踪窗口(月)", values="对等权 年化%")
    im = ax.imshow(M.values, cmap="RdBu", vmin=-4, vmax=4, aspect="auto")
    for (r_, c_), v in np.ndenumerate(M.values):
        dd = G[(G["版本"] == ver) & (G["持有风格数"] == M.index[r_]) & (G["跟踪窗口(月)"] == M.columns[c_])]["最大回撤%"].iloc[0]
        ax.text(c_, r_, f"{v:+.1f}\n回撤 {dd:.0f}", ha="center", va="center", fontsize=8.5, color="white" if abs(v) > 2.5 else "#111", fontweight="bold" if (M.index[r_] == 2 and M.columns[c_] == 12) else None)
    ax.set_xticks(range(M.shape[1])); ax.set_xticklabels([f"{c} 个月" for c in M.columns]); ax.set_yticks(range(M.shape[0])); ax.set_yticklabels([f"持有 {i} 个" for i in M.index])
    ax.set_title(f"参数剖面 · {ver}: 对等权每年多 (个点) 与最大回撤", loc="left", fontsize=10.5)
fig.savefig(R / "r52_t12_deepdive.png", dpi=150, bbox_inches="tight"); print(R / "r52_t12_deepdive.png")
