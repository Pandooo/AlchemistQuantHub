#!/usr/bin/env python3
"""generate_report.py — 顶层 BACKTEST_REPORT.md 重新生成 (兜底, 平时由 run_backtest 自动产出).

用法:
    .venv/bin/python3 agent/plugins/private/auto-strategy-replicate/skills/backtest/scripts/generate_report.py \\
        strategy/research/{user}/{cat}/{name}/rounds/r{N}

行为: 读 strategies/_summary.csv + 各子 BACKTEST_REPORT.md, 重写顶层 BACKTEST_REPORT.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]


def main() -> int:
    parser = argparse.ArgumentParser(description="重新生成顶层 BACKTEST_REPORT.md")
    parser.add_argument("round_dir", help="rounds/r{N}")
    args = parser.parse_args()

    rdir = Path(args.round_dir)
    if not rdir.is_absolute():
        rdir = ROOT / rdir
    summary_csv = rdir / "strategies" / "_summary.csv"
    if not summary_csv.exists():
        print(f"未找到 {summary_csv}; 先跑 run_backtest.py", file=sys.stderr)
        return 1

    import pandas as pd
    df = pd.read_csv(summary_csv)
    any_suspect = bool(df["suspect"].any()) if "suspect" in df else False
    any_fail = (df["status"] != "PASS").any() if "status" in df else False

    lines = [
        f"# Backtest Report — round {rdir.name}",
        "",
        f"- 生成时间 (重生成): {datetime.now().isoformat(timespec='seconds')}",
        f"- 总体: **{'❌ FAIL' if any_fail else ('⚠️ SUSPECT' if any_suspect else '✅ PASS')}**",
        "",
        "## §1 策略列表",
        "",
    ]
    lines.append(df.to_markdown(index=False))
    lines.extend(["", "## §2 各策略详细结果", ""])
    for code in df["strategy_code"]:
        link = f"strategies/{code}/BACKTEST_REPORT.md"
        lines.append(f"- [{code}]({link})")
    (rdir / "BACKTEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    try:
        print(f"✓ 已重生成: {(rdir / 'BACKTEST_REPORT.md').relative_to(ROOT)}")
    except ValueError:
        print(f"✓ 已重生成: {rdir / 'BACKTEST_REPORT.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
