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
    """江海版正交化: **只**对 MidCap 做 Size 正交, 其他一律不做.

    📖江海 p24 附录明确规定 MIDCAP 需对 Size 做加权回归正交, 其余因子
    (Residual Volatility/Long-Term Reversal/Trading) 江海原文未要求正交化 —
    这是江海 vs 国君最重要的方法论差异: 江海保留因子间的自然相关性,
    由 WLS 截面回归处理共线性.
    """
    from qlib.factors.neutralize import orthogonalize

    result = dict(style_factors)

    if "Mid Capitalization" in result and "Size" in result:
        result["Mid Capitalization"] = orthogonalize(
            result["Mid Capitalization"],
            result["Size"],
            weights=circ_mv,
        )

    # MidCap 正交后补一次截面标准化, 避免 std 偏离 1
    if "Mid Capitalization" in result:
        result["Mid Capitalization"] = standardize_barra(
            result["Mid Capitalization"], circ_mv)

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
    universe_mask: pd.DataFrame | None = None,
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

    # 江海流程 📖 p7-8 §2.1: 3MAD 去极值 → Z-Score 标准化 → 合成 → 市值加权标准化 → 截面中位数填充
    # (国君是 行业中位数填充 + 多层标准化 + 多处正交化, 江海更简洁)
    for desc_name, raw in raw_trimmed.items():
        # ① 3MAD 去极值 (OUTLIER_N_MAD=3)
        winsorized = winsorize_mad_barra(raw)

        # ② Z-Score 截面标准化 (市值加权均值 + 等权 std, 与国君公式相同)
        standardized = standardize_barra(winsorized, circ_mv_trimmed)

        # 江海在三级因子阶段不做缺失值填充, 等合成到一级后统一做截面中位数填充
        processed_descriptors[desc_name] = standardized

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

    # ⑥ 江海只对 MidCap 做 Size 正交 (其他因子不动)
    style_factors = orthogonalize_factors(style_factors, circ_mv)

    # ⑦ 江海 §2.1: 二级风格因子合成后做市值加权标准化 + 截面中位数填充
    # 🐛 v2→v3 修复: 只对 universe_mask=True (活跃上市) 的股票 NaN 填中位数,
    # 未上市期保留 NaN, 避免 factor_exposure 被伪数据污染
    for fname in list(style_factors.keys()):
        s = standardize_barra(style_factors[fname], circ_mv)
        if universe_mask is not None:
            m = universe_mask.reindex(index=s.index, columns=s.columns).fillna(False)
            # 只用活跃股算截面中位数 (未上市股的标准化 0 值不进入中位数)
            day_median = s.where(m).median(axis=1)
            filled = s.T.fillna(day_median).T
            # 未上市期强制 NaN (覆盖可能的填充)
            s = filled.where(m)
        else:
            day_median = s.median(axis=1)
            s = s.T.fillna(day_median).T
        style_factors[fname] = s

    # 大类因子合成 (江海: 二级等权合成一级)
    category_factors = compose_category_factors(style_factors, circ_mv)

    return style_factors, category_factors
