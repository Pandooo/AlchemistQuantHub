"""
Factor: STD_12M
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
CLOSE = 'ricequant_cn_eq_stock_quote_1d_close'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _rolling_std(close, lookback, min_count, sign=-1.0):
    ret = close.pct_change(fill_method=None).tail(lookback)
    valid = ret.count() >= min_count
    value = ret.std()
    return value.where(valid) * sign

class Factor(BaseFactor):
    factor_code = 'STD_12M'
    factor_name = '十二个月波动率'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'other'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '过去250个交易日收益波动率取负, 至少200日有效'
    origin = 'research_replication'
    dependencies = (Dependency(CLOSE, window=251),)
    masks = COMMON_MASKS
    post_processing = ()

    def calc(self, data):
        return _rolling_std(data[CLOSE], 250, 200, sign=-1.0)
    origin = 'research_replication'
    category = 'other'
    style = 'other'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_quote_1d_close']
    upstream_factor_codes = []
    standardized_by = 'panyue'
