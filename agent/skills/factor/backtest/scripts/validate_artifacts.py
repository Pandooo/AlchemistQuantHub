#!/usr/bin/env python3
"""validate_artifacts.py — backtest Phase A 产物强制回检

参考 SPEC validate_spec.py 范式. 对照 SKILL.md §2.1 路径合约速查表 + §2.2 产物详细清单,
强制校验 rounds/r{N}/factors/{FACTOR_CODE}/ 下必须存在的产物.

校验项 (12 类):
  1. score.parquet (factor_values)
  2. coverage_series.parquet
  3. forward_returns_{h}d.parquet (each horizon)
  4. ic_{h}d.parquet (each horizon)
  5. groups_{h}d_group_navs.parquet + group_returns + long_short_nav + long_short_returns (each horizon)
  6. factor_quick_check.json (8 字段)
  7. FACTOR_REPORT.md
  8. AAQ 对齐 charts/long_nav.png + short_nav.png + long_short_nav.png
  9. AAQ 对齐 charts/funnel.png + annual_table_actual.png + annual_table_diff.png + annual_heatmap.png
  10. 因子诊断 charts/cumulative_ic.png + groups_nav.png + groups_cum.png
  11. legacy 兼容 charts/long_benchmark_excess_nav.png + group_return_bar.png + factor_distribution.png + coverage_series.png
  12. ML 因子可选: 若 round/logs/rnn_train_metrics.jsonl 存在, 必须有 charts/training_loss.png

每个 horizon 独立校验. horizon 必须由调用方按报告/SPEC 显式传入.

用法:
    .venv/bin/python3 agent/skills/factor/backtest/scripts/validate_artifacts.py \\
        factor/research/{user}/{name}/rounds/r{N} \\
        --horizons 10 \\
        [--strict]

退出码: 0=PASS / 1=路径错 / 2=FAIL (有 ❌) / 3=PASS_WITH_WARN (有 ⚠️)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


REQUIRED_PARQUETS = (
    "score.parquet",
    "coverage_series.parquet",
)

REQUIRED_HORIZON_PARQUETS = (
    "forward_returns_{h}d.parquet",
    "ic_{h}d.parquet",
    "groups_{h}d_group_navs.parquet",
    "groups_{h}d_group_returns.parquet",
    "groups_{h}d_long_short_nav.parquet",
    "groups_{h}d_long_short_returns.parquet",
    "low_frequency_nav_{h}d.parquet",
    "low_frequency_drawdown_{h}d.parquet",
)

REQUIRED_OTHER_FILES = (
    "factor_quick_check.json",
    "leakage_audit.json",
    "FACTOR_REPORT.md",
)

REQUIRED_CHARTS = (
    "charts/long_nav.png",
    "charts/short_nav.png",
    "charts/long_short_nav.png",
    "charts/funnel.png",
    "charts/annual_table_actual.png",
    "charts/annual_table_diff.png",
    "charts/annual_heatmap.png",
    "charts/cumulative_ic.png",
    "charts/groups_nav.png",
    "charts/groups_cum.png",
    "charts/long_benchmark_excess_nav.png",
    "charts/group_return_bar.png",
    "charts/factor_distribution.png",
    "charts/coverage_series.png",
)

REQUIRED_QC_FIELDS = (
    "ok", "metadata", "params", "summary",
    "statistics", "ic", "returns", "performance", "checks",
)
REQUIRED_METADATA_FIELDS = (
    "factor_code", "factor_name", "category", "version",
    "market", "frequency", "author", "description",
)


def check_factor_dir(factor_dir: Path, horizons: list[int]) -> tuple[list, list]:
    fails: list[str] = []
    warns: list[str] = []
    factor_code = factor_dir.name

    # 1-2. parquet 基础
    for p in REQUIRED_PARQUETS:
        f = factor_dir / p
        if not f.exists():
            fails.append(f"[{factor_code}] 缺 {p}")

    # 3-5. horizon parquets
    for h in horizons:
        for tpl in REQUIRED_HORIZON_PARQUETS:
            p = tpl.format(h=h)
            f = factor_dir / p
            if not f.exists():
                fails.append(f"[{factor_code}] 缺 {p} (horizon={h})")
        for tpl in (f"low_frequency_group_summary_{h}d.csv", f"low_frequency_metrics_{h}d.json"):
            if not (factor_dir / tpl).exists():
                fails.append(f"[{factor_code}] 缺 {tpl} (horizon={h})")

    # 6-7. json + md
    for p in REQUIRED_OTHER_FILES:
        f = factor_dir / p
        if not f.exists():
            fails.append(f"[{factor_code}] 缺 {p}")

    # 8-13. charts
    charts_dir = factor_dir / "charts"
    if not charts_dir.exists():
        fails.append(f"[{factor_code}] 缺 charts/ 目录")
    else:
        for p in REQUIRED_CHARTS:
            f = factor_dir / p
            if not f.exists():
                fails.append(f"[{factor_code}] 缺 {p}")
        metrics_path = factor_dir.parent.parent / "logs" / "rnn_train_metrics.jsonl"
        if metrics_path.exists() and not (factor_dir / "charts/training_loss.png").exists():
            fails.append(f"[{factor_code}] 缺 charts/training_loss.png (存在训练 metrics)")

    # factor_quick_check.json 8 字段深度校验
    qc_path = factor_dir / "factor_quick_check.json"
    if qc_path.exists():
        try:
            qc = json.loads(qc_path.read_text(encoding="utf-8"))
            for k in REQUIRED_QC_FIELDS:
                if k not in qc:
                    fails.append(f"[{factor_code}] factor_quick_check.json 缺 字段 {k!r}")
            if "metadata" in qc:
                for k in REQUIRED_METADATA_FIELDS:
                    if k not in qc["metadata"]:
                        fails.append(f"[{factor_code}] factor_quick_check.metadata 缺 {k!r}")
            if "summary" in qc:
                for k in ("avg_window_ic", "icir_window", "annualized_icir"):
                    if k not in qc["summary"]:
                        warns.append(f"[{factor_code}] factor_quick_check.summary 建议补 {k!r}")
            if "statistics" in qc and "monotonicity" not in qc["statistics"]:
                warns.append(f"[{factor_code}] factor_quick_check.statistics 建议补 'monotonicity'")
            if "checks" in qc and qc["checks"].get("suspect"):
                warns.append(f"[{factor_code}] suspect=True breaches={qc['checks'].get('suspect_breaches', [])}")
            if "checks" in qc and not qc["checks"].get("leakage_audit_status"):
                fails.append(f"[{factor_code}] factor_quick_check.checks 缺 leakage_audit_status")
            if "standard_low_frequency" not in qc:
                fails.append(f"[{factor_code}] factor_quick_check.json 缺 standard_low_frequency")
        except Exception as e:
            fails.append(f"[{factor_code}] factor_quick_check.json 解析失败: {e}")

    leakage_path = factor_dir / "leakage_audit.json"
    if leakage_path.exists():
        try:
            leakage = json.loads(leakage_path.read_text(encoding="utf-8"))
            if leakage.get("status") == "FAIL":
                fails.append(f"[{factor_code}] leakage_audit FAIL: {leakage.get('findings', [])}")
        except Exception as e:
            fails.append(f"[{factor_code}] leakage_audit.json 解析失败: {e}")

    return fails, warns


def check_round_dir(round_dir: Path, horizons: list[int]) -> tuple[list, list]:
    fails: list[str] = []
    warns: list[str] = []

    if not round_dir.exists():
        return [f"round_dir 不存在: {round_dir}"], []

    # round 顶层
    if not (round_dir / "_metadata.json").exists():
        fails.append("缺 round/_metadata.json")
    else:
        try:
            meta = json.loads((round_dir / "_metadata.json").read_text(encoding="utf-8"))
            ph = meta.get("phases", {})
            if "backtest_factors" not in ph:
                warns.append("_metadata.json.phases 缺 backtest_factors")
            if meta.get("backtest_suspect"):
                warns.append(f"backtest_suspect=True: {meta.get('suspect_breaches', {})}")
        except Exception as e:
            fails.append(f"_metadata.json 解析失败: {e}")

    if not (round_dir / "BACKTEST_REPORT.md").exists():
        fails.append("缺 round/BACKTEST_REPORT.md")

    # factors/ 目录
    factors_dir = round_dir / "factors"
    if not factors_dir.exists():
        fails.append("缺 round/factors/ 目录")
        return fails, warns
    if not (factors_dir / "_summary.csv").exists():
        warns.append("缺 round/factors/_summary.csv (多 Factor 横向汇总)")

    # 每个 factor 子目录
    factor_subdirs = sorted([p for p in factors_dir.iterdir() if p.is_dir()])
    if not factor_subdirs:
        fails.append("round/factors/ 下无任何 Factor 子目录")
        return fails, warns

    for fd in factor_subdirs:
        sub_fails, sub_warns = check_factor_dir(fd, horizons)
        fails.extend(sub_fails)
        warns.extend(sub_warns)

    return fails, warns


def main() -> None:
    parser = argparse.ArgumentParser(description="backtest Phase A 产物强制回检")
    parser.add_argument("round_dir", help="round 目录 (rounds/r{N})")
    parser.add_argument("--horizons", required=True,
                        help="逗号分隔的 horizons; 必须按报告/SPEC 显式传入")
    parser.add_argument("--strict", action="store_true",
                        help="WARN 也算失败")
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    horizons = [int(h.strip()) for h in args.horizons.split(",")]

    print(f"=== validate_artifacts — {round_dir} (horizons={horizons}) ===")
    fails, warns = check_round_dir(round_dir, horizons)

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
        print("✅ PASS — 所有产物齐全")

    if fails:
        sys.exit(2)
    if warns:
        if args.strict:
            sys.exit(2)
        sys.exit(3)
    sys.exit(0)


if __name__ == "__main__":
    main()
