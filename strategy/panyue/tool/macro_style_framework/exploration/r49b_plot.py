"""第四十九轮作图与补充描述: 累计超额、超额回撤、λ 时间线; 逐年超额; 各组合对六风格等权的配对差 (描述, 不入判定)。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r49b_plot.py"""
import json
import sys
from pathlib import Path

import matplotlib
import matplotlib.ticker
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_lib as EV  # noqa: E402

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = HERE.parent / "live" / "rounds" / "r49" / "results"
X = pd.read_csv(R / "monthly_excess.csv", index_col=0, parse_dates=True)
LAM = pd.read_csv(R / "lambda.csv", index_col=0, parse_dates=True)
fix = lambda key, rule: [c for c in X.columns if c.startswith(f"{key} 固定倾斜")][["A", "B"].index(rule)]  # noqa: E731

# 补充描述: 对六风格等权的配对差、逐年超额
EW = X["六风格等权"]; VS = {}
for c in X.columns:
    if c == "六风格等权":
        continue
    d = X[c] - EW
    VS[c] = {"对等权 年化%": d.mean() * 1200, "对等权 t": EV.nw_t(d.to_numpy()), "前段%": d[d.index < EV.H2].mean() * 1200, "后段%": d[d.index >= EV.H2].mean() * 1200}
VS = pd.DataFrame(VS).T; VS.to_csv(R / "vs_equal_weight.csv", encoding="utf-8-sig")
YR = (X.groupby(X.index.year).sum() * 100); YR.to_csv(R / "yearly_excess.csv", encoding="utf-8-sig")
print(VS.round(2).to_string()); print(YR.round(1).to_string())

COLS = {"六风格等权": ("#5b6b7f", "-"), "T12 跟踪 (λ=1)": ("#eb6834", "-"), fix("T12", "A"): ("#eda100", "--"), "T12 + 按波动收倾斜": ("#2a78d6", "-")}
fig = plt.figure(figsize=(13, 11)); gs = fig.add_gridspec(3, 1, height_ratios=[1.3, 1.0, 0.75], hspace=0.32)
ax = fig.add_subplot(gs[0])
for c, (col, ls) in COLS.items():
    ax.plot(X.index, np.exp(X[c].cumsum()), color=col, ls=ls, lw=2.0 if "按波动" in c else 1.5, label={"六风格等权": "六风格等权", "T12 跟踪 (λ=1)": "跟踪过去 12 个月最强 2 个 (λ=1)", "T12 + 按波动收倾斜": "跟踪 + 按波动收倾斜"}.get(c, "跟踪 · 固定倾斜 λ=0.79 (同平均力度)"))
ax.set_yscale("log"); ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}")); ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter()); ax.set_yticks([1.0, 1.2, 1.4, 1.6, 2.0, 2.4]); ax.axhline(1, color="#999", lw=0.8); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left")
ax.set_title("相对中证全指全收益的累计超额 (信号 2013-01 起, 扣换仓费; 对数坐标)", loc="left", fontsize=11)
ax = fig.add_subplot(gs[1])
for c, (col, ls) in COLS.items():
    nav = X[c].cumsum(); ax.plot(X.index, (nav - nav.cummax()) * 100, color=col, ls=ls, lw=1.6)
ax.grid(alpha=0.25); ax.set_ylabel("对数超额, 个点"); ax.set_title("超额回撤: 按波动收倾斜把跟踪组合的回撤从 -23% 压到 -10%, 仍深于六风格等权 (-6%)", loc="left", fontsize=11)
ax = fig.add_subplot(gs[2])
for c, col in (("T12·A", "#2a78d6"), ("T3·A", "#8a5cd6")):
    ax.step(LAM.index, LAM[c], where="post", color=col, lw=1.4, label={"T12·A": "跟踪过去 12 个月 · λ", "T3·A": "跟踪过去 3 个月 · λ"}[c])
ax.set_ylim(0, 1.05); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="lower left", ncol=2)
ax.set_title("按波动收倾斜的力度 λ (1 = 完全跟踪, 0 = 回到等权): 倾斜波动高于历史中位数时按比例收回", loc="left", fontsize=11)
fig.savefig(R / "r49_track_respond.png", dpi=150, bbox_inches="tight"); print(R / "r49_track_respond.png")
(R / "r49_desc.json").write_text(json.dumps({"对等权": VS.round(3).to_dict("index")}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
