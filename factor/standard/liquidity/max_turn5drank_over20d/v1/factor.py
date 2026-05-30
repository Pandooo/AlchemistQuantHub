"""
Factor: MAX_TURN5DRANK_OVER20D
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
TURNOVER = 'ricequant_cn_eq_stock_turnover_1d_today'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

class MaxTurnRankMixin:

    def calc(self, data):
        five_day = data[TURNOVER].rolling(5, min_periods=5).sum()
        ranks = five_day.rank(axis=1, pct=True)
        return ranks.tail(20).max() * -1.0

class Factor(MaxTurnRankMixin, BaseFactor):
    factor_code = 'MAX_TURN5DRANK_OVER20D'
    factor_name = '过去一个月最大5日换手率分位'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'liquidity'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.LIQUIDITY.MAX_TURN5DRANK_OVER20D r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(TURNOVER, window=25),)
    masks = COMMON_MASKS
    post_processing = ()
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
