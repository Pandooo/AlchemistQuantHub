"""
Factor: HF_AGGR_RSI_DAILY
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
    """RSI 日聚合 (📖 p9 §2.3.1.3 高频): SMA(max(ΔC,0), 239) / SMA(|ΔC|, 239) × 100."""
    factor_code = 'HF_AGGR_RSI_DAILY'
    factor_name = '高频RSI日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'reversal'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min ΔC 上行均值 / 绝对值均值 × 100 (典型 RSI 公式)'
    origin = 'matrix_derived'
    dependencies = (_DEP_HIGH, _DEP_LOW, _DEP_CLOSE)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        valid = _bar_valid(data)
        close = data[_FIELD_CLOSE]
        delta_c = close.diff(axis=0).iloc[1:]
        up = delta_c.where(delta_c > 0, 0.0)
        rsi = up.sum(axis=0) / delta_c.abs().sum(axis=0).replace(0, np.nan) * 100.0
        return rsi.where(valid)
