"""
Factor: HF_AGGR_ELDER_DAILY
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
    """Elder 透视日聚合 (📖 p14 §2.4.1.3 高频): (多头力道-空头力道)/Close.

    多头力道 = High - EMA(Close, 240)
    空头力道 = Low - EMA(Close, 240)
    Elder = (多头力道 - 空头力道) / Close  → 每分钟一个值, 日内等权平均
    """
    factor_code = 'HF_AGGR_ELDER_DAILY'
    factor_name = '高频Elder透视日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min 多空力道差 / 当日收盘价 (透视指标)'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        high = data[_FIELD_HIGH]
        low = data[_FIELD_LOW]
        close = data[_FIELD_CLOSE]
        ema_close = close.ewm(span=BARS_PER_DAY, adjust=False, axis=0).mean()
        long_force = high - ema_close
        short_force = low - ema_close
        last_close = close.iloc[-1].replace(0, np.nan)
        elder = (long_force - short_force).mean(axis=0) / last_close
        return elder.where(valid)
