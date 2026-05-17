#!/usr/bin/env python3
"""策略回测图表渲染 — 独立于 run_backtest.py, 支持重新生成.

产出:
  - charts/nav.png: 策略 NAV + benchmark 对比
  - charts/drawdown.png: 回撤区域图
  - charts/annual_heatmap.png: 月度收益热力图

用法:
    # 作为模块被 run_backtest.py import
    from agent.skills.strategy.backtest.scripts.charts import render_charts

    # 独立重跑 (从已有 nav.csv 重建图表):
    .venv/bin/python3 agent/skills/strategy/backtest/scripts/charts.py \\
        strategy/research/{user}/{cat}/{name}/rounds/r1/strategies/{CODE}/
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd


def render_charts(result, strat_dir: Path) -> None:
    """从 BacktestResult 渲染三张标准图表到 strat_dir/charts/."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    charts = strat_dir / "charts"
    charts.mkdir(exist_ok=True)
    nav = result.nav.nav
    if not len(nav):
        return

    _render_nav(nav, result.nav.benchmark_nav, charts)
    _render_drawdown(nav, charts)
    _render_heatmap(nav, charts)


def render_charts_from_csv(strat_dir: Path) -> None:
    """从已落盘的 nav.csv 重建图表 (无需 BacktestResult)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib 不可用, 跳过图表渲染", file=sys.stderr)
        return

    nav_csv = strat_dir / "nav.csv"
    if not nav_csv.exists():
        print(f"nav.csv 不存在: {nav_csv}", file=sys.stderr)
        return
    df = pd.read_csv(nav_csv, parse_dates=["date"], index_col="date")
    nav = df["unit_net_value"]

    benchmark_csv = strat_dir / "benchmark_nav.csv"
    benchmark_nav = None
    if benchmark_csv.exists():
        bdf = pd.read_csv(benchmark_csv, parse_dates=["date"], index_col="date")
        benchmark_nav = bdf["benchmark_nav"]

    charts = strat_dir / "charts"
    charts.mkdir(exist_ok=True)
    _render_nav(nav, benchmark_nav, charts)
    _render_drawdown(nav, charts)
    _render_heatmap(nav, charts)
    print(f"✅ 图表已重建: {charts}")


def _render_nav(nav: pd.Series, benchmark_nav, charts_dir: Path) -> None:
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(nav.index, nav.values, label="strategy", color="C0")
    if benchmark_nav is not None and len(benchmark_nav):
        ax.plot(benchmark_nav.index, benchmark_nav.values, label="benchmark", color="gray", alpha=0.7)
    ax.set_title("NAV")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.savefig(charts_dir / "nav.png", dpi=100, bbox_inches="tight")
    plt.close(fig)


def _render_drawdown(nav: pd.Series, charts_dir: Path) -> None:
    import matplotlib.pyplot as plt

    dd = nav / nav.cummax() - 1
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.fill_between(dd.index, dd.values, 0, color="red", alpha=0.4)
    ax.set_title("Drawdown")
    ax.grid(alpha=0.3)
    fig.savefig(charts_dir / "drawdown.png", dpi=100, bbox_inches="tight")
    plt.close(fig)


def _render_heatmap(nav: pd.Series, charts_dir: Path) -> None:
    import matplotlib.pyplot as plt

    if len(nav) < 30:
        return
    try:
        monthly = nav.resample("ME").last().pct_change().fillna(0.0)
        heat = monthly.groupby([monthly.index.year, monthly.index.month]).first().unstack()
        fig, ax = plt.subplots(figsize=(10, max(2, len(heat) * 0.4)))
        im = ax.imshow(heat.values, cmap="RdYlGn", aspect="auto", vmin=-0.1, vmax=0.1)
        ax.set_xticks(range(12))
        ax.set_xticklabels(range(1, 13))
        ax.set_yticks(range(len(heat)))
        ax.set_yticklabels(heat.index)
        ax.set_title("Monthly Returns Heatmap")
        fig.colorbar(im, ax=ax)
        fig.savefig(charts_dir / "annual_heatmap.png", dpi=100, bbox_inches="tight")
        plt.close(fig)
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description="从 nav.csv 重建策略图表")
    parser.add_argument("strat_dir", type=Path, help="策略产物目录 (含 nav.csv)")
    args = parser.parse_args()
    if not args.strat_dir.is_dir():
        print(f"目录不存在: {args.strat_dir}", file=sys.stderr)
        return 1
    render_charts_from_csv(args.strat_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
