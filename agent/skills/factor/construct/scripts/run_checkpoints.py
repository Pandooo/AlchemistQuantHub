#!/usr/bin/env python3
"""run_checkpoints.py — construct 阶段 CP0-2 smoke 校验

★ 新边界 (sync /auto-factor:construct §4.4):
  construct 阶段**不跑**全区间 FactorRunner (那是 backtest Phase A 的硬任务).
  这里只跑 3 个 smoke 级 CP — 验证代码合规 + 数据可加载 + calc 跑通 5 bar.

  CP0 validate_factor: AST 静态扫描 (8 字段 / calc 签名 / DISALLOWED imports / .shift 负数 / bfill / merge)
  CP1 数据 dry-load:  对每个 dependency, MatrixAdapter.get_matrix 取 5 bar 验 shape > 0 + universe 覆盖
  CP2 5-bar smoke:    FactorRunner 短区间 (≤ 10 bar) 跑通, factor_values 非空 + 横截面 std≠0

  ★ 不验: 数值是否对 / IC 是否高 / 分组是否单调 — 归 backtest Phase A.

用法:
    .venv/bin/python3 agent/skills/factor/construct/scripts/run_checkpoints.py \\
        factor/research/{user}/{name} \\
        [--smoke-bars 5]

退出码: 0=3/3 PASS / 1=因子目录不存在 / 2=load Factor 失败 / 3=有 FAIL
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
from quant_core.factor.runner import _parse_spec_dates


def _infer_smoke_window(
    factor_cls: type[BaseFactor],
    spec_path: Path,
    smoke_bars: int,
) -> tuple[str, str]:
    """用 dependencies 可用交易日推断短区间, 避免 construct 阶段跑完整 SPEC."""
    spec_start, spec_end = _parse_spec_dates(spec_path)
    requested_start = spec_start or ""
    requested_end = spec_end or ""

    try:
        from quant_core.data.adapter.matrix_query import MatrixAdapter
        adapter = MatrixAdapter()
        common: set[str] | None = None
        for dep in factor_cls.dependencies:
            if getattr(dep, "intraday_1min", False):
                continue
            df = adapter.get_matrix(dep.field, warn_stale=False)
            idx = [pd.Timestamp(v).strftime("%Y-%m-%d") for v in df.index]
            if requested_start:
                idx = [d for d in idx if d >= requested_start]
            if requested_end:
                idx = [d for d in idx if d <= requested_end]
            idx_set = set(idx)
            common = idx_set if common is None else common & idx_set
        dates = sorted(common or [])
        if dates:
            n = max(int(smoke_bars), 1)
            max_window = max(
                (int(getattr(dep, "window", 1)) for dep in factor_cls.dependencies),
                default=1,
            )
            start_pos = min(max(max_window - 1, 0), len(dates) - 1)
            end_pos = min(start_pos + n - 1, len(dates) - 1)
            return dates[start_pos], dates[end_pos]
    except Exception:
        pass

    start = requested_start or pd.Timestamp.today().strftime("%Y-%m-%d")
    dates = pd.bdate_range(start=start, periods=max(int(smoke_bars), 1))
    return dates[0].strftime("%Y-%m-%d"), dates[-1].strftime("%Y-%m-%d")


def cp1_dry_load(result, factor_cls, errors: list, warns: list) -> str:
    """数据加载 dry-load: shape > 0 + universe 覆盖 + 非全 NaN."""
    fv = result.factor_values
    if fv is None or fv.empty:
        errors.append(f"CP1 factor_values 为空 (dependencies 全部 load 失败)")
        return "FAIL"
    n_dates, n_symbols = fv.shape
    if n_dates < 1:
        errors.append(f"CP1 factor_values 日期数 {n_dates} < 1")
        return "FAIL"
    if n_symbols < 10:
        warns.append(f"CP1 universe 覆盖偏低: {n_symbols} symbols")
    non_null_rate = fv.notna().mean().mean()
    if non_null_rate < 0.5:
        warns.append(f"CP1 非空覆盖率偏低: {non_null_rate*100:.1f}%")
    return f"PASS (shape={fv.shape}, non_null={non_null_rate*100:.1f}%)"


def cp2_smoke_calc(result, factor_cls, errors: list, warns: list) -> str:
    """5-bar smoke calc: 横截面 std≠0 + null% < 100%."""
    fv = result.factor_values
    cs_std = fv.std(axis=1)
    if (cs_std == 0).all():
        errors.append(f"CP2 因子横截面 std 全为 0 (常数因子 — calc 退化)")
        return "FAIL"
    null_pct = fv.isna().mean().mean() * 100
    if null_pct >= 100:
        errors.append(f"CP2 factor_values 全 NaN (calc 实现异常)")
        return "FAIL"
    if (cs_std == 0).mean() > 0.5:
        warns.append(f"CP2 {(cs_std == 0).mean()*100:.0f}% 日期横截面 std=0")
    fv_mean, fv_std = fv.stack().mean(), fv.stack().std()
    return f"PASS (cs_std avg={cs_std.mean():.4f}, null%={null_pct:.1f}, mean={fv_mean:.4f}, std={fv_std:.4f})"


def main() -> None:
    parser = argparse.ArgumentParser(description="construct 阶段 CP0-2 smoke 校验 (不跑全区间)")
    parser.add_argument("factor_dir", help="因子目录路径 (含 exploration/factor.py)")
    parser.add_argument("--smoke-bars", type=int, default=5,
                        help="CP2 smoke 区间 bar 数 (默认 5; FactorRunner 自动从 SPEC start 起取首 N bar)")
    parser.add_argument("--universe", default=None, help="universe 名 (留空=全市场)")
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
    print(f"=== run_checkpoints — factor.py 含 {len(factor_classes)} 个 Factor 类 (CP0-2 smoke) ===")
    print(f"  factor.py: {factor_py}")
    print(f"  smoke bars: {args.smoke_bars}")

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

    # 逐类跑 CP1-2 (smoke 短区间)
    per_factor_results: dict[str, dict] = {}
    runner = FactorRunner()
    for cls in factor_classes:
        print(f"\n--- 跑 {cls.factor_code} ({cls.__name__}) ---")
        print(f"  frequency: {cls.frequency or '(default=D)'}")
        print(f"  deps: {[d.field if hasattr(d, 'field') else d for d in cls.dependencies]}")
        smoke_start, smoke_end = _infer_smoke_window(cls, factor_dir / "SPEC.md", args.smoke_bars)
        print(f"  smoke window: {smoke_start} ~ {smoke_end}")
        try:
            # ★ smoke 模式: 极短区间 (smoke_bars 个 bar) + save_cache=False
            runner.run(
                factor=cls,
                start=smoke_start,
                end=smoke_end,
                universe=args.universe,
                horizons=(1,),                    # 仅占位; CP3/CP4 已删除, IC/groups 不再验
                n_groups=5,                       # 占位
                save_cache=False,
                replay=False,
                spec_md_path=factor_dir / "SPEC.md",  # 让 FactorRunner 解析 §2.1 start/end_date_repro
                caller="construct_smoke",
            )
        except Exception as e:
            print(f"  ❌ FactorRunner.run() smoke 失败: {type(e).__name__}: {e}", file=sys.stderr)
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
            "CP1_dry_load": cp1_dry_load(result, cls, errs, wrns),
            "CP2_smoke_calc": cp2_smoke_calc(result, cls, errs, wrns),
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
    print(f"\n=== 多因子 CP1-2 汇总 ({len(factor_classes)} 类) ===")
    print(f"{'factor_code':<35} {'CP1':<8} {'CP2':<8}")
    for code, r in per_factor_results.items():
        cps = r.get("checkpoints", {})
        line = f"{code:<35}"
        for k in ["CP1_dry_load", "CP2_smoke_calc"]:
            v = cps.get(k, "N/A")
            mark = "✅" if v.startswith("PASS") else ("⚠️" if v.startswith("WARN") else "❌")
            line += f" {mark:<7}"
        print(f"  {line}")
    print(f"\n总判定: {total_pass} PASS, {total_fail} FAIL, {total_warn} WARN (跨 {len(factor_classes)} 类)")
    print(f"\n★ 注: 因子值 / IC / 分组 / 8 字段产物归 /auto-factor:backtest Phase A.")

    # 落 _checkpoints.json
    out_path = factor_dir / "exploration" / "_checkpoints.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({
        "factor.py": str(factor_py.relative_to(ROOT) if factor_py.is_relative_to(ROOT) else factor_py),
        "n_factor_classes": len(factor_classes),
        "smoke_bars": args.smoke_bars,
        "per_factor": per_factor_results,
        "summary": f"{total_pass} PASS / {total_fail} FAIL / {total_warn} WARN 跨 {len(factor_classes)} 类 (CP0-2 smoke)",
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n📋 已落 {out_path}")

    sys.exit(0 if total_fail == 0 else 3)


if __name__ == "__main__":
    main()
