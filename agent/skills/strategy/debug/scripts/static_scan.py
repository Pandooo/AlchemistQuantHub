"""
agent/skills/strategy/debug/scripts/static_scan.py

L1: 代码静态扫描。
用法: python agent/skills/strategy/debug/scripts/static_scan.py strategy/research/{user}/{name}/
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from quant_core.factor.ops.guard.static_analysis import scan_with_dependencies, format_report


def main():
    parser = argparse.ArgumentParser(description="L1: 代码静态扫描 (含 代码组件依赖链)")
    parser.add_argument("path", help="策略目录路径")
    args = parser.parse_args()

    path = Path(args.path)
    if not path.is_absolute():
        path = ROOT / path

    if not path.exists():
        print(f"错误: 目录不存在: {path}")
        sys.exit(1)

    # 扫描策略代码 + 代码组件依赖链
    warnings = scan_with_dependencies(path)
    print(format_report(warnings))

    # 退出码: 有 HIGH 级别警告则非零退出
    high_count = sum(1 for w in warnings if w.severity == "HIGH")
    sys.exit(1 if high_count > 0 else 0)


if __name__ == "__main__":
    main()
