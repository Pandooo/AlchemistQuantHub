"""
Factor: HF_AGGR_HURST_DAILY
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

_FIELD_CLOSE = 'manual_cn_eq_stock_quote_1m_*_close'

def _bar_valid(data: dict) -> pd.Series:
    """校验每个 symbol 当日 1min bar 数是否 == BARS_PER_DAY (241).

    Returns: pd.Series (index=symbol, dtype=bool)
    """
    high = data[_FIELD_HIGH]
    return high.notna().sum(axis=0) == BARS_PER_DAY

class Factor(BaseFactor):
    """Hurst 日聚合 (📖 p24-25 §2.7.1.3 高频): R/S 分析, Y=C-mean(C); Z=cumsum(Y); R=max(Z)-min(Z); Hurst=R/std(C)."""
    factor_code = 'HF_AGGR_HURST_DAILY'
    factor_name = '高频Hurst指数日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'other'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min R/S 分析 (Hurst 指数)'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        close = data[_FIELD_CLOSE]
        close_ma = close.mean(axis=0)
        y = close.subtract(close_ma, axis=1)
        z = y.cumsum(axis=0)
        r = z.max(axis=0) - z.min(axis=0)
        std_c = close.std(axis=0).replace(0, np.nan)
        hurst = r / std_c
        return hurst.where(valid)
