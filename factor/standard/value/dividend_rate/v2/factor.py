"""
Factor: DIVIDEND_RATE
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
DIVIDEND_YIELD = 'ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _clean_series(series, index=None):
    if isinstance(series, pd.Series):
        return series.astype(float, errors='ignore').replace([np.inf, -np.inf], np.nan)
    return pd.Series(series, index=index, dtype='float64').replace([np.inf, -np.inf], np.nan)

def _latest(data, field):
    return _clean_series(data[field].iloc[-1])

class DirectLatestMixin:
    source_field = ''
    source_sign = 1.0

    def calc(self, data):
        return _latest(data, self.source_field) * self.source_sign

class Factor(DirectLatestMixin, BaseFactor):
    factor_code = 'DIVIDEND_RATE'
    factor_name = '股息率'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.VALUE.DIVIDEND_RATE r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(DIVIDEND_YIELD, window=1),)
    masks = COMMON_MASKS
    post_processing = ()
    source_field = DIVIDEND_YIELD
    source_sign = 1.0
    origin = 'research_replication'
    category = 'value'
    style = 'value'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm']
    upstream_factor_codes = []
    standardized_by = 'panyue'
