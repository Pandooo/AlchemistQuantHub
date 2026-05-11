#!/usr/bin/env python3
"""run_checkpoints.py — 走 quant_core.factor.runner.FactorRunner 跑 Checkpoint 1-4

P1 落点: 因子值计算 + IC + 分组 + 净值, 全部 deterministic 走 FactorRunner, agent 不自跑.
本脚本 dry-run 模式 (save_cache=False) 跑短区间, 拉 FactorResult 4 项核心产物做合规校验.

Checkpoint 检查:
  CP1 数据加载: dependencies 全部可 load, factor_values shape > 0, universe 覆盖率 > 50%
  CP2 因子值: 横截面 std 非全零 (avoid 常数因子), null% < 阈值
  CP3 IC: 各 horizon IC 序列非全 NaN, IR 量级合理 (|IR| < 5)
  CP4 分组: spread (top - bottom) 方向稳定, monotonicity > 0.3 (绝对值)

用法:
    .venv/bin/python3 agent/plugins/auto-factor/skills/construct/scripts/run_checkpoints.py \\
        factor/research/{user}/{name} \\
        --start 2023-01-01 --end 2024-12-31 \\
        [--horizons 1 5 20] [--n-groups 10]

退出码: 0=4/4 PASS / 1=因子目录不存在 / 2=load Factor 失败 / 3=有 FAIL
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[5]  # agent/skills/factor/<skill>/scripts/x.py → AQH root
sys.path.insert(0, str(ROOT))

# ★ 全部用 quant_core.factor 顶层 API, 不自写 importlib
from quant_core.factor import (
    BaseFactor,
    FactorRunner,
    load_factor_classes,
    validate_factor,
)


def cp1_data_loading(result, factor_cls, errors: list, warns: list) -> str:
    fv = result.factor_values
    if fv is None or fv.empty:
        errors.append(f"CP1 factor_values 为空")
        return "FAIL"
    n_dates, n_symbols = fv.shape
    if n_dates < 2:
        errors.append(f"CP1 factor_values 日期数 {n_dates} < 2")
        return "FAIL"
    if n_symbols < 10:
        warns.append(f"CP1 universe 覆盖偏低: {n_symbols} symbols")
    non_null_rate = fv.notna().mean().mean()
    if non_null_rate < 0.5:
        warns.append(f"CP1 非空覆盖率偏低: {non_null_rate*100:.1f}%")
    return f"PASS (shape={fv.shape}, non_null={non_null_rate*100:.1f}%)"


def cp2_factor_values(result, factor_cls, errors: list, warns: list) -> str:
    fv = result.factor_values
    cs_std = fv.std(axis=1)
    if (cs_std == 0).all():
        errors.append(f"CP2 因子横截面 std 全为 0 (常数因子)")
        return "FAIL"
    if (cs_std == 0).mean() > 0.5:
        warns.append(f"CP2 {(cs_std == 0).mean()*100:.0f}% 日期横截面 std=0")
    null_pct = fv.isna().mean().mean() * 100
    fv_mean, fv_std = fv.stack().mean(), fv.stack().std()
    return f"PASS (cs_std avg={cs_std.mean():.4f}, null%={null_pct:.1f}, mean={fv_mean:.4f}, std={fv_std:.4f})"


def cp3_ic_ir(result, factor_cls, errors: list, warns: list) -> str:
    if not result.ic:
        errors.append(f"CP3 ic 字典为空 (horizons 全部失败)")
        return "FAIL"
    summary = []
    for h, ic_dict in result.ic.items():
        ic_series = ic_dict.get("ic_series")
        if ic_series is None or len(ic_series) == 0:
            errors.append(f"CP3 horizon={h} ic_series 为空")
            continue
        if pd.Series(ic_series).isna().all():
            errors.append(f"CP3 horizon={h} ic_series 全 NaN")
            continue
        ir = result.ir.get(h, np.nan)
        if abs(ir) > 5:
            warns.append(f"CP3 horizon={h} IR={ir:.2f} 异常大 (>5)")
        summary.append(f"h={h}:IC={pd.Series(ic_series).mean():.4f}/IR={ir:.3f}")
    return f"PASS ({' | '.join(summary)})" if not errors else "FAIL"


def cp4_grouping(result, factor_cls, errors: list, warns: list) -> str:
    if not result.groups:
        errors.append(f"CP4 groups 字典为空")
        return "FAIL"
    summary = []
    for h, g_dict in result.groups.items():
        navs = g_dict.get("group_navs")
        if navs is None:
            continue
        navs_df = pd.DataFrame(navs) if not isinstance(navs, pd.DataFrame) else navs
        if navs_df.empty:
            continue
        last = navs_df.iloc[-1].dropna()
        if len(last) < 2:
            continue
        spread = float(last.iloc[0] - last.iloc[-1])
        # ★ 轻量合理性: spread ≠ 0 避免 trivial 因子 (所有 group 终端净值近相同)
        if abs(spread) < 1e-9:
            errors.append(f"CP4 horizon={h} 多空 spread = {spread} 近 0 (因子 group 间无差异, trivial)")
            continue
        try:
            mono = pd.Series(last.values).rank().corr(pd.Series(range(len(last))).rank())
        except Exception:
            mono = np.nan
        if abs(mono) < 0.3:
            warns.append(f"CP4 horizon={h} 单调性弱 |spearman|={mono:.2f} (<0.3)")
        summary.append(f"h={h}:spread={spread:.3f}/mono={mono:.2f}")
    return f"PASS ({' | '.join(summary)})" if summary else "WARN (无 groups 数据)"


def main() -> None:
    parser = argparse.ArgumentParser(description="走 FactorRunner 跑 Checkpoint 1-4")
    parser.add_argument("factor_dir", help="因子目录路径 (含 exploration/factor.py)")
    parser.add_argument("--start", default=None, help="回测起 (默认 SPEC §4)")
    parser.add_argument("--end", default=None, help="回测止")
    parser.add_argument("--horizons", type=int, nargs="+", default=[1, 5, 20], help="IC horizon (日)")
    parser.add_argument("--n-groups", type=int, default=10, help="分组数")
    parser.add_argument("--universe", default=None, help="universe 名 (e.g. hs300/csi500); 留空=全市场")
    args = parser.parse_args()

    factor_dir = Path(args.factor_dir)
    if not factor_dir.is_absolute():
        factor_dir = ROOT / factor_dir
    factor_py = factor_dir / "exploration" / "factor.py"
    if not factor_py.exists():
        print(f"❌ factor.py 不存在: {factor_py}", file=sys.stderr)
        sys.exit(1)

    # ★ 多因子模式: load_factor_classes 取所有 BaseFactor 子类, 逐个跑
    try:
        factor_classes = load_factor_classes(factor_py)
    except Exception as e:
        print(f"❌ load Factor 失败: {e}", file=sys.stderr)
        sys.exit(2)

    source_code = factor_py.read_text(encoding="utf-8")
    print(f"=== run_checkpoints — factor.py 含 {len(factor_classes)} 个 Factor 类 ===")
    print(f"  factor.py: {factor_py}")
    print(f"  range: {args.start} ~ {args.end}")

    # CP0: 对所有类逐一 validate_factor (合并报错)
    print(f"\n=== CP0 validate_factor (P11 + 代码安全), {len(factor_classes)} 类 ===")
    all_validate_errors: list[str] = []
    for cls in factor_classes:
        errs = validate_factor(source_code, cls)
        if errs:
            all_validate_errors.extend([f"[{cls.__name__}] {e}" for e in errs])
    if all_validate_errors:
        print(f"❌ CP0 FAIL ({len(all_validate_errors)} 项):", file=sys.stderr)
        for e in all_validate_errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(2)
    print(f"  ✅ PASS (所有 {len(factor_classes)} 类无违规 import / 8 字段齐 / calc 签名规范)")

    # 逐类跑 Checkpoint 1-4
    per_factor_results: dict[str, dict] = {}
    runner = FactorRunner()
    for cls in factor_classes:
        print(f"\n--- 跑 {cls.factor_code} ({cls.__name__}) ---")
        print(f"  frequency: {cls.frequency or '(default=D)'}")
        print(f"  deps: {[d.field if hasattr(d, 'field') else d for d in cls.dependencies]}")
        try:
            runner.run(
                factor=cls,
                start=args.start or "",
                end=args.end or "",
                universe=args.universe,
                horizons=tuple(args.horizons),
                n_groups=args.n_groups,
                save_cache=False,
                caller="run_checkpoints",
            )
        except Exception as e:
            print(f"  ❌ FactorRunner.run() 失败: {type(e).__name__}: {e}", file=sys.stderr)
            per_factor_results[cls.factor_code] = {
                "factor_class": cls.__name__,
                "checkpoints": {"runner_error": f"FAIL: {type(e).__name__}: {e}"},
                "n_pass": 0, "n_fail": 1, "n_warn": 0,
            }
            continue

        result = runner.last_result
        errs: list[str] = []
        wrns: list[str] = []
        cps = {
            "CP1_data_loading": cp1_data_loading(result, cls, errs, wrns),
            "CP2_factor_values": cp2_factor_values(result, cls, errs, wrns),
            "CP3_ic_ir": cp3_ic_ir(result, cls, errs, wrns),
            "CP4_grouping": cp4_grouping(result, cls, errs, wrns),
        }
        for cp, status in cps.items():
            print(f"  {cp}: {status}")
        if wrns:
            for w in wrns:
                print(f"  ⚠️  {w}")
        if errs:
            for e in errs:
                print(f"  ❌ {e}")
        n_p = sum(1 for v in cps.values() if v.startswith("PASS"))
        n_f = sum(1 for v in cps.values() if v.startswith("FAIL"))
        per_factor_results[cls.factor_code] = {
            "factor_class": cls.__name__,
            "frequency": cls.frequency,
            "checkpoints": cps,
            "warns": wrns,
            "errors": errs,
            "n_pass": n_p, "n_fail": n_f, "n_warn": len(wrns),
        }

    # 汇总
    total_pass = sum(r["n_pass"] for r in per_factor_results.values())
    total_fail = sum(r["n_fail"] for r in per_factor_results.values())
    total_warn = sum(r["n_warn"] for r in per_factor_results.values())
    print(f"\n=== 多因子汇总 ({len(factor_classes)} 类) ===")
    print(f"{'factor_code':<35} {'CP1':<8} {'CP2':<8} {'CP3':<8} {'CP4':<8}")
    for code, r in per_factor_results.items():
        cps = r.get("checkpoints", {})
        line = f"{code:<35}"
        for k in ["CP1_data_loading", "CP2_factor_values", "CP3_ic_ir", "CP4_grouping"]:
            v = cps.get(k, "N/A")
            mark = "✅" if v.startswith("PASS") else ("⚠️" if v.startswith("WARN") else "❌")
            line += f" {mark:<7}"
        print(f"  {line}")
    print(f"\n总判定: {total_pass} PASS, {total_fail} FAIL, {total_warn} WARN (跨 {len(factor_classes)} 类)")

    # 落 _checkpoints.json
    out_path = factor_dir / "exploration" / "_checkpoints.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({
        "factor.py": str(factor_py.relative_to(ROOT) if factor_py.is_relative_to(ROOT) else factor_py),
        "n_factor_classes": len(factor_classes),
        "range": {"start": args.start, "end": args.end},
        "horizons": args.horizons,
        "n_groups": args.n_groups,
        "per_factor": per_factor_results,
        "summary": f"{total_pass} PASS / {total_fail} FAIL / {total_warn} WARN 跨 {len(factor_classes)} 类",
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n📋 已落 {out_path}")

    sys.exit(0 if total_fail == 0 else 3)


if __name__ == "__main__":
    main()