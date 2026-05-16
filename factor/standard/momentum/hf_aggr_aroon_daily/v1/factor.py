"""
Factor: HF_AGGR_AROON_DAILY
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

def _bar_valid(data: dict) -> pd.Series:
    """校验每个 symbol 当日 1min bar 数是否 == BARS_PER_DAY (241).

    Returns: pd.Series (index=symbol, dtype=bool)
    """
    high = data[_FIELD_HIGH]
    return high.notna().sum(axis=0) == BARS_PER_DAY

class Factor(BaseFactor):
    """Aroon 日聚合 (📖 p4 §2.2.1.2 高频): HF_AroonUp = (N - 距H_max后分钟数)/N×100, AroonDown 类似, Aroon = Up - Down."""
    factor_code = 'HF_AGGR_AROON_DAILY'
    factor_name = '高频Aroon日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min Aroon 趋势指标日聚合'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        high = data[_FIELD_HIGH]
        low = data[_FIELD_LOW]
        n = BARS_PER_DAY
        argmax_h = high.values.argmax(axis=0)
        argmin_l = low.values.argmin(axis=0)
        aroon_up = (n - (n - 1 - argmax_h)) / n * 100.0
        aroon_down = (n - (n - 1 - argmin_l)) / n * 100.0
        aroon = pd.Series(aroon_up - aroon_down, index=high.columns)
        return aroon.where(valid)
