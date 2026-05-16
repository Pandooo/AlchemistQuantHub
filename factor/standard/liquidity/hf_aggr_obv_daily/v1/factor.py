"""
Factor: HF_AGGR_OBV_DAILY
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency, WINSORIZE_3SIGMA

BARS_PER_DAY = 241

_DEP_HIGH = Dependency('manual_cn_eq_stock_quote_1m_*_high', window=1, intraday_1min=True)

_DEP_LOW = Dependency('manual_cn_eq_stock_quote_1m_*_low', window=1, intraday_1min=True)

_DEP_CLOSE = Dependency('manual_cn_eq_stock_quote_1m_*_close', window=1, intraday_1min=True)

_DEP_VOL = Dependency('manual_cn_eq_stock_quote_1m_*_vol', window=1, intraday_1min=True)

_FIELD_HIGH = 'manual_cn_eq_stock_quote_1m_*_high'

_FIELD_CLOSE = 'manual_cn_eq_stock_quote_1m_*_close'

_FIELD_VOL = 'manual_cn_eq_stock_quote_1m_*_vol'

def _bar_valid(data: dict) -> pd.Series:
    """校验每个 symbol 当日 1min bar 数是否 == BARS_PER_DAY (241).

    Returns: pd.Series (index=symbol, dtype=bool)
    """
    high = data[_FIELD_HIGH]
    return high.notna().sum(axis=0) == BARS_PER_DAY

class Factor(BaseFactor):
    """OBV 日聚合 (📖 p18 §2.5.1.4 高频): Σ IF(C>C_prev, V, IF(C<C_prev, -V, 0))."""
    factor_code = 'HF_AGGR_OBV_DAILY'
    factor_name = '高频OBV能量潮日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'liquidity'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min OBV 能量潮指标日聚合'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE, _DEP_VOL)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        close = data[_FIELD_CLOSE]
        vol = data[_FIELD_VOL] * 100.0
        c_prev = close.shift(1, axis=0)
        signed = vol.where(close > c_prev, -vol).where((close > c_prev) | (close < c_prev), 0.0)
        obv = signed.iloc[1:].sum(axis=0)
        return obv.where(valid)
