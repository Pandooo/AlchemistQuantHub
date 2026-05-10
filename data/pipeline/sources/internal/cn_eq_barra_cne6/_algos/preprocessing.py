"""
Barra CNE6 数据预处理流程。

执行顺序 📖上篇p9-12:
  原始描述变量 → ①去极值 → ②标准化 → ③缺失值填充
  → ④等权合成(描述变量→风格因子) → ⑤再标准化 → ⑥正交化
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from .algo_config import (
    OUTLIER_N_MAD, OUTLIER_SKIP, STYLE_DESCRIPTORS,
    LT_FACTORS, TRADING_FACTORS, NEGATE_IN_CATEGORY, CATEGORY_WEIGHTS,
)


# ── ① 去极值 (MAD) 📖上篇p9 ──────────────────────────

def winsorize_mad_barra(
    signal: pd.DataFrame,
    n_mad: float = OUTLIER_N_MAD,
) -> pd.DataFrame:
    """Barra MAD 去极值: median ± n_mad × MAD

    注意: 不乘 1.4826 (与 qlib.winsorize_mad 不同)。
    原文 📖上篇p8: "上下限取为5倍的绝对偏差中位数"。
    """
    med = signal.median(axis=1)
    mad = signal.sub(med, axis=0).abs().median(axis=1)
    threshold = n_mad * mad
    lower = med - threshold
    upper = med + threshold
    clipped = signal.clip(lower=lower, upper=upper, axis=0)
    # MAD == 0 的行保持原值
    no_var = mad < 1e-10
    if no_var.any():
        clipped.loc[no_var] = signal.loc[no_var]
    return clipped


# ── ② 标准化 📖上篇p9 ────────────────────────────────

def standardize_barra(
    signal: pd.DataFrame,
    circ_mv: pd.DataFrame,
) -> pd.DataFrame:
    """Barra 标准化: μ=市值加权均值, σ=等权标准差 📖上篇p9

    X_nk = (X_nk^raw - μ_k) / σ_k
    μ_k = Σ w_n · X_nk (自由流通市值加权)
    σ_k = std(X_nk) (等权)
    """
    from qlib.factors.neutralize import zscore_cap_weighted
    return zscore_cap_weighted(signal, circ_mv)


# ── ③ 缺失值填充 📖上篇p10 ───────────────────────────

def fill_missing_by_industry(
    signal: pd.DataFrame,
    industry_panel: pd.DataFrame,
) -> pd.DataFrame:
    """用所属行业(中信一级)的中位数填充缺失值 📖上篇p10

    向量化实现: 用 pandas groupby+transform 替代逐日 Python 循环。
    行为与原逐日版本完全一致:
      - NaN 行业的股票不填充 (groupby 自动跳过 NaN key)
      - 组内全 NaN 时不填充 (median=NaN, fillna 不动)

    Args:
        signal: (date × stock) 因子值
        industry_panel: (date × stock) 行业名称字符串, 由 build_industry_panel 预构建
    """
    ind = industry_panel.reindex(index=signal.index, columns=signal.columns)

    # 展开为长格式 (保留 NaN 值)
    val_long = signal.stack()
    ind_long = ind.stack()

    # 按 (日期, 行业) 分组计算中位数并广播回每行
    date_level = val_long.index.get_level_values(0)
    group_median = val_long.groupby([date_level, ind_long]).transform("median")

    # 仅填充 NaN 位置 (有行业分类且组内有非 NaN 值时才有效)
    filled = val_long.fillna(group_median)

    # 📖 M1 修复: 二次兜底 — 若行业全 NaN 或股票无行业, 用当日全市场中位数填充.
    # 再残余的 NaN (全日全市场都 NaN, 如 2015 年 Analyst Sentiment) 回到调用方处理.
    filled_panel = filled.unstack().reindex(index=signal.index, columns=signal.columns)
    day_median = filled_panel.median(axis=1)
    filled_panel = filled_panel.T.fillna(day_median).T

    return filled_panel


def build_industry_panel(
    dates: pd.DatetimeIndex,
    stocks: list[str],
    industry_map_fn,
) -> pd.DataFrame:
    """预构建行业分类面板 (date × stock) → industry_name.

    按月末采样行业映射 + ffill, 避免重复查询。
    """
    month_ends = dates.to_series().resample("ME").last().dropna().index
    panels = []
    for me_date in month_ends:
        ind_map = industry_map_fn(me_date)
        row = pd.Series({s: ind_map.get(s) for s in stocks}, name=me_date)
        panels.append(row)
    if not panels:
        return pd.DataFrame(index=dates, columns=stocks)
    me_panel = pd.DataFrame(panels)
    # ffill 到全部交易日
    return me_panel.reindex(dates, method="ffill")


# ── ④ 等权合成 ────────────────────────────────────────

def compose_style_factor(
    descriptors: dict[str, pd.DataFrame],
    factor_name: str,
    circ_mv: pd.DataFrame,
) -> pd.DataFrame:
    """将描述变量等权合成为风格因子 📖上篇p9

    1. 每个描述变量已独立做完去极值+标准化+缺失值填充
    2. 等权求和
    3. 合成后再标准化
    """
    desc_names = STYLE_DESCRIPTORS[factor_name]
    available = [descriptors[d] for d in desc_names if d in descriptors]

    if len(available) == 0:
        raise ValueError(f"No descriptors available for {factor_name}")

    if len(available) == 1:
        composed = available[0]
    else:
        # 等权平均
        stacked = np.stack([d.values for d in available], axis=0)
        with np.errstate(divide="ignore", invalid="ignore"):
            cnt = np.sum(~np.isnan(stacked), axis=0).astype(np.float64)
            composed_vals = np.where(cnt == 0, np.nan,
                                     np.nansum(stacked, axis=0) / np.maximum(cnt, 1))
        composed = pd.DataFrame(composed_vals, index=available[0].index,
                                columns=available[0].columns)

    # 合成后再标准化 📖上篇p9
    return standardize_barra(composed, circ_mv)


# ── ⑥ 正交化 📖上篇p9 ────────────────────────────────

def orthogonalize_factors(
    style_factors: dict[str, pd.DataFrame],
    circ_mv: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """按 SPEC 执行正交化。

    (1) Residual Volatility → [Beta, Size]
    (2) Long-Term Reversal → [Momentum]
    (3) Trading factors (INDMOM, Seasonality, STREV) → 全部16个 LT 因子
    """
    from qlib.factors.neutralize import orthogonalize, orthogonalize_multi

    result = dict(style_factors)  # shallow copy

    # 📖 T3 修复: Mid Capitalization 对 Size 加权回归正交
    # 原文附录p40: "MIDCAP = Size 因子的三次方, 对 LNCAP 加权回归正交, 取残差".
    # 之前只在 descriptors.calc_midcap 做 `lncap**3`, 但 orthogonalize_factors 里漏掉
    # 了对 Size 的正交化, 导致 MidCap 与 Size 高度共线 (CNE5 sizenl spearman 仅 0.5-0.6).
    # 此步必须早于 (1) Residual Volatility 正交化, 因为它依赖 Size 原值.
    if "Mid Capitalization" in result and "Size" in result:
        result["Mid Capitalization"] = orthogonalize(
            result["Mid Capitalization"],
            result["Size"],
            weights=circ_mv,
        )

    # (1) Residual Volatility 对 Beta, Size 正交 📖上篇p9
    if "Residual Volatility" in result and "Beta" in result and "Size" in result:
        result["Residual Volatility"] = orthogonalize_multi(
            result["Residual Volatility"],
            [result["Beta"], result["Size"]],
            weights=circ_mv,
        )

    # (2) Long-Term Reversal 对 Momentum 正交 📖上篇p9
    if "Long-Term Reversal" in result and "Momentum" in result:
        result["Long-Term Reversal"] = orthogonalize(
            result["Long-Term Reversal"],
            result["Momentum"],
            weights=circ_mv,
        )

    # (3) Trading Model 因子对全部 LT 因子正交 📖上篇p9
    # 跳过全 NaN 的 LT 因子 (如 DA 数据缺失导致 Earnings Quality 全 NaN)
    lt_frames = [result[f] for f in LT_FACTORS
                 if f in result and result[f].notna().any().any()]
    if lt_frames:
        for tf_name in TRADING_FACTORS:
            if tf_name in result:
                result[tf_name] = orthogonalize_multi(
                    result[tf_name],
                    lt_frames,
                    weights=circ_mv,
                )

    # 📖 M3 修复: 正交化会削弱截面 std (RV 降到 ~0.8, STREV ~0.9), 放大因子收益率.
    # 业内通用做法: 正交化后再做一次截面 z-score, 保证截面 std=1 稳定.
    for fname in list(result.keys()):
        result[fname] = standardize_barra(result[fname], circ_mv)

    return result


# ── 大类因子合成 📖上篇p13 ────────────────────────────

def compose_category_factors(
    style_factors: dict[str, pd.DataFrame],
    circ_mv: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """将风格因子加权合成为8个大类因子。"""
    category_factors = {}

    for cat_name, weights in CATEGORY_WEIGHTS.items():
        components = []
        total_weight = 0.0
        for factor_name, w in weights.items():
            if factor_name not in style_factors:
                continue
            f = style_factors[factor_name].copy()
            # 取反标记 📖上篇p13
            if factor_name in NEGATE_IN_CATEGORY:
                f = -f
            components.append(f * w)
            total_weight += w

        if not components or total_weight < 1e-10:
            continue

        stacked = np.stack([c.values for c in components], axis=0)
        composed_vals = np.nansum(stacked, axis=0)
        composed = pd.DataFrame(composed_vals, index=components[0].index,
                                columns=components[0].columns)

        # 大类因子也需标准化 📖上篇p9
        category_factors[cat_name] = standardize_barra(composed, circ_mv)

    return category_factors


# ── 完整预处理流水线 ──────────────────────────────────

def run_preprocessing_pipeline(
    raw_descriptors: dict[str, pd.DataFrame],
    circ_mv: pd.DataFrame,
    industry_map_fn,
    target_dates: pd.DatetimeIndex | None = None,
) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    """
    执行完整预处理流水线。

    Args:
        raw_descriptors: 原始描述变量 (可能包含完整历史)
        circ_mv: 流通市值
        industry_map_fn: callable(date) -> {ts_code: industry}
        target_dates: 仅对目标日期执行预处理 (加速)。None = 全部日期。

    Returns:
        (style_factors, category_factors)
        style_factors: {factor_name: (date × stock) DataFrame} 正交化后
        category_factors: {category_name: (date × stock) DataFrame}
    """
    processed_descriptors = {}

    # 裁剪到目标区间 (大幅减少预处理数据量)
    if target_dates is not None:
        raw_trimmed = {k: v.reindex(target_dates) for k, v in raw_descriptors.items()}
        circ_mv_trimmed = circ_mv.reindex(target_dates)
    else:
        raw_trimmed = raw_descriptors
        circ_mv_trimmed = circ_mv

    # 预构建行业面板 (一次性, 所有描述变量共用)
    sample_key = next(iter(raw_trimmed))
    sample_df = raw_trimmed[sample_key]
    ind_panel = build_industry_panel(
        sample_df.index, sample_df.columns.tolist(), industry_map_fn)

    for desc_name, raw in raw_trimmed.items():
        # ① 去极值 (部分描述变量跳过)
        if desc_name in OUTLIER_SKIP:
            winsorized = raw
        else:
            winsorized = winsorize_mad_barra(raw)

        # ② 标准化
        standardized = standardize_barra(winsorized, circ_mv_trimmed)

        # ③ 缺失值填充
        filled = fill_missing_by_industry(standardized, ind_panel)

        processed_descriptors[desc_name] = filled

    # ④ 等权合成 + ⑤ 再标准化
    style_factors = {}
    for factor_name in list(STYLE_DESCRIPTORS.keys()):
        desc_names = STYLE_DESCRIPTORS[factor_name]
        available = {d: processed_descriptors[d] for d in desc_names
                     if d in processed_descriptors}
        if not available:
            continue
        style_factors[factor_name] = compose_style_factor(
            available, factor_name, circ_mv)

    # ⑥ 正交化
    style_factors = orthogonalize_factors(style_factors, circ_mv)

    # 大类因子合成
    category_factors = compose_category_factors(style_factors, circ_mv)

    return style_factors, category_factors
