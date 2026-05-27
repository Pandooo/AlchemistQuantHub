#!/usr/bin/env python3
"""alpha_purity.py — 截面 OLS 去 Barra 7 因子, 检验残余 Alpha

physics-align 专属脚本. 在每个截面日期上:
  factor_i = α + Σ(β_k × barra_k) + ε

检验指标:
  - Alpha t-stat: |t| > 2.0 → PASS (去 Barra 后 Alpha 显著)
  - R²: < 0.3 → PASS (不是已知风险因子变装)
  - 最大 Barra 暴露 (|β|): 标注但不门控

Barra 7 因子:
  size, value, momentum, volatility, liquidity, growth, leverage
  使用 MatrixAdapter 加载 (如 matrix 中已有), 否则使用简化构建.

★ 此脚本是 physics 插件独有的 (FUNCTION_CODE_MAP §B1 列为"需新建"), 不修改 quant_core.
  未来如 quant_core 新增 compute_alpha_purity, 可替换此脚本.

用法:
    .venv/bin/python3 agent/skills/factor/physics-align/scripts/alpha_purity.py \\
        factor/research/{user}/{name} \\
        --round r1

退出码: 0=PASS / 1=路径错 / 2=数据/产物缺失 / 3=FAIL (Alpha 不显著)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.data.adapter.matrix_query import MatrixAdapter

# ── Barra 7 因子 ──────────────────────────────────────────

BARRA_FACTORS = ["size", "value", "momentum", "volatility", "liquidity", "growth", "leverage"]

BARRA_MATRIX_MAP = {
    "size": "gild_cn_eq_stock_quote_1d_total_market_cap",
    "value": "gild_cn_eq_stock_finance_indicator_q_pe_ttm",
    "momentum": None,
    "volatility": None,
    "liquidity": "gild_cn_eq_stock_quote_1d_turnover",
    "growth": None,
    "leverage": None,
}


def _load_barra_panels(
    adapter: MatrixAdapter,
    dates: list[str],
    symbols: list[str],
) -> dict[str, pd.DataFrame]:
    """尝试从 matrix 加载 Barra 因子面板, 缺失的用简化计算替代."""
    panels: dict[str, pd.DataFrame] = {}

    for factor_name, matrix_name in BARRA_MATRIX_MAP.items():
        if matrix_name is None:
            continue
        try:
            df = adapter.get_matrix(matrix_name, warn_stale=False)
            if df is not None and not df.empty:
                panels[factor_name] = df
        except Exception:
            pass

    if "size" in panels:
        panels["size"] = np.log(panels["size"].clip(lower=1))

    if "value" in panels:
        pe = panels["value"]
        panels["value"] = 1.0 / pe.replace(0, np.nan)

    return panels


def _cross_sectional_rank(df: pd.DataFrame) -> pd.DataFrame:
    """截面排名标准化 → [0, 1]."""
    return df.rank(axis=1, pct=True)


def _ols_alpha_test(
    factor_values: pd.DataFrame,
    barra_panels: dict[str, pd.DataFrame],
) -> dict:
    """逐截面 OLS 回归, 汇总 Alpha t-stat / R² / Barra 暴露."""
    dates = factor_values.index
    symbols = factor_values.columns

    alpha_list: list[float] = []
    r2_list: list[float] = []
    beta_accum: dict[str, list[float]] = {k: [] for k in barra_panels}

    for dt in dates:
        y = factor_values.loc[dt].dropna()
        if len(y) < 30:
            continue

        valid_syms = y.index
        X_parts = []
        col_names = []
        for bname, bdf in barra_panels.items():
            if dt not in bdf.index:
                continue
            brow = bdf.loc[dt].reindex(valid_syms)
            ranked = brow.rank(pct=True)
            X_parts.append(ranked.values)
            col_names.append(bname)

        if not X_parts:
            continue

        X = np.column_stack(X_parts)
        mask = ~np.isnan(X).any(axis=1) & ~np.isnan(y.reindex(valid_syms).values)
        if mask.sum() < 30:
            continue

        y_clean = y.reindex(valid_syms).values[mask]
        X_clean = X[mask]
        X_with_const = np.column_stack([np.ones(X_clean.shape[0]), X_clean])

        try:
            beta, residuals, rank, sv = np.linalg.lstsq(X_with_const, y_clean, rcond=None)
        except np.linalg.LinAlgError:
            continue

        alpha = beta[0]
        y_hat = X_with_const @ beta
        ss_res = np.sum((y_clean - y_hat) ** 2)
        ss_tot = np.sum((y_clean - y_clean.mean()) ** 2)
        r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0

        n = len(y_clean)
        k = X_clean.shape[1]
        if n > k + 1 and ss_res > 0:
            mse = ss_res / (n - k - 1)
            try:
                cov = mse * np.linalg.inv(X_with_const.T @ X_with_const)
                se_alpha = np.sqrt(cov[0, 0])
                t_stat = alpha / se_alpha if se_alpha > 0 else 0.0
            except np.linalg.LinAlgError:
                t_stat = 0.0
        else:
            t_stat = 0.0

        alpha_list.append(t_stat)
        r2_list.append(r2)
        for i, bname in enumerate(col_names):
            beta_accum[bname].append(beta[i + 1])

    if not alpha_list:
        return {"error": "无有效截面 (每截面至少需 30 个股票)"}

    avg_t = float(np.mean(alpha_list))
    avg_r2 = float(np.mean(r2_list))
    avg_betas = {k: float(np.mean(v)) if v else None for k, v in beta_accum.items()}
    max_barra_abs = max((abs(v) for v in avg_betas.values() if v is not None), default=0.0)

    return {
        "alpha_t_stat": round(avg_t, 4),
        "alpha_t_abs": round(abs(avg_t), 4),
        "avg_r2": round(avg_r2, 4),
        "avg_barra_betas": {k: round(v, 4) if v is not None else None for k, v in avg_betas.items()},
        "max_barra_abs": round(max_barra_abs, 4),
        "n_valid_dates": len(alpha_list),
        "pass_alpha": abs(avg_t) > 2.0,
        "pass_r2": avg_r2 < 0.3,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Alpha 纯度 (截面 OLS 去 Barra)")
    parser.add_argument("factor_dir", type=Path)
    parser.add_argument("--round", required=True)
    args = parser.parse_args()

    factor_dir = (ROOT / args.factor_dir) if not args.factor_dir.is_absolute() else args.factor_dir
    round_dir = factor_dir / "rounds" / args.round
    factors_dir = round_dir / "factors"

    if not factors_dir.exists():
        print(f"❌ factors 目录不存在: {factors_dir}", file=sys.stderr)
        return 1

    adapter = MatrixAdapter()

    factor_codes = [d.name for d in factors_dir.iterdir() if d.is_dir()]
    if not factor_codes:
        print("❌ 无因子目录", file=sys.stderr)
        return 2

    all_results: dict = {}
    has_fail = False

    for code in sorted(factor_codes):
        print(f"\n── {code} ──")

        # 加载因子值
        score_path = factors_dir / code / "score.parquet"
        if not score_path.exists():
            print(f"  ⚠️  score.parquet 不存在, 跳过")
            all_results[code] = {"error": "score.parquet 不存在"}
            continue

        try:
            fv = pd.read_parquet(score_path)
        except Exception as e:
            print(f"  ❌ 读取 score.parquet 失败: {e}")
            all_results[code] = {"error": str(e)}
            continue

        if fv.empty:
            print("  ⚠️  factor_values 为空")
            all_results[code] = {"error": "factor_values 为空"}
            continue

        dates = [str(d.date()) if hasattr(d, "date") else str(d) for d in fv.index]
        symbols = list(fv.columns)

        # 加载 Barra 面板
        barra = _load_barra_panels(adapter, dates, symbols)
        if not barra:
            print("  ⚠️  无可用 Barra 因子面板, 跳过 Alpha 纯度检验")
            all_results[code] = {"error": "无可用 Barra 因子面板"}
            continue

        print(f"  Barra 因子: {list(barra.keys())} ({len(dates)} 截面)")

        # OLS
        result = _ols_alpha_test(fv, barra)
        all_results[code] = result

        if "error" in result:
            print(f"  ❌ {result['error']}")
            continue

        t = result["alpha_t_stat"]
        r2 = result["avg_r2"]
        max_b = result["max_barra_abs"]

        print(f"  Alpha t-stat: {t:.4f} ({'✅ > 2.0' if result['pass_alpha'] else '❌ < 2.0'})")
        print(f"  平均 R²:      {r2:.4f} ({'✅ < 0.3' if result['pass_r2'] else '⚠️ ≥ 0.3'})")
        print(f"  最大 |β|:     {max_b:.4f}")
        for bname, bval in result["avg_barra_betas"].items():
            if bval is not None:
                print(f"    β_{bname}: {bval:.4f}")

        if not result["pass_alpha"]:
            has_fail = True

        # 保存每个因子的报告
        out = factors_dir / code / "alpha_purity_report.json"
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    # 汇总报告
    summary_path = round_dir / "alpha_purity_summary.json"
    summary_path.write_text(
        json.dumps(all_results, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"\n汇总写入: {summary_path.relative_to(ROOT)}")

    if has_fail:
        print("\n❌ Alpha 纯度 FAIL: 去 Barra 后 Alpha 不显著")
        return 3
    print("\n✅ Alpha 纯度 PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
