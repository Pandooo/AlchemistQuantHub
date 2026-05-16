"""
Factor: HF_AGGR_CR_DAILY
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
    """CR 日聚合 (📖 p13-14 §2.4.1.2 高频): HLC=(H+L+C)/3, CR_1=Σmax(0,H-HLC_prev)/N, CR_2=Σmax(0,HLC_prev-L)/N, CR=CR1/CR2×100."""
    factor_code = 'HF_AGGR_CR_DAILY'
    factor_name = '高频CR能量指标日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min CR 中间意愿指标日聚合'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        high = data[_FIELD_HIGH]
        low = data[_FIELD_LOW]
        close = data[_FIELD_CLOSE]
        hlc = (high + low + close) / 3.0
        hlc_prev = hlc.shift(1, axis=0)
        cr1 = (high - hlc_prev).clip(lower=0).iloc[1:].mean(axis=0)
        cr2 = (hlc_prev - low).clip(lower=0).iloc[1:].mean(axis=0).replace(0, np.nan)
        cr = cr1 / cr2 * 100.0
        return cr.where(valid)
