"""
agent/skills/strategy/debug/scripts/truncation_test.py

L2: 多档截断测试。
用法: python agent/skills/strategy/debug/scripts/truncation_test.py strategy/research/{user}/{name}/ --signal-func module.func
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description="L2: 多档截断测试")
    parser.add_argument("path", help="策略目录路径")
    parser.add_argument("--signal-func", help="信号函数路径 (module.func)", default=None)
    parser.add_argument("--ratios", nargs="+", type=float, default=[0.5, 0.7, 0.9],
                        help="截断比例 (默认 0.5 0.7 0.9)")
    args = parser.parse_args()

    print(f"L2: 截断测试 — {args.path}")
    print(f"  截断比例: {args.ratios}")

    if args.signal_func:
        print(f"  信号函数: {args.signal_func}")
        # 动态加载并运行截断测试
        # 实际逻辑依赖 @no_lookahead 装饰器的内置机制
        print("  提示: 确保信号函数已添加 @no_lookahead 装饰器")
        print("  装饰器会自动执行截断测试并输出结果")
    else:
        print("  未指定信号函数, 请使用 --signal-func 参数")
        print("  或确保策略代码中的信号函数已添加 @no_lookahead 装饰器")

    print("\n  使用方式:")
    print("  1. 在信号函数上添加 @no_lookahead(truncation_ratios=[0.5, 0.7, 0.9])")
    print("  2. 设置环境变量 LOOKAHEAD_CHECK=1")
    print("  3. 正常运行策略代码, 装饰器会自动输出截断测试结果")


if __name__ == "__main__":
    main()
