"""
Factor: REVERSE_12M
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
CLOSE = 'ricequant_cn_eq_stock_quote_1d_close'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _window_return(close, lookback, min_count, sign=1.0):
    clean = close.ffill()
    if len(clean) <= lookback:
        return pd.Series(np.nan, index=close.columns)
    current = clean.iloc[-1]
    base = clean.iloc[-lookback - 1]
    valid = close.tail(lookback).count() >= min_count
    value = current / base - 1.0
    return value.where(valid) * sign

class Factor(BaseFactor):
    factor_code = 'REVERSE_12M'
    factor_name = '十二个月反转'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '过去250个交易日涨跌幅取负, 至少225日有效'
    origin = 'research_replication'
    dependencies = (Dependency(CLOSE, window=251),)
    masks = COMMON_MASKS
    post_processing = ()

    def calc(self, data):
        return _window_return(data[CLOSE], 250, 225, sign=-1.0)
    origin = 'research_replication'
    category = 'momentum'
    style = 'momentum'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_quote_1d_close']
    upstream_factor_codes = []
    standardized_by = 'panyue'
