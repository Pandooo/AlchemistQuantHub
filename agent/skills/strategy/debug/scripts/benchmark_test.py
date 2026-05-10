"""
agent/skills/strategy/debug/scripts/benchmark_test.py

L4: 合成基准对比。
用法: python agent/skills/strategy/debug/scripts/benchmark_test.py --signal signal.csv --price price.csv [--trials 100]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import pandas as pd
from quant_core.factor.ops.contracts.signal import SignalFrame
from quant_core.factor.ops.guard.synthetic_benchmark import run_benchmark_comparison


def main():
    parser = argparse.ArgumentParser(description="L4: 合成基准对比")
    parser.add_argument("--signal", help="信号 CSV 路径", required=True)
    parser.add_argument("--price", help="价格 CSV 路径", required=True)
    parser.add_argument("--trials", type=int, default=100, help="随机试验次数")
    parser.add_argument("--shift", type=int, default=5, help="前移信号 bar 数")
    args = parser.parse_args()

    signal_df = pd.read_csv(args.signal, index_col=0, parse_dates=True)
    price_df = pd.read_csv(args.price, index_col=0, parse_dates=True)

    signal = SignalFrame(data=signal_df)

    print(f"L4: 合成基准对比 (trials={args.trials}, shift={args.shift})")
    print(f"  信号: {signal_df.shape}")
    print(f"  价格: {price_df.shape}")

    result = run_benchmark_comparison(
        signal, price_df,
        n_trials=args.trials,
        shift_bars=args.shift,
    )

    print(f"\n  {result}")
    print(f"\n  实际 Calmar:   {result.actual_calmar:.3f}")
    print(f"  随机均值:      {result.random_calmar_mean:.3f} ± {result.random_calmar_std:.3f}")
    print(f"  前移 Calmar:   {result.shifted_calmar:.3f}")


if __name__ == "__main__":
    main()
