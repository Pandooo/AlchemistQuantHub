"""
Factor: HF_AGGR_MACD_DAILY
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
    """MACD 日聚合 (📖 p5 §2.2.1.6 高频): 日内 MACD_m = 2(EMA12 - EMA26 - EMA(DIFF, 9)), 日内平均."""
    factor_code = 'HF_AGGR_MACD_DAILY'
    factor_name = '高频MACD日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min MACD 指数平滑均线日聚合'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        close = data[_FIELD_CLOSE]
        ema12 = close.ewm(span=12, adjust=False, axis=0).mean()
        ema26 = close.ewm(span=26, adjust=False, axis=0).mean()
        diff = ema12 - ema26
        dea = diff.ewm(span=9, adjust=False, axis=0).mean()
        macd_m = 2.0 * (diff - dea)
        macd = macd_m.mean(axis=0)
        return macd.where(valid)
