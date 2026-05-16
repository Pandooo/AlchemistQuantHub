"""
Factor: HF_AGGR_ATR_DAILY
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

_FIELD_HIGH = 'manual_cn_eq_stock_quote_1m_*_high'

_FIELD_LOW = 'manual_cn_eq_stock_quote_1m_*_low'

_FIELD_CLOSE = 'manual_cn_eq_stock_quote_1m_*_close'

def _bar_valid(data: dict) -> pd.Series:
    """校验每个 symbol 当日 1min bar 数是否 == BARS_PER_DAY (241).

    Returns: pd.Series (index=symbol, dtype=bool)
    """
    high = data[_FIELD_HIGH]
    return high.notna().sum(axis=0) == BARS_PER_DAY

class Factor(BaseFactor):
    """ATR 日聚合 (📖 p24 §2.7.1.2 高频): True Range 日内均值.

    Atr_m = max(H_m - L_m, |C_{m-1} - H_m|, |C_{m-1} - L_m|)
    ATR_t = mean(Atr_m, 239)
    """
    factor_code = 'HF_AGGR_ATR_DAILY'
    factor_name = '高频ATR真实波幅日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'volatility'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min True Range 日内均值 (波动率指标)'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        high = data[_FIELD_HIGH]
        low = data[_FIELD_LOW]
        close = data[_FIELD_CLOSE]
        c_shift1 = close.shift(1, axis=0)
        tr1 = high - low
        tr2 = (c_shift1 - high).abs()
        tr3 = (c_shift1 - low).abs()
        atr_m = pd.concat([tr1, tr2, tr3]).groupby(level=0).max().iloc[1:]
        atr = atr_m.mean(axis=0)
        return atr.where(valid)
