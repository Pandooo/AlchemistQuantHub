"""
Factor: BP_MRQ_PCT_1Y
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _clean_series(series, index=None):
    if isinstance(series, pd.Series):
        return series.astype(float, errors='ignore').replace([np.inf, -np.inf], np.nan)
    return pd.Series(series, index=index, dtype='float64').replace([np.inf, -np.inf], np.nan)

class TimeRankMixin:
    source_field = ''
    rank_window = 252
    source_sign = 1.0

    def calc(self, data):
        ranked = data[self.source_field].tail(self.rank_window).rank(axis=0, pct=True)
        return _clean_series(ranked.iloc[-1]) * self.source_sign

class Factor(TimeRankMixin, BaseFactor):
    factor_code = 'BP_MRQ_PCT_1Y'
    factor_name = '账面市值比一年分位'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.VALUE.BP_MRQ_PCT_1Y r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency('BP_MRQ', window=252),)
    masks = COMMON_MASKS
    post_processing = ()
    source_field = 'BP_MRQ'
    rank_window = 252
    source_sign = 1.0
    origin = 'research_replication'
    category = 'value'
    style = 'value'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = []
    upstream_factor_codes = ['BP_MRQ']
    standardized_by = 'panyue'
