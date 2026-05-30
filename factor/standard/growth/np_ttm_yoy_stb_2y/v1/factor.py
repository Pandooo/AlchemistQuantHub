"""
Factor: NP_TTM_YOY_STB_2Y
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
NP_TTM_FIELD = 'gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _numeric_ffill(frame):
    return frame.infer_objects(copy=False).ffill()

class GrowthStabilityMixin:
    source_field = ''
    lookback = 252
    stability_window = 504
    source_sign = -1.0

    def calc(self, data):
        growth = _numeric_ffill(data[self.source_field]).pct_change(self.lookback, fill_method=None)
        return growth.tail(self.stability_window).std() * self.source_sign

class Factor(GrowthStabilityMixin, BaseFactor):
    factor_code = 'NP_TTM_YOY_STB_2Y'
    factor_name = 'TTM扣非归母净利润增速两年稳定性'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'growth'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.GROWTH.NP_TTM_YOY_STB_2Y r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(NP_TTM_FIELD, window=757, sparse_ffill=True),)
    masks = COMMON_MASKS
    post_processing = ()
    source_field = NP_TTM_FIELD
    lookback = 252
    stability_window = 504
    source_sign = -1.0
    origin = 'research_replication'
    category = 'growth'
    style = 'growth'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners']
    upstream_factor_codes = []
    standardized_by = 'panyue'
