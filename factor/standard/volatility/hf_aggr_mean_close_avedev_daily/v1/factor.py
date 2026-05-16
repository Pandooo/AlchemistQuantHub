"""
Factor: HF_AGGR_MEAN_CLOSE_AVEDEV_DAILY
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
    """平均收盘价绝对方差日聚合 (📖 p25 §2.7.1.4 高频): mean(|C - mean(C)|)."""
    factor_code = 'HF_AGGR_MEAN_CLOSE_AVEDEV_DAILY'
    factor_name = '高频平均收盘价绝对方差日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'volatility'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min 收盘价相对均价的平均绝对偏差 (波动率指标)'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        close = data[_FIELD_CLOSE]
        close_ma = close.mean(axis=0)
        avedev = close.subtract(close_ma, axis=1).abs().mean(axis=0)
        return avedev.where(valid)
