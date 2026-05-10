"""
agent/skills/strategy/backtest/scripts/generate_report.py

生成含图表的积木式回测报告，输出 BACKTEST_REPORT.md + charts/ 目录。
用法: python agent/skills/strategy/backtest/scripts/generate_report.py --results-dir {round_dir} --preset factor [--title ...]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import pandas as pd
from quant_core.factor.ops.report.blocks.equity import equity_chart, drawdown_chart
from quant_core.factor.ops.report.blocks.stats import cumulative_stats_table, annual_stats_table
from quant_core.factor.ops.report.renderer import render_markdown_report


def main():
    parser = argparse.ArgumentParser(description="生成含图表的回测报告")
    parser.add_argument("--results-dir", required=True, help="轮次目录 (含 equity.csv)")
    parser.add_argument("--preset", default="factor", help="报告预设 (factor/single/param)")
    parser.add_argument("--title", default="回测报告", help="报告标题")
    args = parser.parse_args()

    results_dir = Path(args.results_dir)
    charts_dir = results_dir / "charts"
    charts_dir.mkdir(parents=True, exist_ok=True)

    sections = []

    # 加载净值数据
    eq_path = results_dir / "equity.csv"
    if not eq_path.exists():
        # 兼容旧格式
        eq_path = results_dir / "equity_net.csv"
    if not eq_path.exists():
        print(f"错误: 未找到净值文件 ({results_dir})")
        sys.exit(1)

    equity = pd.read_csv(eq_path, index_col=0, parse_dates=True).squeeze()

    # 1. 净值曲线图
    equity_fig = equity_chart(equity, out_path=charts_dir / "equity_drawdown.png")
    sections.append({
        "heading": "净值曲线",
        "image": "charts/equity_drawdown.png",
    })

    # 2. 回撤图
    dd_fig = drawdown_chart(equity, out_path=charts_dir / "drawdown.png")
    sections.append({
        "heading": "回撤图",
        "image": "charts/drawdown.png",
    })

    # 3. 累计统计表
    stats = cumulative_stats_table(equity)
    sections.append({"heading": "全周期统计", "table": stats})

    # 4. 年度统计表
    annual = annual_stats_table(equity)
    if not annual.empty:
        sections.append({"heading": "分年度统计", "table": annual})

    # 渲染报告
    out_path = results_dir / "BACKTEST_REPORT.md"
    render_markdown_report(args.title, sections, out_path)
    print(f"报告已生成: {out_path}")
    print(f"图表目录: {charts_dir}")


if __name__ == "__main__":
    main()
