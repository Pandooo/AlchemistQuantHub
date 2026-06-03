#!/usr/bin/env python3
"""策略回测图表渲染兼容入口.

实际实现已下沉到 ``quant_core.strategy.charts``。本文件保留旧 import 路径和
CLI, 便于已有 backtest skill 与手动重建命令继续使用。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.strategy.charts import (  # noqa: E402
    render_strategy_backtest_charts,
    render_strategy_backtest_charts_from_files,
)


def render_charts(result, strat_dir: Path) -> None:
    """从 StrategyResult/BacktestResult 渲染标准图表到 ``strat_dir/charts``."""
    render_strategy_backtest_charts(result, strat_dir)


def render_charts_from_csv(strat_dir: Path) -> None:
    """从已落盘的策略目录重建图表."""
    paths = render_strategy_backtest_charts_from_files(strat_dir)
    if not paths:
        print(f"未生成图表, 请检查 nav.csv: {strat_dir}", file=sys.stderr)
        return
    print(f"✅ 图表已重建: {Path(strat_dir) / 'charts'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="从策略回测产物重建标准图表")
    parser.add_argument("strat_dir", type=Path, help="策略产物目录 (含 nav.csv)")
    args = parser.parse_args()
    if not args.strat_dir.is_dir():
        print(f"目录不存在: {args.strat_dir}", file=sys.stderr)
        return 1
    render_charts_from_csv(args.strat_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
