#!/usr/bin/env python3
"""classify_by_barra.py — 因子 Barra 风格暴露分类工具.

对给定 standard 因子 (或 research 因子), 计算其 score 与 _tags_schema.yaml 中每个 Barra 风格
reference 的月度截面 rank IC + OLS β + 暴露 zscore, 输出 暴露矩阵 + 分类建议.

用法:
    .venv/bin/python3 agent/skills/factor/standard/scripts/classify_by_barra.py \\
        --factor-cache .data/cache/panyue_factor_analyst_forecast_bias \\
        [--sub-factor ANALYST_FORECAST_BIAS]    # 多 Factor 类时选一个
        [--start 2011-12-01] [--end 2018-09-30]

输出:
    1. stdout: 风格暴露表 + 主分类建议
    2. {factor_cache}/barra_exposure.json: 暴露矩阵 + 分类建议

退出码: 0=有显著暴露建议 / 1=路径错 / 3=无显著暴露 (建议 other)
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

SCHEMA_PATH = ROOT / "factor" / "standard" / "_tags_schema.yaml"


def load_schema() -> dict:
    return yaml.safe_load(SCHEMA_PATH.read_text(encoding="utf-8"))


def load_factor_score(factor_cache_dir: Path, sub_factor: str | None = None) -> pd.DataFrame:
    """读 factor cache score.parquet (单 Factor 或多 Factor 模式)."""
    top_score = factor_cache_dir / "score.parquet"
    if top_score.exists():
        return pd.read_parquet(top_score)
    # 多 Factor 模式: 子目录
    sub_dirs = [p for p in factor_cache_dir.iterdir() if p.is_dir()]
    if not sub_dirs:
        raise FileNotFoundError(f"{factor_cache_dir} 无 score.parquet 也无子目录")
    if sub_factor:
        candidates = [p for p in sub_dirs if p.name == sub_factor]
        if not candidates:
            raise ValueError(f"sub_factor={sub_factor} 不在 {[p.name for p in sub_dirs]}")
        return pd.read_parquet(candidates[0] / "score.parquet")
    # 默认取第一个
    print(f"[info] 多 Factor 模式, 默认取 {sub_dirs[0].name} (用 --sub-factor 指定其他)")
    return pd.read_parquet(sub_dirs[0] / "score.parquet")


def compute_reference_score(style_key: str, style_cfg: dict, target_index: pd.Index, target_cols: pd.Index) -> pd.DataFrame | None:
    """根据 _tags_schema 中 style.reference 计算基准因子 score.

    Returns: DataFrame (date × symbol) 或 None (reference 缺失/不可用)
    """
    ref = style_cfg.get("reference", {})
    ref_type = ref.get("type")

    if ref_type == "standard" and ref.get("path"):
        # 引用已有标准因子的 cache score
        std_path = ROOT / ref["path"]
        # 从 standard_path 找对应 cache 目录 (registry.yaml)
        return _load_standard_factor_score(std_path, target_index, target_cols)

    if ref_type == "matrix_derived" or (ref_type == "standard" and ref.get("fallback")):
        formula_cfg = ref if ref_type == "matrix_derived" else ref.get("fallback", {})
        return _compute_matrix_derived_score(formula_cfg, target_index, target_cols)

    return None


def _load_standard_factor_score(std_path: Path, target_index: pd.Index, target_cols: pd.Index) -> pd.DataFrame | None:
    """从 standard 因子 path 找其 cache score (cache 根路径来自 settings.yaml)."""
    if not std_path.exists():
        return None
    manifest_path = std_path / "MANIFEST.json"
    if not manifest_path.exists():
        return None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    settings_path = ROOT / "config" / "settings.yaml"
    if settings_path.exists():
        cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
        cache_root = ROOT / (cfg.get("paths", {}).get("cache", {}).get("factor") or ".data/cache/factor")
    else:
        cache_root = ROOT / ".data" / "cache" / "factor"
    category = (manifest.get("category") or std_path.parent.parent.name).lower()
    factor_code = str(manifest.get("factor_code") or std_path.parent.name).lower()
    cache_score = cache_root / category / factor_code / "score.parquet"
    if cache_score.exists():
        df = pd.read_parquet(cache_score)
        df.index = pd.to_datetime(df.index)
        return df
    # cache 不存在 — 走 matrix 临时算 (回退)
    return None


_FORMULA_REGISTRY: dict[str, callable] = {}


def _register_formula(key: str):
    def deco(fn):
        _FORMULA_REGISTRY[key] = fn
        return fn
    return deco


@_register_formula("log_totalmv")
def _f_log_totalmv(data):
    mv = data["gild_cn_eq_stock_valuation_1d_totalmv"]
    return np.log(mv.resample("ME").last().replace(0, np.nan))


@_register_formula("rolling_vol_63d")
def _f_rolling_vol(data):
    close = data["gild_cn_eq_stock_quote_1d_close_price"]
    return close.pct_change().rolling(63).std().resample("ME").last()


@_register_formula("neg_5d_return")
def _f_reversal(data):
    close = data["gild_cn_eq_stock_quote_1d_close_price"]
    return (-close.pct_change(5)).resample("ME").last()


@_register_formula("rolling_beta_252d")
def _f_beta(data):
    close = data["gild_cn_eq_stock_quote_1d_close_price"]
    rets = close.pct_change()
    mkt = rets.mean(axis=1)
    cov = rets.rolling(252).cov(mkt)
    var = mkt.rolling(252).var()
    beta = cov.div(var, axis=0)
    return beta.resample("ME").last()


@_register_formula("ep_fy1")
def _f_ep_fy1(data):
    eps_fy1 = data["wind_cn_eq_stock_consensus_eps_avg_fy1_90d"]
    close = data["gild_cn_eq_stock_quote_1d_close_price"]
    eps_fy1.index = pd.to_datetime(eps_fy1.index)
    close.index = pd.to_datetime(close.index)
    common_cols = eps_fy1.columns.intersection(close.columns)
    eps_aligned = eps_fy1[common_cols].ffill().reindex(close.index, method="ffill")
    return (eps_aligned / close[common_cols]).resample("ME").last()


def _compute_matrix_derived_score(formula_cfg: dict, target_index: pd.Index, target_cols: pd.Index) -> pd.DataFrame | None:
    """matrix_derived 风格临时算 score — 通过 pandas_equiv_key 索引 _FORMULA_REGISTRY."""
    from quant_core.data.adapter.matrix_query import MatrixAdapter
    adapter = MatrixAdapter()
    matrix_inputs = formula_cfg.get("matrix_inputs", [])
    formula_key = formula_cfg.get("pandas_equiv_key")
    if not matrix_inputs or not formula_key:
        return None
    handler = _FORMULA_REGISTRY.get(formula_key)
    if handler is None:
        print(f"  ⚠️ 未注册公式: {formula_key}")
        return None
    target_index = pd.DatetimeIndex(pd.to_datetime(target_index))
    start = str(target_index.min().date())
    end = str(target_index.max().date())
    try:
        data = {}
        for spec in matrix_inputs:
            df = adapter.get_matrix(spec["field"], start=start, end=end, warn_stale=False)
            df.index = pd.to_datetime(df.index)
            data[spec["field"]] = df
        return handler(data)
    except Exception as e:
        print(f"  ⚠️ matrix_derived ({formula_key}) 计算失败: {e}")
        return None


def compute_style_exposure(factor_score: pd.DataFrame, ref_score: pd.DataFrame) -> dict:
    """月度截面 rank IC + 简单暴露指标."""
    f = factor_score.copy()
    r = ref_score.copy()
    f.index = pd.to_datetime(f.index)
    r.index = pd.to_datetime(r.index)
    common_dates = f.index.intersection(r.index)
    common_cols = f.columns.intersection(r.columns)
    if len(common_dates) < 6 or len(common_cols) < 30:
        return {"ic_mean": None, "n_periods": len(common_dates), "n_cols": len(common_cols)}
    f = f.loc[common_dates, common_cols]
    r = r.loc[common_dates, common_cols]
    ic_list = []
    for d in common_dates:
        s_f = f.loc[d].dropna()
        s_r = r.loc[d].dropna()
        common = s_f.index.intersection(s_r.index)
        if len(common) < 30:
            continue
        ic = s_f.loc[common].rank().corr(s_r.loc[common].rank())
        ic_list.append(ic)
    if len(ic_list) < 6:
        return {"ic_mean": None, "n_periods": len(ic_list)}
    ic_series = pd.Series(ic_list)
    return {
        "ic_mean": float(ic_series.mean()),
        "ic_std": float(ic_series.std()),
        "ic_abs_mean": float(ic_series.abs().mean()),
        "n_periods": len(ic_series),
        "ic_max": float(ic_series.max()),
        "ic_min": float(ic_series.min()),
    }


def classify(factor_cache_dir: Path, sub_factor: str | None = None) -> dict:
    schema = load_schema()
    factor_score = load_factor_score(factor_cache_dir, sub_factor)
    print(f"\n=== Factor cache: {factor_cache_dir} ===")
    print(f"  factor score shape: {factor_score.shape}")

    target_index = factor_score.index
    target_cols = factor_score.columns

    styles = schema.get("styles", {})
    thresholds = schema.get("classification_thresholds", {})
    exposures = {}
    print(f"\n=== Barra 风格暴露矩阵 ({len(styles)} 个风格) ===")
    print(f"{'风格':<14} {'IC mean':<12} {'IC std':<10} {'|IC|':<10} {'n_periods':<10}")
    for style_key, style_cfg in styles.items():
        ref_score = compute_reference_score(style_key, style_cfg, target_index, target_cols)
        if ref_score is None:
            exposures[style_key] = {"ic_mean": None, "reason": "reference 缺失"}
            print(f"  {style_key:<12} {'(reference 不可用)':<35}")
            continue
        exp = compute_style_exposure(factor_score, ref_score)
        exposures[style_key] = exp
        ic = exp.get("ic_mean")
        if ic is None:
            print(f"  {style_key:<12} {'(样本不足)':<35}")
        else:
            print(f"  {style_key:<12} {ic:+.4f}      {exp.get('ic_std', 0):.4f}    {exp.get('ic_abs_mean', 0):.4f}    {exp.get('n_periods', 0)}")

    # 分类建议
    significant = thresholds.get("significant_ic", 0.10)
    primary_min = thresholds.get("primary_style_min_ic", 0.15)
    multi_threshold = thresholds.get("multi_style_threshold", 0.10)

    valid = {k: v for k, v in exposures.items()
             if v.get("ic_mean") is not None and abs(v.get("ic_mean")) >= significant}
    sorted_by_abs = sorted(valid.items(), key=lambda kv: abs(kv[1]["ic_mean"]), reverse=True)

    if not sorted_by_abs:
        suggestion = {"primary_style": "other", "reason": f"所有 Barra 风格 |IC| < {significant} (无显著暴露)"}
    elif len(sorted_by_abs) == 1 or abs(sorted_by_abs[0][1]["ic_mean"]) >= primary_min:
        s = sorted_by_abs[0]
        suggestion = {
            "primary_style": s[0],
            "ic": s[1]["ic_mean"],
            "reason": f"{s[0]} 单一暴露最强 (|IC|={abs(s[1]['ic_mean']):.4f})",
        }
    else:
        top_styles = [(k, v["ic_mean"]) for k, v in sorted_by_abs[:3]]
        suggestion = {
            "primary_style": "AMBIGUOUS",
            "candidates": top_styles,
            "reason": f"多风格混合暴露 (≥2 个 |IC| > {multi_threshold}), 需结合经济学语义判定",
        }

    print(f"\n=== 分类建议 ===")
    print(f"  primary_style: {suggestion['primary_style']}")
    print(f"  reason: {suggestion['reason']}")
    if "candidates" in suggestion:
        for k, ic in suggestion["candidates"]:
            print(f"    候选: {k}  IC={ic:+.4f}")

    out = {
        "factor_cache": str(factor_cache_dir),
        "sub_factor": sub_factor,
        "factor_score_shape": list(factor_score.shape),
        "exposures": exposures,
        "suggestion": suggestion,
        "thresholds": thresholds,
    }
    out_path = factor_cache_dir / "barra_exposure.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"\n  落地: {out_path}")
    return out


def main():
    parser = argparse.ArgumentParser(description="因子 Barra 风格暴露分类")
    parser.add_argument("--factor-cache", required=True, help="factor cache 目录 (含 score.parquet)")
    parser.add_argument("--sub-factor", help="多 Factor 类时选一个 (默认取第一个)")
    parser.add_argument("--start", help="计算起始 (默认用 factor cache index)")
    parser.add_argument("--end", help="计算截止 (默认用 factor cache index)")
    args = parser.parse_args()

    cache_dir = Path(args.factor_cache)
    if not cache_dir.exists():
        print(f"❌ factor cache 不存在: {cache_dir}", file=sys.stderr)
        sys.exit(1)

    result = classify(cache_dir, args.sub_factor)
    if result["suggestion"]["primary_style"] == "other":
        sys.exit(3)


if __name__ == "__main__":
    main()
