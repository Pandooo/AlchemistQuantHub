"""
Factor: HF_AGGR_EOM_DAILY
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

_FIELD_VOL = 'manual_cn_eq_stock_quote_1m_*_vol'

def _bar_valid(data: dict) -> pd.Series:
    """校验每个 symbol 当日 1min bar 数是否 == BARS_PER_DAY (241).

    Returns: pd.Series (index=symbol, dtype=bool)
    """
    high = data[_FIELD_HIGH]
    return high.notna().sum(axis=0) == BARS_PER_DAY

class Factor(BaseFactor):
    """EOM 日聚合 (📖 p18 §2.5.1.3 高频): ((H+L)/2 - (H_prev+L_prev)/2)/V 日内均值."""
    factor_code = 'HF_AGGR_EOM_DAILY'
    factor_name = '高频EOM简易波动日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'liquidity'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min EOM 简易波动指标日聚合'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE, _DEP_VOL)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        high = data[_FIELD_HIGH]
        low = data[_FIELD_LOW]
        vol = data[_FIELD_VOL] * 100.0
        mid = (high + low) / 2.0
        mid_prev = mid.shift(1, axis=0)
        eom_m = (mid - mid_prev) / vol.replace(0, np.nan)
        eom = eom_m.iloc[1:].mean(axis=0)
        return eom.where(valid)
