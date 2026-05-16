"""
Factor: HF_AGGR_MFI_DAILY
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
    """MFI 日聚合 (📖 p17 §2.5.1.1 高频): V1=Σ_{HLC>HLC_prev}HLC·V / Σ_{HLC<HLC_prev}HLC·V; MFI=100-100/(1+V1)."""
    factor_code = 'HF_AGGR_MFI_DAILY'
    factor_name = '高频MFI资金流向日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'liquidity'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min MFI 资金流向指标日聚合'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE, _DEP_VOL)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        high = data[_FIELD_HIGH]
        low = data[_FIELD_LOW]
        close = data[_FIELD_CLOSE]
        vol = data[_FIELD_VOL] * 100.0
        hlc = (high + low + close) / 3.0
        hlc_prev = hlc.shift(1, axis=0)
        mf = hlc * vol
        pos = mf.where(hlc > hlc_prev, 0.0).iloc[1:].sum(axis=0)
        neg = mf.where(hlc < hlc_prev, 0.0).iloc[1:].sum(axis=0).replace(0, np.nan)
        v1 = pos / neg
        mfi = 100.0 - 100.0 / (1.0 + v1)
        return mfi.where(valid)
