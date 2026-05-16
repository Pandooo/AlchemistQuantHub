"""
Factor: HF_AGGR_ADTM_DAILY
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
    """ADTM 日聚合 (📖 p24 §2.7.1.1 高频): DTM/DBM 条件累加, ADTM=(STM-SBM)/max(STM,SBM)."""
    factor_code = 'HF_AGGR_ADTM_DAILY'
    factor_name = '高频ADTM动态买卖气日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min ADTM 动态买卖气指标日聚合'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_OPEN)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        high = data[_FIELD_HIGH]
        low = data[_FIELD_LOW]
        open_p = data[_FIELD_OPEN]
        o_prev = open_p.shift(1, axis=0)
        dtm_cand1 = high - open_p
        dtm_cand2 = open_p - o_prev
        dtm_max = pd.DataFrame(np.maximum(dtm_cand1.values, dtm_cand2.values), index=open_p.index, columns=open_p.columns)
        dtm = dtm_max.where(open_p > o_prev, 0.0)
        dbm_cand1 = open_p - low
        dbm_cand2 = open_p - o_prev
        dbm_max = pd.DataFrame(np.maximum(dbm_cand1.values, dbm_cand2.values), index=open_p.index, columns=open_p.columns)
        dbm = dbm_max.where(open_p < o_prev, 0.0)
        stm = dtm.iloc[1:].sum(axis=0)
        sbm = dbm.iloc[1:].sum(axis=0)
        max_sm = pd.concat([stm, sbm], axis=1).max(axis=1).replace(0, np.nan)
        adtm = (stm - sbm) / max_sm
        return adtm.where(valid)
