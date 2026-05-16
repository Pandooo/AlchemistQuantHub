"""
Factor: HF_AGGR_COPPOCK_DAILY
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
    """Coppock 日聚合 (📖 p21 §2.6.1.1 高频): 日内分钟 (R1+R2) 等权平均.

    R1_m = (C_m - C_{m-1})/C_{m-1} × 100
    R2_m = (C_m - C_{m-2})/C_{m-2} × 100
    Coppock_t = mean(R1+R2, 日内 bar)
    """
    factor_code = 'HF_AGGR_COPPOCK_DAILY'
    factor_name = '高频Coppock估波日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min 1阶+2阶 ROC 日内等权平均 (估波指标)'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        close = data[_FIELD_CLOSE]
        c_shift1 = close.shift(1, axis=0)
        c_shift2 = close.shift(2, axis=0)
        r1 = (close - c_shift1) / c_shift1.replace(0, np.nan) * 100.0
        r2 = (close - c_shift2) / c_shift2.replace(0, np.nan) * 100.0
        rc = (r1 + r2).iloc[2:]
        coppock = rc.mean(axis=0)
        return coppock.where(valid)
