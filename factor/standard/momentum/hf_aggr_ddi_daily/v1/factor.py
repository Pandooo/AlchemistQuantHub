"""
Factor: HF_AGGR_DDI_DAILY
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
    """DDI 日聚合 (📖 p5 §2.2.1.5 高频): DMZ/DMF 条件累加, DDI = (ΣDMZ-ΣDMF)/(ΣDMZ+ΣDMF)."""
    factor_code = 'HF_AGGR_DDI_DAILY'
    factor_name = '高频DDI日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min DDI 趋势指标日聚合'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        high = data[_FIELD_HIGH]
        low = data[_FIELD_LOW]
        hl_sum = high + low
        hl_prev = hl_sum.shift(1, axis=0)
        delta = pd.DataFrame(np.maximum((high - high.shift(1, axis=0)).abs(), (low - low.shift(1, axis=0)).abs()), index=high.index, columns=high.columns)
        dmz = delta.where(hl_sum > hl_prev, 0.0)
        dmf = delta.where(hl_sum < hl_prev, 0.0)
        sum_dmz = dmz.iloc[1:].sum(axis=0)
        sum_dmf = dmf.iloc[1:].sum(axis=0)
        ddi = (sum_dmz - sum_dmf) / (sum_dmz + sum_dmf).replace(0, np.nan)
        return ddi.where(valid)
