"""
agent/skills/strategy/backtest/scripts/run_backtest.py

执行标准化回测流水线 — 走 RQAlphaPlusRunner 主路径 (M3 切换, 2026-04-27).
用法: python agent/skills/strategy/backtest/scripts/run_backtest.py --signal signal.csv --price price.csv [--mode rank] [--fee 0.002] [--strategy-dir research/xxx]

迁移说明:
- 老入口接 SignalFrame, 仍兼容: 内部经 signal_to_weight_frame adapter 转 WeightFrame, 走 unified 内核
- 新策略推荐**直接产出 WeightFrame**, 跳过 adapter
- 旧 BacktestRunner / signal_to_position / position_to_equity 已移到 quant_core/factor/ops/engine/legacy/ 等待 M3 移除
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import pandas as pd
from quant_core.factor.ops.contracts.signal import SignalFrame
from quant_core.factor.ops.engine.metrics import compute_metrics
from quant_core.factor.ops.engine.unified import run_from_signal, nav_to_equity_frame
from quant_core.factor.ops.io.versioned_save import (
    get_current_round_dir,
    next_round_dir,
    save_round_metadata,
)


def _resolve_round_dir(strategy_dir: Path, round_arg: str | None) -> Path:
    """确定本次回测使用的轮次目录。"""
    if round_arg:
        rd = strategy_dir / "rounds" / round_arg
        rd.mkdir(parents=True, exist_ok=True)
        return rd

    current = get_current_round_dir(strategy_dir)
    if current and not (current / "BACKTEST_REPORT.md").exists():
        return current
    return next_round_dir(strategy_dir)


def main():
    parser = argparse.ArgumentParser(description="执行标准化回测 (RQAlphaPlusRunner)")
    parser.add_argument("--signal", required=True, help="信号 CSV 路径")
    parser.add_argument("--price", required=True, help="价格 CSV 路径")
    parser.add_argument("--mode", default="rank", help="signal→weight 转换模式 (rank/threshold/direct)")
    parser.add_argument("--fee", type=float, default=0.002, help="双边手续费 (默认 20bp 双边 = 10bp 单边)")
    parser.add_argument("--n-groups", type=int, default=5, help="分组数")
    parser.add_argument("--rebal-period", type=int, default=1, help="调仓间隔")
    parser.add_argument("--strategy-dir", default=None, help="策略研究目录 (如 research/dow_theory_cta)")
    parser.add_argument("--round", default=None, help="指定轮次 (如 r1), 默认自动分配")
    parser.add_argument("--out-dir", default=None, help="直接指定输出目录 (覆盖轮次逻辑)")
    args = parser.parse_args()

    # 加载数据
    signal_df = pd.read_csv(args.signal, index_col=0, parse_dates=True)
    price_df = pd.read_csv(args.price, index_col=0, parse_dates=True)
    signal = SignalFrame(data=signal_df)

    # 走 unified 主路径 (内部经 signal_to_weight_frame adapter)
    nav = run_from_signal(
        signal,
        price_df,
        mode=args.mode,
        n_groups=args.n_groups,
        rebal_period=args.rebal_period,
        fee=args.fee,
    )

    # 兼容老消费方: NavFrame → EquityFrame
    eq = nav_to_equity_frame(nav)
    metrics = compute_metrics(eq)
    print({"final_equity": nav.final_equity, "max_drawdown": nav.max_drawdown})

    # 确定输出目录
    if args.out_dir:
        run_dir = Path(args.out_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
    elif args.strategy_dir:
        run_dir = _resolve_round_dir(Path(args.strategy_dir), args.round)
    else:
        run_dir = _resolve_round_dir(ROOT / "output" / "backtest", args.round)

    # 标准化输出: 3 张 unified 表 + 兼容 equity 文件
    nav.nav_table().to_csv(run_dir / "nav_table.csv")
    nav.trade_log().to_csv(run_dir / "trade_log.csv")
    nav.pnl_table().to_csv(run_dir / "pnl_table.csv")

    # 兼容: 老报告 skill 消费 equity.csv / equity_gross.csv
    eq.equity_net.to_csv(run_dir / "equity.csv", header=True)
    if not eq.equity_gross.empty:
        eq.equity_gross.to_csv(run_dir / "equity_gross.csv", header=True)

    with open(run_dir / "metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2, default=str)

    if args.strategy_dir:
        save_round_metadata(run_dir, phases={"backtest": "done"})

    print(f"\n结果已保存到: {run_dir}")
    print(f"  nav_table.csv / trade_log.csv / pnl_table.csv (unified 标准化输出)")
    print(f"  equity.csv / metrics.json (兼容老报告 skill)")
    if nav.event_summary:
        print(f"\n事件统计: {nav.event_summary}")


if __name__ == "__main__":
    main()
