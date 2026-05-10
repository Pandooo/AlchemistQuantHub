"""
agent/skills/strategy/debug/scripts/timestamp_audit.py

L3: 时间戳审计。
用法: python agent/skills/strategy/debug/scripts/timestamp_audit.py --signal signal.csv --price price.csv
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import pandas as pd
from quant_core.factor.ops.guard.validators import validate_point_in_time, validate_equity_continuity


def main():
    parser = argparse.ArgumentParser(description="L3: 时间戳审计")
    parser.add_argument("--signal", help="信号 CSV 路径", required=True)
    parser.add_argument("--price", help="价格 CSV 路径", required=True)
    args = parser.parse_args()

    signal_df = pd.read_csv(args.signal, index_col=0, parse_dates=True)
    price_df = pd.read_csv(args.price, index_col=0, parse_dates=True)

    print("L3: 时间戳审计")
    print(f"  信号: {signal_df.shape}")
    print(f"  价格: {price_df.shape}")

    result = validate_point_in_time(signal_df, price_df)
    print(f"\n  {result}")

    if result.details:
        for d in result.details[:5]:
            print(f"    - {d}")


if __name__ == "__main__":
    main()
