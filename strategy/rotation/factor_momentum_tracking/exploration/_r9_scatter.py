"""R9 散点图: 相对回撤 (x) vs 相对年化 (y), 叠加 3 档目标区 + base 平滑性着色。

读 rounds/r9/results/r9_summary.json → rounds/r9/results/r9_scatter.png
点颜色 = base 是否通过 (月环比连续相对回撤≤2): 绿=通过 / 红=未过
点形 = 是否含周度微调 (W): ● 周度 / ▲ 月度-only
背景阴影 = 3 档目标可达区 (挑战/推荐/稳健)。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from quant_core.strategy.charts import _setup_plot_style

ROUND_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r9"
SUMMARY = ROUND_DIR / "results" / "r9_summary.json"
OUT = ROUND_DIR / "results" / "r9_scatter.png"

# (名称, ann_min%, mdd_min%, 颜色)
TIER_REGIONS = [
    ("稳健 15%/-5%", 15, -5, "#cfe8d4"),
    ("推荐 20%/-10%", 20, -10, "#a8d5b5"),
    ("挑战 30%/-15%", 30, -15, "#ffe08a"),
]


def main() -> int:
    if not SUMMARY.exists():
        print(f"无 {SUMMARY}: 先跑 _r9_summarize.py", file=sys.stderr)
        return 1
    data = json.load(open(SUMMARY))
    recs = [r for r in data["strategies"] if r.get("excess_ann") is not None]
    if not recs:
        print("无有效策略", file=sys.stderr)
        return 1

    _setup_plot_style()
    fig, ax = plt.subplots(figsize=(12, 8))

    # 目标区阴影 (从最宽松到最严, 后画的覆盖在上)
    xmax = 0.5
    for name, ann_min, mdd_min, color in TIER_REGIONS:
        # x = 相对回撤 (负), 可达区 x >= mdd_min; y = 相对年化, 可达区 y >= ann_min
        ax.add_patch(Rectangle((mdd_min, ann_min), -mdd_min + xmax, 60 - ann_min,
                               facecolor=color, alpha=0.45, edgecolor="none", zorder=0))
        ax.text(mdd_min + 0.3, ann_min + 0.6, name, fontsize=9, color="#555",
                va="bottom", ha="left", zorder=1)

    for r in recs:
        x = (r["excess_mdd"] or 0) * 100      # 相对回撤 (负)
        y = (r["excess_ann"] or 0) * 100      # 相对年化
        base_ok = r.get("base_pass")
        weekly = "_W" in r["code"]
        color = "#1a9850" if base_ok else "#d73027"
        marker = "o" if weekly else "^"
        ax.scatter(x, y, s=130, c=color, marker=marker, edgecolors="black",
                   linewidths=0.8, alpha=0.9, zorder=3)
        label = r["code"].replace("R9_", "").replace("COMP_SW_", "")
        streak = r.get("max_down_streak")
        ax.annotate(f"{label}\n({streak}月)", (x, y), fontsize=6.5,
                    xytext=(4, 4), textcoords="offset points", zorder=4)

    ax.axhline(0, color="#999", lw=0.8, ls="--")
    ax.set_xlabel("相对回撤 (超额最大回撤, %)  ← 越右越好")
    ax.set_ylabel("相对年化 (超额年化, %)  ↑ 越高越好")
    ax.set_title("R9 受限 AI 因子池 — 超额年化 vs 超额回撤 散点 (绿=月环比连续相对回撤≤2)",
                 fontsize=13)
    # 图例
    from matplotlib.lines import Line2D
    legend = [
        Line2D([0], [0], marker="o", color="w", markerfacecolor="#1a9850",
               markeredgecolor="black", markersize=11, label="base通过(连跌≤2)·周度微调"),
        Line2D([0], [0], marker="o", color="w", markerfacecolor="#d73027",
               markeredgecolor="black", markersize=11, label="base未过(连跌>2)·周度微调"),
        Line2D([0], [0], marker="^", color="w", markerfacecolor="#888",
               markeredgecolor="black", markersize=11, label="月度-only 基线"),
    ]
    ax.legend(handles=legend, loc="lower left", framealpha=0.9)

    xs = [(r["excess_mdd"] or 0) * 100 for r in recs]
    ys = [(r["excess_ann"] or 0) * 100 for r in recs]
    ax.set_xlim(min(xs + [-16]) - 1.5, 0.5)
    ax.set_ylim(min(ys + [10]) - 2, max(ys + [32]) + 3)
    ax.grid(True, alpha=0.25, zorder=0)

    fig.tight_layout()
    fig.savefig(OUT, dpi=130, bbox_inches="tight")
    print(f"Saved: {OUT}  ({len(recs)} strategies)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
