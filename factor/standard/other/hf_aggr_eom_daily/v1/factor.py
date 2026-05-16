"""独立 standard factor — 不引用 research 路径."""

from __future__ import annotations
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency


_DEP_1M_HIGH  = Dependency("manual_cn_eq_stock_quote_1m_*_high",  window=1, intraday_1min=True)
_DEP_1M_LOW   = Dependency("manual_cn_eq_stock_quote_1m_*_low",   window=1, intraday_1min=True)
_DEP_1M_VOL   = Dependency("manual_cn_eq_stock_quote_1m_*_vol",   window=1, intraday_1min=True)
_DEP_ADJ      = Dependency("gild_cn_eq_stock_quote_1d_adj_factor", sparse_ffill=True, window=1)
_F_HIGH  = "manual_cn_eq_stock_quote_1m_*_high"
_F_LOW   = "manual_cn_eq_stock_quote_1m_*_low"
_F_OPEN  = "manual_cn_eq_stock_quote_1m_*_open"
_F_CLOSE = "manual_cn_eq_stock_quote_1m_*_close"
_F_VOL   = "manual_cn_eq_stock_quote_1m_*_vol"
_F_ADJ   = "gild_cn_eq_stock_quote_1d_adj_factor"



def _diff_with_breakpoint(close: pd.DataFrame, lookback: int = 1) -> pd.DataFrame:
    """计算分钟级差值, 跨午间断点 (τ=121 即 13:01) 置 NaN.

    Args:
        close: (~241, N) 当日 1min DataFrame
        lookback: 差值 lookback (1=一阶差, 240=跨日同位差)
    Returns:
        DataFrame, shape 同 close, NaN 为首根 + 跨午间断点位置
    """
    arr = close.values
    diff = np.full_like(arr, np.nan, dtype=float)
    diff[lookback:] = arr[lookback:] - arr[:-lookback]
    # 跨午间断点: τ=121 (13:01) 的差值无意义 (prev 是 11:30, 隔 91 分钟)
    # 按 SPEC §2.1 / matrix .md, 上午 121 根 (0..120, 含端点) + 下午 120 根 (121..240)
    # 即 τ=121 (第 122 根, 索引 121) 的 close[121]-close[120] 跨午间, 置 NaN
    # 多日切片时, 每日内 121 位置都需置 NaN — 用日期 group 处理
    if lookback == 1:
        # 单日内 τ=121 位置
        # close.index 是 DatetimeIndex, 用 .time() == 13:01 定位
        breakpoint_mask = (
            (close.index.hour == 13) & (close.index.minute == 1)
        )
        diff[breakpoint_mask, :] = np.nan
    return pd.DataFrame(diff, index=close.index, columns=close.columns)


def _apply_adj_factor(data: dict, *fields: str) -> dict:
    """对 1min OHLC 应用 adj_factor 前复权 (当日 adj_factor × 1min close/high/low/open).

    adj_factor 是日频 (sparse_ffill 后, 每个 bar_date 一行), 乘以当日所有 241 根 1min 价格.
    成交量不复权 (原始手数不受除权影响).
    ★ 优化: 使用 .values 做 numpy broadcast 避免 pandas DataFrame 运算开销 (~50% 加速)
    """
    adj = data.get(_F_ADJ)
    if adj is None or adj.empty:
        return data
    adj_row = adj.iloc[-1] if len(adj) > 0 else None
    if adj_row is None:
        return data
    out = dict(data)
    for f in fields:
        if f in out and f != _F_VOL:
            df = out[f]
            adj_aligned = adj_row.reindex(df.columns).fillna(1.0).values.astype(float)
            out[f] = pd.DataFrame(df.values * adj_aligned, index=df.index, columns=df.columns)
    return out



class HfAggrEomDaily(BaseFactor):
    """EOM 简易波动日聚合 (SPEC §3.5.3)."""
    factor_code = "HF_AGGR_EOM_DAILY"
    factor_name = "EOM简易波动日聚合"
    author = "panyue"
    version = "0.2.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "MA(中间价差/VOL, N)"
    origin = "matrix_derived"
    dependencies = (_DEP_1M_HIGH, _DEP_1M_LOW, _DEP_1M_VOL, _DEP_ADJ)

    def calc(self, data: dict) -> pd.Series:
        data = _apply_adj_factor(data, _F_HIGH, _F_LOW, _F_CLOSE, _F_OPEN)
        h, l, v = data[_F_HIGH], data[_F_LOW], data[_F_VOL]
        mid = (h + l) / 2
        diff = _diff_with_breakpoint(mid, lookback=1)
        eom_per_minute = diff / v.replace(0, np.nan)
        return eom_per_minute.mean(axis=0)



Factor = HfAggrEomDaily
