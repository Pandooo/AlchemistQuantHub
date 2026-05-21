"""
Factor: VOL_1Y_STD
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency, Mask, WINSORIZE_3SIGMA

_ST_MASK = Mask(field='ricequant_cn_cs_st', rule='eq', value=1.0, name='st_excl')

_M_CLOSE = 'gild_cn_eq_stock_quote_1d_close_price'

_M_ADJ = 'gild_cn_eq_stock_quote_1d_adj_factor'

_VOL_WINDOW = 252

_VOL_MIN_OBS = 200

class Factor(BaseFactor):
    """过去 1 年日收益率标准差 (低波因子).

    signal = -std(daily_log_return, 252)  (取负让 desc 排序=多头)
    """
    factor_code = 'VOL_1Y_STD'
    factor_name = '过去1年日收益率标准差'
    author = 'panyue'
    version = '0.1.0'
    category = 'volatility'
    market = 'CN_STOCK'
    frequency = 'M'
    origin = 'research_replication'
    description = '过去 252 日个股日收益率标准差, 取负后多头=低波'
    dependencies = (Dependency(_M_CLOSE, window=_VOL_WINDOW + 1), Dependency(_M_ADJ, window=_VOL_WINDOW + 1))
    masks = (_ST_MASK,)

    def calc(self, data: dict) -> pd.Series:
        close = data[_M_CLOSE]
        adj = data[_M_ADJ]
        adj_price = close * adj
        ret = adj_price.pct_change(fill_method=None).iloc[1:]
        valid_count = ret.notna().sum()
        std = ret.std(ddof=1)
        sig = -std
        sig = sig.where(valid_count >= _VOL_MIN_OBS, np.nan)
        sig.name = self.factor_code
        return sig
