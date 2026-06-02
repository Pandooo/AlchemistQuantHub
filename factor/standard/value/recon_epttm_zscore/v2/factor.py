"""
Factor: RECON_EPTTM_ZSCORE
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency, PostProcess

MV_FIELD = 'ricequant_cn_eq_stock_valuation_1d_market_cap'

INDUSTRY_FIELD = 'ricequant_cn_eq_stock_industry_change_industry_code'

_POST = (PostProcess('winsorize_mad_1', 'winsorize', {'sigma': 3.0, 'mode': 'clip'}, index=0), PostProcess('zscore_1', 'standardize', {'method': 'zscore'}, index=5), PostProcess('neutralize_size', 'neutralize', {'field': MV_FIELD, 'method': 'ols_residual', 'transform': 'log'}, index=10), PostProcess('neutralize_industry', 'neutralize', {'field': INDUSTRY_FIELD, 'method': 'demean', 'as_industry_dummy': True}, index=15), PostProcess('winsorize_mad_2', 'winsorize', {'sigma': 3.0, 'mode': 'clip'}, index=20), PostProcess('zscore_2', 'standardize', {'method': 'zscore'}, index=25))

class Factor(BaseFactor):
    factor_code = 'RECON_EPTTM_ZSCORE'
    factor_name = '回归重构EPTTM滚动ZScore'
    author = 'panyue'
    version = '0.3.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'M'
    description = '回归重构EPTTM的滚动244日Z标准化'
    origin = 'research_replication'
    dependencies = (Dependency('RECON_EPTTM', window=244),)
    post_processing = _POST

    def calc(self, data):
        epttm = data['RECON_EPTTM']
        current = epttm.iloc[-1]
        ts_mean = epttm.mean()
        ts_std = epttm.std()
        ts_std = ts_std.replace(0, np.nan)
        return (current - ts_mean) / ts_std
