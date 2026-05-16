"""
Factor: HF_AGGR_ACD_DAILY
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
    """ACD 日聚合 (📖 p3-4 §2.2.1.1 高频): DIF_m = C_m - IF(C_m>C_prev, min(L_m, C_prev), max(H_m, C_prev)); ACD = Σ DIF (跳过 C_m==C_prev)."""
    factor_code = 'HF_AGGR_ACD_DAILY'
    factor_name = '高频ACD收集派发日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min 收集派发指标日聚合'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        high = data[_FIELD_HIGH]
        low = data[_FIELD_LOW]
        close = data[_FIELD_CLOSE]
        c_prev = close.shift(1, axis=0)
        up_mask = close > c_prev
        ref = pd.DataFrame(np.where(up_mask, np.minimum(low, c_prev), np.maximum(high, c_prev)), index=close.index, columns=close.columns)
        dif = close - ref
        dif = dif.where(close != c_prev, 0.0)
        acd = dif.iloc[1:].sum(axis=0)
        return acd.where(valid)
