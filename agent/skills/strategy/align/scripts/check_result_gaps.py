"""
agent/skills/strategy/align/scripts/check_result_gaps.py

解析 BACKTEST_REPORT.md 中结果汇总表的指标偏差，输出结构化差距分析。
用法: python agent/skills/strategy/align/scripts/check_result_gaps.py strategy/research/{user}/{name}/rounds/r{N}/BACKTEST_REPORT.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def parse_backtest_table(report_path: str | Path) -> list[dict]:
    """
    从 BACKTEST_REPORT.md 中提取结果汇总表。

    支持格式:
    | 指标 | 本次值 | SPEC 预期 | 论文值 | 状态 |
    """
    text = Path(report_path).read_text(encoding="utf-8")

    # 找到第一个 Markdown 表格（通常就是结果汇总表）
    metrics = []
    in_table = False
    headers = []

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            if in_table:
                break  # 表格结束
            continue

        cells = [c.strip() for c in stripped.split("|") if c.strip()]

        if not in_table:
            # 检查是否是结果汇总表头
            if any(kw in stripped for kw in ["指标", "本次", "SPEC", "论文"]):
                headers = cells
                in_table = True
            continue

        # 跳过分隔行
        if all(re.match(r"^[-:]+$", c) for c in cells):
            continue

        if len(cells) >= 2:
            row = dict(zip(headers, cells))
            metrics.append(row)

    return metrics


def classify_gap(actual_str: str, expected_str: str) -> dict:
    """
    对比实际值与预期值，输出偏差分类。

    Returns:
        {"actual": float, "expected": float, "deviation_pct": float, "severity": str}
    """
    def parse_num(s: str) -> float | None:
        s = s.strip().rstrip("%").replace("~", "").replace("−", "-").replace("–", "-")
        # 处理范围值 (取中位)
        range_match = re.match(r"(-?[\d.]+)\s*[~\-]\s*(-?[\d.]+)", s)
        if range_match:
            lo, hi = float(range_match.group(1)), float(range_match.group(2))
            return (lo + hi) / 2
        try:
            return float(s)
        except ValueError:
            return None

    actual = parse_num(actual_str)
    expected = parse_num(expected_str)

    if actual is None or expected is None:
        return {"actual_raw": actual_str, "expected_raw": expected_str, "severity": "无法解析"}

    if expected == 0:
        deviation_pct = abs(actual) * 100
    else:
        deviation_pct = abs(actual - expected) / abs(expected) * 100

    if deviation_pct <= 10:
        severity = "小"
    elif deviation_pct <= 30:
        severity = "中"
    else:
        severity = "大"

    return {
        "actual": actual,
        "expected": expected,
        "deviation_pct": round(deviation_pct, 1),
        "severity": severity,
    }


def main():
    parser = argparse.ArgumentParser(description="解析回测报告中的指标偏差")
    parser.add_argument("report_path", help="BACKTEST_REPORT.md 文件路径")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    args = parser.parse_args()

    metrics = parse_backtest_table(args.report_path)

    if not metrics:
        print("警告: 未能从报告中提取到结果汇总表", file=sys.stderr)
        sys.exit(1)

    # 分析偏差
    gaps = []
    for row in metrics:
        metric_name = row.get("指标", row.get(list(row.keys())[0], ""))
        actual = ""
        expected = ""

        # 尝试多种列名
        for key in ["本次值", "本次（带筛选）", "本次"]:
            if key in row:
                actual = row[key]
                break

        for key in ["论文值", "预期值", "SPEC 预期"]:
            if key in row:
                expected = row[key]
                break

        gap_info = {
            "metric": metric_name,
            "actual_raw": actual,
            "expected_raw": expected,
            "row": row,
        }

        if actual and expected and expected != "—":
            gap_info.update(classify_gap(actual, expected))

        gaps.append(gap_info)

    if args.json:
        print(json.dumps(gaps, ensure_ascii=False, indent=2))
    else:
        print(f"结果差距分析: {args.report_path}\n")
        print(f"{'指标':<12} {'本次值':<12} {'预期值':<12} {'偏差':<8} {'严重度'}")
        print("-" * 60)
        for g in gaps:
            severity = g.get("severity", "—")
            dev = f"{g['deviation_pct']}%" if "deviation_pct" in g else "—"
            print(f"{g['metric']:<12} {g['actual_raw']:<12} {g['expected_raw']:<12} {dev:<8} {severity}")


if __name__ == "__main__":
    main()
