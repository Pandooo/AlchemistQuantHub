"""
Factor: HF_AGGR_AR_DAILY
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency, WINSORIZE_3SIGMA

BARS_PER_DAY = 241

_DEP_HIGH = Dependency('manual_cn_eq_stock_quote_1m_*_high', window=1, intraday_1min=True)

_DEP_LOW = Dependency('manual_cn_eq_stock_quote_1m_*_low', window=1, intraday_1min=True)

_DEP_OPEN = Dependency('manual_cn_eq_stock_quote_1m_*_open', window=1, intraday_1min=True)

_FIELD_HIGH = 'manual_cn_eq_stock_quote_1m_*_high'

_FIELD_LOW = 'manual_cn_eq_stock_quote_1m_*_low'

_FIELD_OPEN = 'manual_cn_eq_stock_quote_1m_*_open'

def _bar_valid(data: dict) -> pd.Series:
    """校验每个 symbol 当日 1min bar 数是否 == BARS_PER_DAY (241).

    Returns: pd.Series (index=symbol, dtype=bool)
    """
    high = data[_FIELD_HIGH]
    return high.notna().sum(axis=0) == BARS_PER_DAY

class Factor(BaseFactor):
    """AR 日聚合 (📖 p13 §2.4.1.1 高频): Σ(H-O) / Σ(O-L) × 100."""
    factor_code = 'HF_AGGR_AR_DAILY'
    factor_name = '高频AR人气指标日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min AR 人气指标日聚合'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_OPEN)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        high = data[_FIELD_HIGH]
        low = data[_FIELD_LOW]
        open_p = data[_FIELD_OPEN]
        num = (high - open_p).clip(lower=0).sum(axis=0)
        den = (open_p - low).clip(lower=0).sum(axis=0).replace(0, np.nan)
        ar = num / den * 100.0
        return ar.where(valid)
