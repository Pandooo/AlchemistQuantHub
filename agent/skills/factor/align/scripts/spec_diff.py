#!/usr/bin/env python3
"""spec_diff.py — 走 FactorRunner 跑真实因子值, 与 SPEC §4 预期表对比

P1 落点: 因子值计算走 FactorRunner, 对比阶段不重算.
区别 run_checkpoints.py: 后者跑短期 dry-run 检验合规, 本脚本跑全期 + 对比 SPEC §4 预期区间.

对比维度:
  - IC mean / ICIR (vs SPEC §4 '预期 IC 均值', '预期 IC_IR')
  - 多空年化 / Sharpe / max_dd (vs SPEC §4 '预期多空年化', '预期多空 Sharpe', '预期最大回撤')
  - 多头年化超额 (vs SPEC §4 '预期多头年化超额')

输出: spec_diff_report.json + markdown 表格 (within / above / below 判定)

用法:
    .venv/bin/python3 agent/plugins/auto-factor/skills/construct/scripts/spec_diff.py \\
        factor/research/{user}/{name} \\
        [--start 2014-01-01] [--end 2024-12-31]

退出码: 0=全部 within / 1=路径错 / 2=load Factor 失败 / 3=核心指标 below 下界
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[5]  # agent/skills/factor/<skill>/scripts/x.py → AQH root
sys.path.insert(0, str(ROOT))

# ★ 全部用 quant_core.factor 顶层 API
from quant_core.factor import (
    BaseFactor,
    FactorRunner,
    load_factor_classes,
    validate_factor,
)


# SPEC §4 预期表关键词 → metric 名映射 + 单位
EXPECT_PATTERNS = [
    # (label_pattern, metric_key, value_extractor)
    (r"预期\s*IC\s*均值", "ic_mean_pct", r"([+-]?\d+\.?\d*)\s*%?\s*[~～-]\s*([+-]?\d+\.?\d*)\s*%"),
    (r"预期\s*IC[_\s]*IR", "ic_ir", r"([+-]?\d+\.?\d*)\s*[~～-]\s*([+-]?\d+\.?\d*)"),
    (r"预期\s*多空\s*年化", "ls_ann_pct", r"([+-]?\d+\.?\d*)\s*%?\s*[~～-]\s*([+-]?\d+\.?\d*)\s*%"),
    (r"预期\s*多空\s*Sharpe", "ls_sharpe", r"([+-]?\d+\.?\d*)\s*[~～-]\s*([+-]?\d+\.?\d*)"),
    (r"预期\s*最大回撤", "max_dd_pct", r"([+-]?\d+\.?\d*)\s*%?\s*[~～-]\s*([+-]?\d+\.?\d*)\s*%"),
    (r"预期\s*多头\s*年化超额", "long_excess_pct", r"([+-]?\d+\.?\d*)\s*%?\s*[~～-]\s*([+-]?\d+\.?\d*)\s*%"),
]


def extract_spec_expectations(spec_md: str) -> dict[str, tuple[float, float]]:
    """从 SPEC §4 预期表提取 metric 区间, 返回 {metric_key: (low, high)}."""
    expects: dict[str, tuple[float, float]] = {}
    for label_re, key, val_re in EXPECT_PATTERNS:
        for line in spec_md.splitlines():
            if re.search(label_re, line):
                m = re.search(val_re, line)
                if m:
                    low, high = float(m.group(1)), float(m.group(2))
                    if low > high:
                        low, high = high, low
                    expects[key] = (low, high)
                    break
    return expects


def compute_metrics_from_result(result, n_groups: int = 10) -> dict[str, float]:
    """从 FactorResult 抽核心 metrics → 与 SPEC 单位对齐 (% / 比值)."""
    metrics: dict[str, float] = {}
    # IC mean / IR (取最长 horizon, 通常 20d)
    if result.ic:
        horizons = sorted(result.ic.keys())
        h = horizons[-1]
        ic_series = pd.Series(result.ic[h].get("ic_series", []))
        if not ic_series.empty and not ic_series.isna().all():
            metrics["ic_mean_pct"] = float(ic_series.mean() * 100)
        metrics["ic_ir"] = float(result.ir.get(h, np.nan))

    # 分组 spread → 多空年化 / Sharpe
    if result.groups:
        horizons = sorted(result.groups.keys())
        h = horizons[-1]
        navs = result.groups[h].get("group_navs")
        if navs is not None:
            navs_df = pd.DataFrame(navs) if not isinstance(navs, pd.DataFrame) else navs
            if not navs_df.empty:
                # 假设 col 0 是组0 (因子最大), col -1 是组9 (因子最小)
                top_nav = navs_df.iloc[:, 0]
                bot_nav = navs_df.iloc[:, -1]
                # 多空净值 (相对)
                ls_nav = top_nav / bot_nav
                # 收益序列
                if len(ls_nav) > 1:
                    ls_ret = ls_nav.pct_change().dropna()
                    n_days = len(ls_ret)
                    cum = ls_nav.iloc[-1] / ls_nav.iloc[0] - 1
                    ann = (1 + cum) ** (252 / max(n_days, 1)) - 1
                    metrics["ls_ann_pct"] = float(ann * 100)
                    if ls_ret.std() > 0:
                        metrics["ls_sharpe"] = float(ls_ret.mean() / ls_ret.std() * np.sqrt(252))
                    # max_dd
                    dd = ls_nav / ls_nav.cummax() - 1
                    metrics["max_dd_pct"] = float(dd.min() * 100)

                # 多头超额 (top - benchmark; 简化为 top - 等权全组)
                bench_nav = navs_df.mean(axis=1)
                if len(top_nav) > 1 and len(bench_nav) > 1:
                    top_ret = top_nav.pct_change().dropna()
                    bench_ret = bench_nav.pct_change().dropna()
                    excess = (top_ret - bench_ret).dropna()
                    if len(excess) > 0:
                        ann_exc = (1 + excess).prod() ** (252 / len(excess)) - 1
                        metrics["long_excess_pct"] = float(ann_exc * 100)

    return metrics


def judge_metric(actual: float, low: float, high: float) -> str:
    """判定 actual 在 [low, high] 范围内: within / below / above."""
    if pd.isna(actual):
        return "N/A"
    if actual < low:
        return "below"
    if actual > high:
        return "above"
    return "within"


def main() -> None:
    parser = argparse.ArgumentParser(description="走 FactorRunner 跑全期, 与 SPEC §4 预期对比")
    parser.add_argument("factor_dir", help="因子目录 (含 SPEC.md + exploration/factor.py)")
    parser.add_argument("--start", default=None, help="回测起 (默认 SPEC §4)")
    parser.add_argument("--end", default=None, help="回测止")
    parser.add_argument("--horizons", type=int, nargs="+", default=[1, 5, 20])
    parser.add_argument("--n-groups", type=int, default=10)
    parser.add_argument("--universe", default=None)
    args = parser.parse_args()

    factor_dir = Path(args.factor_dir)
    if not factor_dir.is_absolute():
        factor_dir = ROOT / factor_dir
    spec_path = factor_dir / "SPEC.md"
    factor_py = factor_dir / "exploration" / "factor.py"

    if not spec_path.exists() or not factor_py.exists():
        print(f"❌ 缺文件: SPEC={spec_path.exists()} factor.py={factor_py.exists()}", file=sys.stderr)
        sys.exit(1)

    spec_md = spec_path.read_text(encoding="utf-8")
    expects = extract_spec_expectations(spec_md)
    print(f"=== SPEC §4 预期区间 ({len(expects)} 项) ===")
    for k, (lo, hi) in expects.items():
        print(f"  {k}: [{lo}, {hi}]")

    # ★ 多因子模式: load_factor_classes 取所有 BaseFactor 子类
    try:
        factor_classes = load_factor_classes(factor_py)
    except Exception as e:
        print(f"❌ load Factor 失败: {e}", file=sys.stderr)
        sys.exit(2)

    source_code = factor_py.read_text(encoding="utf-8")
    # validate_factor 全部类
    all_errs: list[str] = []
    for cls in factor_classes:
        errs = validate_factor(source_code, cls)
        if errs:
            all_errs.extend([f"[{cls.__name__}] {e}" for e in errs])
    if all_errs:
        print(f"❌ validate_factor FAIL ({len(all_errs)} 项):", file=sys.stderr)
        for e in all_errs:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(2)

    print(f"\n=== 多因子 spec_diff ({len(factor_classes)} 类) ===")
    runner = FactorRunner()
    per_factor_diff: dict[str, dict] = {}
    n_below_total = 0
    for cls in factor_classes:
        print(f"\n--- 跑 {cls.factor_code} ({cls.__name__}) ---")
        try:
            runner.run(
                factor=cls,
                start=args.start or "",
                end=args.end or "",
                universe=args.universe,
                horizons=tuple(args.horizons),
                n_groups=args.n_groups,
                save_cache=True,
                caller="spec_diff",
            )
        except Exception as e:
            print(f"  ❌ FactorRunner.run() 失败: {type(e).__name__}: {e}", file=sys.stderr)
            per_factor_diff[cls.factor_code] = {"error": f"{type(e).__name__}: {e}"}
            continue
        result = runner.last_result
        if result is None:
            per_factor_diff[cls.factor_code] = {"error": "last_result 为空"}
            continue
        actual = compute_metrics_from_result(result, n_groups=args.n_groups)
        rows = []
        n_below = 0
        for key, (lo, hi) in expects.items():
            act = actual.get(key, np.nan)
            verdict = judge_metric(act, lo, hi)
            if verdict == "below":
                n_below += 1
            spec_str = f"[{lo}, {hi}]"
            act_str = f"{act:.3f}" if not pd.isna(act) else "N/A"
            flag = {"within": "✅", "above": "⬆️", "below": "⬇️", "N/A": "—"}[verdict]
            print(f"  {key:<18} {spec_str:<20} {act_str:<10} {flag} {verdict}")
            rows.append({"metric": key, "spec_low": lo, "spec_high": hi, "actual": act, "verdict": verdict})
        n_below_total += n_below
        per_factor_diff[cls.factor_code] = {
            "factor_class": cls.__name__,
            "frequency": cls.frequency,
            "actual_metrics": actual,
            "comparison": rows,
            "n_within": sum(1 for r in rows if r['verdict'] == 'within'),
            "n_below": n_below,
        }

    # 汇总
    print(f"\n=== 多因子汇总 ({len(factor_classes)} 类) ===")
    for code, d in per_factor_diff.items():
        if "error" in d:
            print(f"  {code}: ❌ {d['error']}")
        else:
            print(f"  {code}: {d['n_within']}/{len(d['comparison'])} within, {d['n_below']} below 下界")

    out_path = factor_dir / "exploration" / "spec_diff_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({
        "n_factor_classes": len(factor_classes),
        "spec_expectations": {k: list(v) for k, v in expects.items()},
        "per_factor": per_factor_diff,
        "summary": f"{n_below_total} below 下界跨 {len(factor_classes)} 类",
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n📋 已落 {out_path}")

    sys.exit(0 if n_below_total == 0 else 3)


if __name__ == "__main__":
    main()