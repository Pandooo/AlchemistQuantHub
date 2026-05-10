"""
agent/skills/strategy/construct/scripts/spec_diff.py

对比实际输出与 SPEC 预期: shape/range/dtype 偏差报告。
用法: python agent/skills/strategy/construct/scripts/spec_diff.py --spec strategy/research/{user}/{name}/SPEC.md --actual output.csv
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import pandas as pd


def extract_expected_shape(spec_content: str) -> tuple[int, int] | None:
    """从 SPEC 中提取预期 shape (行 × 列)。"""
    # 匹配 (N日 × M列) 或 (N × M) 模式
    pattern = r"\((\d+)\s*[日行]*\s*[×x]\s*(\d+)\s*[列品种]*\)"
    match = re.search(pattern, spec_content)
    if match:
        return (int(match.group(1)), int(match.group(2)))
    return None


def compare_shape(actual_df: pd.DataFrame, expected: tuple[int, int] | None) -> dict:
    """对比实际 shape 与预期。"""
    actual_shape = actual_df.shape
    if expected is None:
        return {
            "check": "shape",
            "passed": True,
            "message": f"实际 shape: {actual_shape}, SPEC 未指定预期 shape",
        }

    row_diff = abs(actual_shape[0] - expected[0]) / max(expected[0], 1)
    col_diff = abs(actual_shape[1] - expected[1]) / max(expected[1], 1)

    passed = row_diff < 0.1 and col_diff < 0.1
    return {
        "check": "shape",
        "passed": passed,
        "actual": actual_shape,
        "expected": expected,
        "row_diff_pct": f"{row_diff:.1%}",
        "col_diff_pct": f"{col_diff:.1%}",
        "message": f"实际 {actual_shape} vs 预期 {expected}" + (
            "" if passed else f" (偏差: 行{row_diff:.1%}, 列{col_diff:.1%})"
        ),
    }


def main():
    parser = argparse.ArgumentParser(description="对比实际输出与 SPEC 预期")
    parser.add_argument("--spec", required=True, help="SPEC.md 路径")
    parser.add_argument("--actual", required=True, help="实际输出 CSV 路径")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    actual_path = Path(args.actual)

    if not spec_path.exists():
        print(f"错误: SPEC 不存在: {spec_path}")
        sys.exit(1)
    if not actual_path.exists():
        print(f"错误: 输出文件不存在: {actual_path}")
        sys.exit(1)

    spec_content = spec_path.read_text(encoding="utf-8")
    actual_df = pd.read_csv(actual_path, index_col=0, parse_dates=True)

    print("=== SPEC vs 实际输出 对比 ===\n")

    # Shape 对比
    expected_shape = extract_expected_shape(spec_content)
    shape_result = compare_shape(actual_df, expected_shape)
    status = "PASS" if shape_result["passed"] else "FAIL"
    print(f"[{status}] Shape: {shape_result['message']}")

    # 日期范围
    if hasattr(actual_df.index, 'min'):
        print(f"\n实际日期范围: {actual_df.index.min()} ~ {actual_df.index.max()}")
        print(f"实际行数: {len(actual_df)}")
        print(f"实际列数: {len(actual_df.columns)}")

    # 数值统计
    print(f"\n数值统计:")
    print(f"  mean: {actual_df.mean().mean():.4f}")
    print(f"  std:  {actual_df.std().mean():.4f}")
    print(f"  null%: {actual_df.isna().sum().sum() / max(actual_df.size, 1):.1%}")


if __name__ == "__main__":
    main()
