#!/usr/bin/env python3
"""validate_artifacts.py — backtest score+analysis 产物强制回检

参考 SPEC validate_spec.py 范式. 对照 SKILL.md §2.1 路径合约速查表 + §2.2 产物详细清单,
强制校验 rounds/r{N}/factors/{FACTOR_CODE}/ 下必须存在的产物.

校验项:
  1. score.parquet (factor_values)
  2. coverage_series.parquet
  3. 标准 score 回测 DataFrame 产物 (summary / group_nav / long_nav / IC / drawdown 等)
  4. runtime_inputs.json + preprocess_lineage.json (runtime 与处理阶段谱系)
  5. factor_quick_check.json (8 字段 + preprocess check)
  6. FACTOR_REPORT.md
  7. round/progress.jsonl
  8. AAQ 对齐 charts/long_nav.png + short_nav.png + long_short_nav.png
  9. 因子诊断 charts/cumulative_ic.png + groups_nav.png + factor_distribution.png
 10. 时序诊断 charts/funnel.png + autocorrelation.png

rebalance_period 必须由调用方按 SPEC.7 显式传入, 用于回检 params.json 口径。

用法:
    .venv/bin/python3 agent/skills/factor/backtest/scripts/validate_artifacts.py \\
        factor/{user}/{name}/rounds/r{N} \\
        --rebalance-period 10 \\
        [--strict]

退出码: 0=PASS / 1=路径错 / 2=FAIL (有 ❌) / 3=PASS_WITH_WARN (有 ⚠️)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


REQUIRED_PARQUETS = (
    "processed_score.parquet",
    "coverage_series.parquet",
    "summary.parquet",
    "summary_by_year.parquet",
    "group_nav.parquet",
    "long_nav.parquet",
    "long_short_returns.parquet",
    "start_offset_long_nav.parquet",
    "ic_series.parquet",
    "cumulative_ic.parquet",
    "coverage.parquet",
    "drawdown.parquet",
    "barra_correlation.parquet",
    "autocorrelation.parquet",
    "group_summary.parquet",
)

SINGLE_MODE_SCORE_FILE = "score.parquet"
DUAL_BRANCHES = ("raw", "neutralized_industry_size")

REQUIRED_OTHER_FILES = (
    "factor_quick_check.json",
    "leakage_audit.json",
    "runtime_inputs.json",
    "preprocess_lineage.json",
    "FACTOR_REPORT.md",
    "params.json",
    "warnings.json",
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
    "charts/factor_distribution.png",
    "charts/autocorrelation.png",
)

REQUIRED_QC_FIELDS = (
    "ok", "metadata", "params", "summary",
    "statistics", "ic", "returns", "performance", "checks",
)
REQUIRED_METADATA_FIELDS = (
    "factor_code", "factor_name", "category", "version",
    "market", "frequency", "author", "description",
)


def _required_parquets_for(output_dir: Path) -> tuple[str, ...]:
    if (output_dir / SINGLE_MODE_SCORE_FILE).exists():
        return (SINGLE_MODE_SCORE_FILE, *REQUIRED_PARQUETS)
    return REQUIRED_PARQUETS


def check_output_dir(output_dir: Path, rebalance_period: int, *, factor_code: str, require_charts: bool = True) -> tuple[list, list]:
    fails: list[str] = []
    warns: list[str] = []

    skip_path = output_dir / "backtest_skipped.json"
    if skip_path.exists():
        for p in ("factor_quick_check.json", "runtime_inputs.json", "preprocess_lineage.json", "FACTOR_REPORT.md", "backtest_row.json"):
            if not (output_dir / p).exists():
                fails.append(f"[{factor_code}] skipped 分支缺 {p}")
        try:
            skip_payload = json.loads(skip_path.read_text(encoding="utf-8"))
            warns.append(f"[{factor_code}] skipped: {skip_payload.get('status')} {skip_payload.get('reason')}")
        except Exception as e:
            fails.append(f"[{factor_code}] backtest_skipped.json 解析失败: {e}")
        return fails, warns

    # 1-2. parquet 基础
    for p in _required_parquets_for(output_dir):
        f = output_dir / p
        if not f.exists():
            fails.append(f"[{factor_code}] 缺 {p}")

    params_path = output_dir / "params.json"
    if params_path.exists():
        try:
            params = json.loads(params_path.read_text(encoding="utf-8"))
            actual = int(params.get("rebalance_period", 0))
            if actual != int(rebalance_period):
                fails.append(
                    f"[{factor_code}] params.json rebalance_period={actual}, 预期 {rebalance_period}"
                )
        except Exception as e:
            fails.append(f"[{factor_code}] params.json 解析失败: {e}")

    # json + md
    for p in REQUIRED_OTHER_FILES:
        f = output_dir / p
        if not f.exists():
            fails.append(f"[{factor_code}] 缺 {p}")

    # 8-13. charts (run_backtest --no-charts 时跳过: PNG 是可选交付, 数据产物已在 parquet 里)
    charts_dir = output_dir / "charts"
    if not require_charts:
        pass
    elif not charts_dir.exists():
        fails.append(f"[{factor_code}] 缺 charts/ 目录")
    else:
        for p in REQUIRED_CHARTS:
            f = output_dir / p
            if not f.exists():
                fails.append(f"[{factor_code}] 缺 {p}")

    # factor_quick_check.json 8 字段深度校验
    qc_path = output_dir / "factor_quick_check.json"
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
        except Exception as e:
            fails.append(f"[{factor_code}] factor_quick_check.json 解析失败: {e}")

    leakage_path = output_dir / "leakage_audit.json"
    if leakage_path.exists():
        try:
            leakage = json.loads(leakage_path.read_text(encoding="utf-8"))
            if leakage.get("status") == "FAIL":
                fails.append(f"[{factor_code}] leakage_audit FAIL: {leakage.get('findings', [])}")
        except Exception as e:
            fails.append(f"[{factor_code}] leakage_audit.json 解析失败: {e}")

    runtime_path = output_dir / "runtime_inputs.json"
    if runtime_path.exists():
        try:
            runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
            mode = str(runtime.get("training_mode") or "none").lower()
            if mode == "inference_only" and not runtime.get("artifact_inputs"):
                fails.append(f"[{factor_code}] runtime_inputs.json training_mode=inference_only 但缺 artifact_inputs")
        except Exception as e:
            fails.append(f"[{factor_code}] runtime_inputs.json 解析失败: {e}")

    lineage_path = output_dir / "preprocess_lineage.json"
    if lineage_path.exists():
        try:
            lineage = json.loads(lineage_path.read_text(encoding="utf-8"))
            for key in ("factor_stage", "backtest_stage", "duplicate_check"):
                if key not in lineage:
                    fails.append(f"[{factor_code}] preprocess_lineage.json 缺 {key!r}")
            duplicate_check = lineage.get("duplicate_check")
            if duplicate_check and duplicate_check != "PASS":
                warns.append(f"[{factor_code}] preprocess duplicate_check={duplicate_check}: {lineage.get('duplicates', [])}")
        except Exception as e:
            fails.append(f"[{factor_code}] preprocess_lineage.json 解析失败: {e}")

    return fails, warns


def check_factor_dir(factor_dir: Path, rebalance_period: int, *, branch_mode: str, require_charts: bool = True) -> tuple[list, list]:
    if branch_mode == "raw-neutralized":
        fails: list[str] = []
        warns: list[str] = []
        for branch in DUAL_BRANCHES:
            output_dir = factor_dir / branch
            if not output_dir.exists():
                fails.append(f"[{factor_dir.name}/{branch}] 缺分支目录")
                continue
            sub_fails, sub_warns = check_output_dir(output_dir, rebalance_period, factor_code=f"{factor_dir.name}/{branch}", require_charts=require_charts)
            fails.extend(sub_fails)
            warns.extend(sub_warns)
        return fails, warns
    return check_output_dir(factor_dir, rebalance_period, factor_code=factor_dir.name, require_charts=require_charts)


def check_round_dir(round_dir: Path, rebalance_period: int, *, branch_mode: str, require_charts: bool = True, only: str = "") -> tuple[list, list]:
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
    if not (round_dir / "progress.jsonl").exists():
        fails.append("缺 round/progress.jsonl")

    # factors/ 目录
    factors_dir = round_dir / "factors"
    if not factors_dir.exists():
        fails.append("缺 round/factors/ 目录")
        return fails, warns
    if not (factors_dir / "_summary.csv").exists():
        warns.append("缺 round/factors/_summary.csv (多 Factor 横向汇总)")

    # 每个 factor 子目录
    factor_subdirs = sorted([p for p in factors_dir.iterdir() if p.is_dir() and (not only or only in p.name)])
    if not factor_subdirs:
        fails.append("round/factors/ 下无任何 Factor 子目录")
        return fails, warns

    for fd in factor_subdirs:
        sub_fails, sub_warns = check_factor_dir(fd, rebalance_period, branch_mode=branch_mode, require_charts=require_charts)
        fails.extend(sub_fails)
        warns.extend(sub_warns)

    return fails, warns


def main() -> None:
    parser = argparse.ArgumentParser(description="backtest score+analysis 产物强制回检")
    parser.add_argument("round_dir", help="round 目录 (rounds/r{N})")
    parser.add_argument("--rebalance-period", type=int, required=True,
                        help="SPEC.7 声明的 rebalance_period")
    parser.add_argument("--strict", action="store_true",
                        help="WARN 也算失败")
    parser.add_argument("--backtest-branches", default="single", choices=["single", "raw-neutralized"],
                        help="raw-neutralized 时校验每个 factor 下 raw/ 与 neutralized_industry_size/ 两个分支")
    parser.add_argument("--no-charts", action="store_true",
                        help="跳过 charts/*.png 检查 (配合 run_backtest.py --no-charts; 数据产物仍全检)")
    parser.add_argument("--only", default="",
                        help="只校验 factor_code 含此子串的因子目录 (同一 round 内只跑了部分因子时用)")
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    print(f"=== validate_artifacts — {round_dir} (rebalance_period={args.rebalance_period}) ===")
    fails, warns = check_round_dir(round_dir, args.rebalance_period, branch_mode=args.backtest_branches,
                                   require_charts=not args.no_charts, only=args.only)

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
