"""
Factor: TURNOVER_12M
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
TURNOVER = 'ricequant_cn_eq_stock_turnover_1d_today'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _rolling_mean(field, lookback, min_count, sign=-1.0):
    tail = field.tail(lookback)
    valid = tail.count() >= min_count
    return tail.mean().where(valid) * sign

class Factor(BaseFactor):
    factor_code = 'TURNOVER_12M'
    factor_name = '十二个月日均换手'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'liquidity'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '过去250个交易日换手率均值取负, 至少200日有效'
    origin = 'research_replication'
    dependencies = (Dependency(TURNOVER, window=250),)
    masks = COMMON_MASKS
    post_processing = ()

    def calc(self, data):
        return _rolling_mean(data[TURNOVER], 250, 200, sign=-1.0)
    origin = 'research_replication'
    category = 'liquidity'
    style = 'liquidity'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_turnover_1d_today']
    upstream_factor_codes = []
    standardized_by = 'panyue'
