"""
Factor: ATR_12M
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
HIGH = 'ricequant_cn_eq_stock_quote_1d_high'
LOW = 'ricequant_cn_eq_stock_quote_1d_low'
PREV_CLOSE = 'ricequant_cn_eq_stock_quote_1d_prev_close'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _average_true_range(high, low, prev_close, lookback, min_count, sign=-1.0):
    tr1 = ((high - low) / low).abs()
    tr2 = ((high - prev_close) / prev_close).abs()
    tr3 = ((prev_close - low) / low).abs()
    tr = tr1.where((tr1 >= tr2) | (tr1 + tr2).isnull(), tr2)
    tr = tr.where((tr >= tr3) | (tr + tr3).isnull(), tr3)
    tail = tr.tail(lookback)
    valid = tail.count() >= min_count
    return tail.mean().where(valid) * sign

class Factor(BaseFactor):
    factor_code = 'ATR_12M'
    factor_name = '十二个月平均真实振幅'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'other'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '过去250个交易日平均真实振幅取负, 至少200日有效'
    origin = 'research_replication'
    dependencies = (Dependency(HIGH, window=250), Dependency(LOW, window=250), Dependency(PREV_CLOSE, window=250))
    masks = COMMON_MASKS
    post_processing = ()

    def calc(self, data):
        return _average_true_range(data[HIGH], data[LOW], data[PREV_CLOSE], 250, 200, sign=-1.0)
    origin = 'research_replication'
    category = 'other'
    style = 'other'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_quote_1d_high', 'ricequant_cn_eq_stock_quote_1d_low', 'ricequant_cn_eq_stock_quote_1d_prev_close']
    upstream_factor_codes = []
    standardized_by = 'panyue'
