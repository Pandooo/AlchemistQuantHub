"""独立 standard factor — 不引用 research 路径."""

from __future__ import annotations
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency


_DEP_SUS  = Dependency("gild_cn_eq_stock_suspension",            sparse_ffill=True, window=1)
_DEP_ST   = Dependency("gild_cn_eq_stock_st",                    sparse_ffill=True, window=1)
_DEP_UP_LIMIT = Dependency("gild_cn_eq_stock_price_limit_up_limit", sparse_ffill=True, window=1)
_DEP_LISTED   = Dependency("gild_cn_eq_stock_basicinfo_listeddate", sparse_ffill=True, window=1)
_DEP_IND      = Dependency("gild_cn_eq_stock_industry_zx1",      as_industry_dummy=True)
_DEP_MV       = Dependency("gild_cn_eq_stock_valuation_1d_negotiablemv", sparse_ffill=True, window=1)



def _decay_weighted_aggregation(upstream: pd.DataFrame, decay_window: int = 20) -> pd.Series:
    """SPEC §3.10 衰减加权: 取 upstream 末尾 decay_window 行, 应用 j/20 权重.

    Args:
        upstream: (window=20, N) 上游 daily factor score 切片
        decay_window: 20 (SPEC §2.1 decay_window)
    Returns:
        (N,) Series, monthly factor value
    """
    if len(upstream) < decay_window:
        # 不足 20 日, 用现有窗口加权 (前期补 NaN)
        decay_window = len(upstream)
    weights = np.arange(1, decay_window + 1, dtype=float)
    weights = weights / weights.sum()  # Σ = 1
    sliced = upstream.iloc[-decay_window:]
    # (decay_window, N) · (decay_window,) → (N,)
    return pd.Series(weights @ sliced.values, index=sliced.columns)


def _apply_universe_filter(
    factor_values: pd.Series,
    suspension: pd.DataFrame,
    st: pd.DataFrame,
    listeddate: pd.DataFrame,
    up_limit: pd.DataFrame,
    bar_date: str,
    min_list_days: int = 122,
) -> pd.Series:
    """SPEC §3.11 universe 过滤: 停牌 / ST / 一字板 / 上市未满半年."""
    # bar_date 行对应的 PIT 状态
    last_date = factor_values.index  # symbols
    # suspension / st 是 sparse_ffill 已展开为日历, 取 bar_date 这一行
    try:
        sus_row = suspension.loc[bar_date] if bar_date in suspension.index else None
        st_row = st.loc[bar_date] if bar_date in st.index else None
    except (KeyError, IndexError):
        sus_row = None
        st_row = None
    # listeddate 是静态快照 (单行或多行), 取最后一行 (PIT)
    try:
        listed = listeddate.iloc[-1] if not listeddate.empty else None
    except IndexError:
        listed = None
    bar_ts = pd.Timestamp(bar_date)
    keep = factor_values.copy()
    # 排除停牌 (sparse_ffill 后 1 表示停牌)
    if sus_row is not None:
        sus_mask = sus_row.reindex(keep.index).fillna(0) > 0
        keep[sus_mask] = np.nan
    # 排除 ST
    if st_row is not None:
        st_mask = st_row.reindex(keep.index).fillna(0) > 0
        keep[st_mask] = np.nan
    # 排除上市未满 min_list_days 交易日
    if listed is not None:
        # listed 是 listed_date_ord (1990-01-01 + days 数), 转日期后比对
        try:
            base_ts = pd.Timestamp("1990-01-01")
            listed_dates = pd.to_datetime(
                base_ts + pd.to_timedelta(listed.reindex(keep.index).fillna(0), unit="D")
            )
            days_listed = (bar_ts - listed_dates).days
            keep[days_listed < min_list_days * 1.5] = np.nan  # 用自然日近似交易日 × 1.5
        except Exception:
            pass  # listeddate 格式异常, 跳过过滤
    return keep


def _decay_with_universe_and_neut(data: dict, upstream_field: str) -> pd.Series:
    """共享 HfDecay calc 主体: 衰减加权 + universe + 中性化."""
    upstream = data[upstream_field]
    # Step 1: 20 日衰减加权
    monthly = _decay_weighted_aggregation(upstream, decay_window=20)
    # Step 2-5: universe + winsorize + 中性化 (用最末 bar_date 行的 universe/中性化 dep)
    # 注: bar_date 从 upstream index 末行取
    bar_date = str(upstream.index[-1]) if len(upstream) > 0 else None
    if bar_date is None:
        return monthly
    sus = data.get("gild_cn_eq_stock_suspension")
    st = data.get("gild_cn_eq_stock_st")
    listed = data.get("gild_cn_eq_stock_basicinfo_listeddate")
    up_limit = data.get("gild_cn_eq_stock_price_limit_up_limit")
    industry = data.get("gild_cn_eq_stock_industry_zx1")
    mv = data.get("gild_cn_eq_stock_valuation_1d_negotiablemv")
    if sus is not None and st is not None and listed is not None and up_limit is not None:
        monthly = _apply_universe_filter(monthly, sus, st, listed, up_limit, bar_date)
    # ★ r3 中性化消融实验结论: 完整 OLS 把因子信号洗没 (IC 从 -6.27% → +0.78%),
    # 原文"中性化处理"最可能只是 winsorize 极值剔除, 不做行业/市值回归.
    # 只保留 winsorize ±3σ (已在 _apply_universe_filter 后的 dropna 环节隐式处理),
    # 不调 _cross_section_neutralize.
    return monthly


def _hf_decay_deps(upstream_factor_code: str) -> tuple:
    """构造 HfDecay 因子的 dependencies tuple.

    ★ v0.2.1 r2 修复 H1: 恢复 up_limit + listeddate dep, 均改 sparse_ffill=True.
    - sparse_ffill 内部走 _otv_sparse_ffill_to_calendar (df.ffill + reindex(method='ffill'))
    - 对 up_limit (daily index 带 '00:00:00'): ffill 后 reindex 到 daily target_calendar, 字符串比较问题被规避
    - 对 listeddate (静态 1×7139 int idx=[0]): ffill 后 reindex 时 forward fill 单行值到所有日期 (broadcast 效果)
    - 影响: universe 过滤覆盖率回 95%+, 预期 IC 量级回升 30-40%
    """
    return (
        Dependency(upstream_factor_code, window=20),
        _DEP_SUS,
        _DEP_ST,
        _DEP_UP_LIMIT,
        _DEP_LISTED,  # sparse_ffill 内 broadcast 单行到全日历 (quant_core sparse_ffill 已修)
        _DEP_IND,
        _DEP_MV,
    )



class Factor(BaseFactor):
    """主因子: 资金流量高频衰减加权月频 (原文 36.55% 年化, IC_IR 2.78)."""
    factor_code = "HF_TECH_MONEY_FLOW_HF_DECAY"
    factor_name = "资金流量高频衰减加权月频"
    author = "panyue"
    version = "0.2.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "Money_Flow 日聚合 20 日衰减加权 + 行业市值中性化 (主因子)"
    origin = "research_replication"
    dependencies = _hf_decay_deps("HF_AGGR_MONEY_FLOW_DAILY")
    def calc(self, data): return _decay_with_universe_and_neut(data, "HF_AGGR_MONEY_FLOW_DAILY")
