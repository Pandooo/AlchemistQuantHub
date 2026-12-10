"""第五十轮之二作图与补充描述: 累计超额、超额回撤、各变体回撤对照、多策略合成的有效系数; T3 后段回撤发生在何时 (描述, 不入判定)。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r50b_plot.py"""
import json
import sys
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_lib as EV  # noqa: E402

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = HERE.parent / "live" / "rounds" / "r50" / "results"
X = pd.read_csv(R / "monthly_excess.csv", index_col=0, parse_dates=True)
LAM = pd.read_csv(R / "lambda.csv", index_col=0, parse_dates=True)
RES = pd.read_csv(R / "risk_response_results.csv")


def ddser(s):
    c = s.cumsum(); return (c - c.cummax()) * 100


# 补充描述: 后段最大回撤的起止 (T3 各变体与固定组合)
info = {}
for c in X.columns:
    s = X[c][X.index >= EV.H2]; d = ddser(s); end = d.idxmin(); start = s.cumsum().loc[:end].idxmax()
    info[c] = {"后段最大回撤%": float(d.min()), "峰": str(start.date()), "谷": str(end.date())}
(R / "r50_desc.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
for k, v in info.items():
    print(f"{k:32s} {v}")

COLS = {"六风格等权": ("#5b6b7f", "-", "六风格等权"), "T12 · 1·波动 63 日 (第四十九轮)": ("#2a78d6", "-", "跟踪 12 个月 + 按波动收倾斜 (第四十九轮)"),
        "5·多策略合成": ("#d6452a", "-", "多策略合成"), "5·多策略合成 固定系数": ("#eda100", "--", "多策略合成 · 固定系数 (同平均力度)")}
fig = plt.figure(figsize=(13, 15)); gs = fig.add_gridspec(4, 1, height_ratios=[1.25, 0.9, 0.95, 0.8], hspace=0.38)
ax = fig.add_subplot(gs[0])
for c, (col, ls, lab) in COLS.items():
    ax.plot(X.index, np.exp(X[c].cumsum()), color=col, ls=ls, lw=2.0 if c == "5·多策略合成" else 1.5, label=lab)
ax.set_yscale("log"); ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}"))
ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter()); ax.set_yticks([1.0, 1.2, 1.4, 1.6, 2.0, 2.4]); ax.axhline(1, color="#999", lw=0.8)
ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left")
ax.set_title("相对中证全指全收益的累计超额 (信号 2013-01 起, 扣换仓费; 对数坐标)", loc="left", fontsize=11)
ax = fig.add_subplot(gs[1])
for c, (col, ls, _) in COLS.items():
    ax.plot(X.index, ddser(X[c]), color=col, ls=ls, lw=1.6)
ax.grid(alpha=0.25); ax.set_ylabel("对数超额, 个点")
ax.set_title("超额回撤: 多策略合成 -8.5 (固定系数 -12.1), 第四十九轮规则 -9.8, 六风格等权 -5.7", loc="left", fontsize=11)
ax = fig.add_subplot(gs[2])
names = ["1·波动 21 日", "1·波动 63 日 (第四十九轮)", "1·波动 126 日", "2·下行波动", "3·条件波动目标 (80% 分位)", "4·指数加权波动"]
short = ["波动 21 日", "波动 63 日", "波动 126 日", "下行波动", "条件波动目标", "指数加权波动"]
xs = np.arange(len(names)); wd = 0.2
for j, (key, col) in enumerate((("T3", "#8a5cd6"), ("T12", "#2a78d6"))):
    sub = RES[RES["跟踪"] == key].set_index("规则").loc[names]
    ax.bar(xs + (j - 0.5) * 2 * wd - wd / 2, sub["规则·最大回撤%"], wd, color=col, label=f"跟踪 {key[1:]} 个月 · 规则")
    ax.bar(xs + (j - 0.5) * 2 * wd + wd / 2, sub["固定·最大回撤%"], wd, color=col, alpha=0.35, label=f"跟踪 {key[1:]} 个月 · 固定力度")
    for xi, ok in zip(xs, sub["成立"]):
        ax.text(xi + (j - 0.5) * 2 * wd, 0.6, "过" if ok else "否", ha="center", fontsize=10, color=col)
ax.set_xticks(xs); ax.set_xticklabels(short); ax.set_ylim(-26, 2.5); ax.grid(alpha=0.25, axis="y"); ax.legend(frameon=False, fontsize=8, ncol=4, loc="lower left")
ax.set_ylabel("最大回撤, 个点"); ax.set_title("六种应对口径的最大回撤 (深色 = 规则, 浅色 = 同平均力度的固定倾斜; 过 / 否 = 四条判据是否全过)", loc="left", fontsize=11)
ax = fig.add_subplot(gs[3])
E = LAM[["5·有效系数 T3", "5·有效系数 T12", "5·有效系数 价差"]]
ax.stackplot(E.index, E.T.values, colors=["#8a5cd6", "#2a78d6", "#3aa37a"], alpha=0.8, step="post",
             labels=["跟踪 3 个月", "跟踪 12 个月", "反风格价差"])
ax.set_ylim(0, 1.25); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left", ncol=3)
ax.set_title("多策略合成的有效力度 (三个倾斜各按风险缩放后叠加, 总和 ≤ 1; 0 = 完全回到等权)", loc="left", fontsize=11)
fig.savefig(R / "r50_risk_response.png", dpi=150, bbox_inches="tight"); print(R / "r50_risk_response.png")
