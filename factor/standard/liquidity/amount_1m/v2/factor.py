"""
Factor: AMOUNT_1M
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
AMOUNT = 'ricequant_cn_eq_stock_quote_1d_total_turnover'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _rolling_mean(field, lookback, min_count, sign=-1.0):
    tail = field.tail(lookback)
    valid = tail.count() >= min_count
    return tail.mean().where(valid) * sign

class Factor(BaseFactor):
    factor_code = 'AMOUNT_1M'
    factor_name = '过去一个月日均成交额'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'liquidity'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '过去20个交易日成交额均值取负, 至少15日有效'
    origin = 'research_replication'
    dependencies = (Dependency(AMOUNT, window=20),)
    masks = COMMON_MASKS
    post_processing = ()

    def calc(self, data):
        return _rolling_mean(data[AMOUNT], 20, 15, sign=-1.0)
    origin = 'research_replication'
    category = 'liquidity'
    style = 'liquidity'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_quote_1d_total_turnover']
    upstream_factor_codes = []
    standardized_by = 'panyue'
