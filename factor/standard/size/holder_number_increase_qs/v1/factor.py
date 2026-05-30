"""
Factor: HOLDER_NUMBER_INCREASE_QS
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
HOLDER_A_SHARE_FIELD = 'ricequant_cn_eq_stock_holder_number_a_share_holders'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _numeric_ffill(frame):
    return frame.infer_objects(copy=False).ffill()

class ConsecutiveIncreaseMixin:
    source_field = ''
    source_sign = -1.0

    def calc(self, data):
        diff = _numeric_ffill(data[self.source_field]).diff()
        inc = (diff > 0).astype(float).where(diff.notna())
        return inc.tail(252).sum() * self.source_sign

class Factor(ConsecutiveIncreaseMixin, BaseFactor):
    factor_code = 'HOLDER_NUMBER_INCREASE_QS'
    factor_name = '股东户数连续增加季度数量'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'size'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.SCALE.HOLDER_NUMBER_INCREASE_QS r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(HOLDER_A_SHARE_FIELD, window=252, sparse_ffill=True),)
    masks = COMMON_MASKS
    post_processing = ()
    source_field = HOLDER_A_SHARE_FIELD
    source_sign = -1.0
    origin = 'research_replication'
    category = 'size'
    style = 'size'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_holder_number_a_share_holders']
    upstream_factor_codes = []
    standardized_by = 'panyue'
