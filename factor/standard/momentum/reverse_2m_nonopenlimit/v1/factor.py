"""
Factor: REVERSE_2M_NONOPENLIMIT
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
CLOSE = 'ricequant_cn_eq_stock_quote_1d_close'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
OPEN = 'ricequant_cn_eq_stock_quote_1d_open'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

class NonOpenLimitReverseMixin:
    lookback = 40
    min_count = 35

    def calc(self, data):
        log_close = np.log(data[CLOSE].ffill().where(data[CLOSE].ffill() > 0))
        ret = log_close.diff()
        last_close = data[CLOSE].ffill().shift(1)
        open_ret = data[OPEN].div(last_close) - 1.0
        ret = ret.where(open_ret < 0.099)
        valid = ret.tail(self.lookback).count() >= self.min_count
        return (ret.tail(self.lookback).sum() * -1.0).where(valid)

class Factor(NonOpenLimitReverseMixin, BaseFactor):
    factor_code = 'REVERSE_2M_NONOPENLIMIT'
    factor_name = '两个月剔除一字涨跌停收益率'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.REVERSE.REVERSE_2M_NONOPENLIMIT r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(CLOSE, window=41), Dependency(OPEN, window=40))
    masks = COMMON_MASKS
    post_processing = ()
    lookback = 40
    min_count = 35
    origin = 'research_replication'
    category = 'momentum'
    style = 'momentum'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_quote_1d_close', 'ricequant_cn_eq_stock_quote_1d_open']
    upstream_factor_codes = []
    standardized_by = 'panyue'
