"""
Factor: HF_AGGR_AD_DAILY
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

_FIELD_LOW = 'manual_cn_eq_stock_quote_1m_*_low'

_FIELD_CLOSE = 'manual_cn_eq_stock_quote_1m_*_close'

_FIELD_VOL = 'manual_cn_eq_stock_quote_1m_*_vol'

def _bar_valid(data: dict) -> pd.Series:
    """校验每个 symbol 当日 1min bar 数是否 == BARS_PER_DAY (241).

    Returns: pd.Series (index=symbol, dtype=bool)
    """
    high = data[_FIELD_HIGH]
    return high.notna().sum(axis=0) == BARS_PER_DAY

class Factor(BaseFactor):
    """AD 日聚合 (📖 p4-5 §2.2.1.4 高频): Σ ((C-L)-(H-C))/(H-L) × VOL."""
    factor_code = 'HF_AGGR_AD_DAILY'
    factor_name = '高频AD累积分布日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min 累积分布指标日聚合 (含 vol×100)'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE, _DEP_VOL)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        high = data[_FIELD_HIGH]
        low = data[_FIELD_LOW]
        close = data[_FIELD_CLOSE]
        vol = data[_FIELD_VOL] * 100.0
        hl_range = (high - low).replace(0, np.nan)
        clv = (close - low - (high - close)) / hl_range
        ad = (clv * vol).sum(axis=0)
        return ad.where(valid)
