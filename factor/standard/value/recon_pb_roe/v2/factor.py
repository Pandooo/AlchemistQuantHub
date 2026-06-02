"""
Factor: RECON_PB_ROE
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
    factor_code = 'RECON_PB_ROE'
    factor_name = '回归重构PB-ROE'
    author = 'panyue'
    version = '0.3.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'M'
    description = '回归重构BP排名减ROE排名'
    origin = 'research_replication'
    dependencies = (Dependency('RECON_BP', window=1), Dependency('RECON_QUART_ROE', window=1))
    post_processing = _POST

    def calc(self, data):
        bp = data['RECON_BP'].iloc[-1]
        roe = data['RECON_QUART_ROE'].iloc[-1]
        rank_pb = (-bp).rank(pct=True)
        rank_roe = roe.rank(pct=True)
        return rank_roe - rank_pb
