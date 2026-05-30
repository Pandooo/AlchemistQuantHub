"""
Factor: MIN_AMOUNT_5D
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
AMOUNT = 'ricequant_cn_eq_stock_quote_1d_total_turnover'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _rolling_min(field, lookback, min_count, sign=-1.0):
    tail = field.tail(lookback)
    valid = tail.count() >= min_count
    return tail.min().where(valid) * sign

class Factor(BaseFactor):
    factor_code = 'MIN_AMOUNT_5D'
    factor_name = '过去五日最小成交额'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'liquidity'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '过去5个交易日最小成交额取负'
    origin = 'research_replication'
    dependencies = (Dependency(AMOUNT, window=5),)
    masks = COMMON_MASKS
    post_processing = ()

    def calc(self, data):
        return _rolling_min(data[AMOUNT], 5, 5, sign=-1.0)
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
