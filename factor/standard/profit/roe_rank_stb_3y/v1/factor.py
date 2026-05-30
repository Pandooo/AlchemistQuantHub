"""
Factor: ROE_RANK_STB_3Y
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
ROE_TTM_FIELD = 'ricequant_cn_eq_stock_profitability_1d_return_on_equity_ttm'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

class RankStabilityMixin:
    source_field = ''
    rank_window = 756
    source_sign = -1.0

    def calc(self, data):
        ranked = data[self.source_field].tail(self.rank_window).rank(axis=1, pct=True)
        return ranked.std() * self.source_sign

class Factor(RankStabilityMixin, BaseFactor):
    factor_code = 'ROE_RANK_STB_3Y'
    factor_name = 'TTM净资产收益率三年分位稳定性'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'quality'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.PROFIT.ROE_RANK_STB_3Y r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(ROE_TTM_FIELD, window=756),)
    masks = COMMON_MASKS
    post_processing = ()
    source_field = ROE_TTM_FIELD
    rank_window = 756
    source_sign = -1.0
    origin = 'research_replication'
    category = 'profit'
    style = 'profit'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_profitability_1d_return_on_equity_ttm']
    upstream_factor_codes = []
    standardized_by = 'panyue'
