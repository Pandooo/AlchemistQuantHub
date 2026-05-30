"""
Factor: REVERSE_12M_NONLIMIT
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
CLOSE = 'ricequant_cn_eq_stock_quote_1d_close'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
LIMIT_HIT = 'ricequant_cn_eq_stock_quote_1d_limit_hit'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

class NonLimitReverseMixin:
    lookback = 20
    min_count = 15

    def calc(self, data):
        log_close = np.log(data[CLOSE].ffill().where(data[CLOSE].ffill() > 0))
        ret = log_close.diff()
        limit = data[LIMIT_HIT].tail(len(ret)).reindex(index=ret.index, columns=ret.columns)
        ret = ret.where(~limit.fillna(0).astype(bool))
        valid = ret.tail(self.lookback).count() >= self.min_count
        return (ret.tail(self.lookback).sum() * -1.0).where(valid)

class Factor(NonLimitReverseMixin, BaseFactor):
    factor_code = 'REVERSE_12M_NONLIMIT'
    factor_name = '十二个月剔除涨跌停收益率'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.REVERSE.REVERSE_12M_NONLIMIT r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(CLOSE, window=251), Dependency(LIMIT_HIT, window=250))
    masks = COMMON_MASKS
    post_processing = ()
    lookback = 250
    min_count = 225
    origin = 'research_replication'
    category = 'momentum'
    style = 'momentum'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_quote_1d_close', 'ricequant_cn_eq_stock_quote_1d_limit_hit']
    upstream_factor_codes = []
    standardized_by = 'panyue'
