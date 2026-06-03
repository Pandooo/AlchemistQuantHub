#!/usr/bin/env python3
"""策略回测产物完整性校验.

验证 rounds/r{N}/strategies/{STRATEGY_CODE}/ 下所有必需文件存在且非空.
在 run_backtest.py 完成后可独立调用做回检.

用法:
    .venv/bin/python3 agent/skills/strategy/backtest/scripts/validate_artifacts.py \\
        strategy/research/{user}/{cat}/{name}/rounds/r1/

退出码: 0 = 全部 PASS; 1 = 存在 FAIL
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]

REQUIRED_PER_STRATEGY = [
    "nav.csv",
    "summary.json",
    "statistic_all.csv",
    "BACKTEST_REPORT.md",
]

OPTIONAL_PER_STRATEGY = [
    "portfolio.parquet",
    "trades.csv",
    "positions.parquet",
    "benchmark_nav.csv",
    "statistic_by_year.csv",
    "charts/nav.png",
    "charts/long_nav.png",
    "charts/drawdown.png",
    "charts/annual_table_actual.png",
    "charts/annual_heatmap.png",
    "charts/rolling_metrics.png",
    "charts/portfolio_exposure.png",
    "charts/trade_activity.png",
    "charts/position_count.png",
    "charts/summary_snapshot.png",
]

REQUIRED_ROUND_LEVEL = [
    "strategies/_summary.csv",
    "BACKTEST_REPORT.md",
]


def validate_strategy_dir(strat_dir: Path) -> list[dict]:
    results = []
    for f in REQUIRED_PER_STRATEGY:
        p = strat_dir / f
        if not p.exists():
            results.append({"file": f, "status": "FAIL", "reason": "missing"})
        elif p.stat().st_size == 0:
            results.append({"file": f, "status": "FAIL", "reason": "empty"})
        else:
            results.append({"file": f, "status": "PASS", "reason": ""})

    for f in OPTIONAL_PER_STRATEGY:
        p = strat_dir / f
        if p.exists() and p.stat().st_size > 0:
            results.append({"file": f, "status": "PASS", "reason": ""})
        elif p.exists():
            results.append({"file": f, "status": "WARN", "reason": "empty"})
        else:
            results.append({"file": f, "status": "SKIP", "reason": "optional, not present"})

    summary_json = strat_dir / "summary.json"
    if summary_json.exists():
        try:
            data = json.loads(summary_json.read_text(encoding="utf-8"))
            if not data:
                results.append({"file": "summary.json:content", "status": "WARN", "reason": "empty dict"})
        except json.JSONDecodeError as e:
            results.append({"file": "summary.json:content", "status": "FAIL", "reason": f"invalid JSON: {e}"})

    return results


def validate_round(round_dir: Path) -> dict:
    report = {"round": round_dir.name, "strategies": {}, "round_level": [], "all_pass": True}

    for f in REQUIRED_ROUND_LEVEL:
        p = round_dir / f
        if not p.exists():
            report["round_level"].append({"file": f, "status": "FAIL", "reason": "missing"})
            report["all_pass"] = False
        elif p.stat().st_size == 0:
            report["round_level"].append({"file": f, "status": "FAIL", "reason": "empty"})
            report["all_pass"] = False
        else:
            report["round_level"].append({"file": f, "status": "PASS", "reason": ""})

    strategies_dir = round_dir / "strategies"
    if not strategies_dir.exists():
        report["round_level"].append({"file": "strategies/", "status": "FAIL", "reason": "directory missing"})
        report["all_pass"] = False
        return report

    strat_dirs = [d for d in strategies_dir.iterdir() if d.is_dir() and not d.name.startswith("_")]
    if not strat_dirs:
        report["round_level"].append({"file": "strategies/*/", "status": "FAIL", "reason": "no strategy directories"})
        report["all_pass"] = False
        return report

    for sd in sorted(strat_dirs):
        results = validate_strategy_dir(sd)
        report["strategies"][sd.name] = results
        if any(r["status"] == "FAIL" for r in results):
            report["all_pass"] = False

    return report


def print_report(report: dict) -> None:
    print(f"\n=== 产物完整性校验: {report['round']} ===\n")

    print("  Round-level:")
    for r in report["round_level"]:
        mark = {"PASS": "✅", "FAIL": "❌", "WARN": "⚠️"}.get(r["status"], "?")
        reason = f" ({r['reason']})" if r["reason"] else ""
        print(f"    {mark} {r['file']}{reason}")

    for strat_code, results in report["strategies"].items():
        fails = sum(1 for r in results if r["status"] == "FAIL")
        passes = sum(1 for r in results if r["status"] == "PASS")
        total = fails + passes
        flag = "❌" if fails else "✅"
        print(f"\n  {flag} {strat_code} ({passes}/{total} required PASS):")
        for r in results:
            if r["status"] in ("FAIL", "WARN"):
                mark = "❌" if r["status"] == "FAIL" else "⚠️"
                print(f"    {mark} {r['file']}: {r['reason']}")

    status = "✅ ALL PASS" if report["all_pass"] else "❌ FAIL"
    print(f"\n  汇总: {status}")


def main() -> int:
    parser = argparse.ArgumentParser(description="策略回测产物完整性校验")
    parser.add_argument("round_dir", type=Path, help="rounds/r{N}/ 目录路径")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args()

    round_dir = args.round_dir
    if not round_dir.is_absolute():
        round_dir = ROOT / round_dir
    if not round_dir.is_dir():
        print(f"目录不存在: {round_dir}", file=sys.stderr)
        return 1

    report = validate_round(round_dir)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report)

    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
