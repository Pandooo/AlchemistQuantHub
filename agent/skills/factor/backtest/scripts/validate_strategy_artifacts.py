#!/usr/bin/env python3
# TODO(auto-strategy): 待 auto-strategy 从 beta 毕业后迁移至 auto-strategy 插件
"""validate_strategy_artifacts.py — backtest Phase B 产物强制回检

与 validate_artifacts.py 配套, 校验 rounds/r{N}/strategies/{STRATEGY_CODE}/ 下产物.
对照 backtest SKILL.md §3.1 流程与目录结构 + §3.3 BacktestResult 字段映射.

校验项 (按 strategy 子目录):
  1. nav.parquet (NavFrame: 含 strategy + benchmark)
  2. portfolio.parquet (BacktestResult.portfolio)
  3. positions.parquet (BacktestResult.positions)
  4. trades.parquet (BacktestResult.trades)
  5. _backtest_config.json (回测参数)
  6. strategy_quick_check.json (8 字段: metadata/params/summary/statistics/trading/positions/performance/checks)
  7. statistic_all.csv (全区间统计)
  8. statistic_by_year.csv (分年度统计)
  9. BACKTEST_REPORT.md
  10. charts/{nav_drawdown.png + position_change.png + monthly_heatmap.png + cumulative_excess.png}

round 顶层:
  - _metadata.json.phases.backtest_strategies (或 "skipped")
  - strategies/_summary.csv (多策略横向汇总)

用法:
    .venv/bin/python3 agent/skills/factor/backtest/scripts/validate_strategy_artifacts.py \\
        factor/research/{user}/{name}/rounds/r{N} \\
        [--strict] [--skip-if-no-strategy-py]

退出码: 0=PASS / 1=路径错 / 2=FAIL / 3=PASS_WITH_WARN
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


REQUIRED_PARQUETS = (
    "nav.parquet",
    "portfolio.parquet",
    "positions.parquet",
    "trades.parquet",
)

REQUIRED_JSONS = (
    "_backtest_config.json",
    "strategy_quick_check.json",
)

REQUIRED_CSVS = (
    "statistic_all.csv",
    "statistic_by_year.csv",
)

REQUIRED_REPORTS = (
    "BACKTEST_REPORT.md",
)

REQUIRED_CHARTS = (
    "charts/nav_drawdown.png",
    "charts/position_change.png",
    "charts/monthly_heatmap.png",
    "charts/cumulative_excess.png",
)

REQUIRED_QC_FIELDS = (
    "ok", "metadata", "params", "summary",
    "statistics", "trading", "positions", "performance", "checks",
)
REQUIRED_QC_METADATA_FIELDS = (
    "strategy_code", "based_on_factor",
)
REQUIRED_QC_SUMMARY_FIELDS = (
    "total_return", "annualized_return", "sharpe", "max_drawdown",
)


def check_strategy_dir(strat_dir: Path) -> tuple[list, list]:
    fails: list[str] = []
    warns: list[str] = []
    code = strat_dir.name

    for p in REQUIRED_PARQUETS:
        f = strat_dir / p
        if not f.exists():
            fails.append(f"[{code}] 缺 {p}")

    for p in REQUIRED_JSONS:
        f = strat_dir / p
        if not f.exists():
            fails.append(f"[{code}] 缺 {p}")

    for p in REQUIRED_CSVS:
        f = strat_dir / p
        if not f.exists():
            fails.append(f"[{code}] 缺 {p}")

    for p in REQUIRED_REPORTS:
        f = strat_dir / p
        if not f.exists():
            fails.append(f"[{code}] 缺 {p}")

    charts_dir = strat_dir / "charts"
    if not charts_dir.exists():
        fails.append(f"[{code}] 缺 charts/ 目录")
    else:
        for p in REQUIRED_CHARTS:
            f = strat_dir / p
            if not f.exists():
                fails.append(f"[{code}] 缺 {p}")

    qc_path = strat_dir / "strategy_quick_check.json"
    if qc_path.exists():
        try:
            qc = json.loads(qc_path.read_text(encoding="utf-8"))
            for k in REQUIRED_QC_FIELDS:
                if k not in qc:
                    fails.append(f"[{code}] strategy_quick_check.json 缺字段 {k!r}")
            if "metadata" in qc:
                for k in REQUIRED_QC_METADATA_FIELDS:
                    if k not in qc["metadata"]:
                        fails.append(f"[{code}] strategy_quick_check.metadata 缺 {k!r}")
                tags = qc["metadata"].get("tags", {})
                if not tags.get("is_temporary"):
                    warns.append(
                        f"[{code}] tags.is_temporary 不为 True — Phase B 复现策略应标 is_temporary, "
                        f"避免误入 strategy/standard/"
                    )
            if "summary" in qc:
                for k in REQUIRED_QC_SUMMARY_FIELDS:
                    if k not in qc["summary"]:
                        warns.append(f"[{code}] strategy_quick_check.summary 缺 {k!r}")
            if "checks" in qc:
                anomalies = qc["checks"].get("anomalies", [])
                if anomalies:
                    warns.append(f"[{code}] checks.anomalies 有 {len(anomalies)} 项异常: {anomalies[:3]}...")
                cash_ok = qc["checks"].get("cash_balance_check")
                if cash_ok and cash_ok != "passed":
                    fails.append(f"[{code}] checks.cash_balance_check = {cash_ok!r} (应为 'passed')")
        except Exception as e:
            fails.append(f"[{code}] strategy_quick_check.json 解析失败: {e}")

    return fails, warns


def check_round_dir(
    round_dir: Path, skip_if_no_strategy_py: bool = False
) -> tuple[list, list]:
    fails: list[str] = []
    warns: list[str] = []

    if not round_dir.exists():
        return [f"round_dir 不存在: {round_dir}"], []

    meta_path = round_dir / "_metadata.json"
    meta = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception as e:
            warns.append(f"_metadata.json 解析失败: {e}")

    phase = meta.get("phases", {}).get("backtest_strategies")
    has_strategy_py = (round_dir / "strategy.py").exists()

    # 三种情况:
    # 1. phase = "skipped" + 无 strategy.py → 跳过 (合法)
    # 2. phase = "done" + 有 strategy.py + strategies/ 齐 → 校验
    # 3. phase = "skipped" + 有 strategy.py → FAIL (Phase B 不应被跳过)
    if phase == "skipped":
        if has_strategy_py and not skip_if_no_strategy_py:
            fails.append("phase=skipped 但 strategy.py 存在, 应跑 Phase B 或显式删除 strategy.py")
        elif has_strategy_py:
            warns.append("phase=skipped 且 strategy.py 存在, 因 --skip-if-no-strategy-py 显式跳过")
        print("[validate_strategy_artifacts] phase=skipped, 跳过 Phase B 产物校验")
        return fails, warns

    if not has_strategy_py:
        if skip_if_no_strategy_py:
            print("[validate_strategy_artifacts] 无 strategy.py + --skip-if-no-strategy-py, 跳过")
            return fails, warns
        if phase != "skipped":
            fails.append(
                f"phases.backtest_strategies = {phase!r} 但 strategy.py 不存在 — "
                "若本因子无配套策略, 应在 _metadata.json 显式标 phases.backtest_strategies='skipped'"
            )
        return fails, warns

    # Phase B 应该跑过 (有 strategy.py + phase != skipped)
    strategies_dir = round_dir / "strategies"
    if not strategies_dir.exists():
        fails.append("有 strategy.py 但缺 round/strategies/ 目录 (Phase B 未跑或失败)")
        return fails, warns

    if not (strategies_dir / "_summary.csv").exists():
        warns.append("缺 strategies/_summary.csv (多策略横向汇总)")

    strat_subdirs = sorted([p for p in strategies_dir.iterdir() if p.is_dir()])
    if not strat_subdirs:
        fails.append("strategies/ 下无任何 Strategy 子目录")
        return fails, warns

    for sd in strat_subdirs:
        sub_fails, sub_warns = check_strategy_dir(sd)
        fails.extend(sub_fails)
        warns.extend(sub_warns)

    return fails, warns


def main() -> None:
    parser = argparse.ArgumentParser(description="backtest Phase B (strategy) 产物强制回检")
    parser.add_argument("round_dir", help="round 目录 (rounds/r{N})")
    parser.add_argument("--strict", action="store_true", help="WARN 也算失败")
    parser.add_argument("--skip-if-no-strategy-py", action="store_true",
                        help="strategy.py 不存在且 phase 未显式标 skipped 时静默跳过")
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    print(f"=== validate_strategy_artifacts — {round_dir} ===")
    fails, warns = check_round_dir(round_dir, args.skip_if_no_strategy_py)

    print(f"\n=== 校验结果 ===")
    if fails:
        print(f"❌ FAIL ({len(fails)}):")
        for f in fails:
            print(f"  - {f}")
    if warns:
        print(f"⚠️  WARN ({len(warns)}):")
        for w in warns:
            print(f"  - {w}")
    if not fails and not warns:
        print("✅ PASS — 所有 Phase B 产物齐全 (或合法跳过)")

    if fails:
        sys.exit(2)
    if warns and args.strict:
        sys.exit(2)
    if warns:
        sys.exit(3)
    sys.exit(0)


if __name__ == "__main__":
    main()
