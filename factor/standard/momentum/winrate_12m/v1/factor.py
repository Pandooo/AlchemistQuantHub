"""
Factor: WINRATE_12M
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
CLOSE = 'ricequant_cn_eq_stock_quote_1d_close'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

class WinRateMixin:
    lookback = 20
    hold = 5

    def calc(self, data):
        hold_ret = data[CLOSE].ffill().pct_change(self.hold, fill_method=None)
        wins = (hold_ret > 0).astype(float).where(hold_ret.notna())
        return wins.tail(self.lookback).mean()

class Factor(WinRateMixin, BaseFactor):
    factor_code = 'WINRATE_12M'
    factor_name = '十二个月内持有20天胜率'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.REVERSE.WINRATE_12M r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(CLOSE, window=271),)
    masks = COMMON_MASKS
    post_processing = ()
    lookback = 250
    hold = 20
    origin = 'research_replication'
    category = 'momentum'
    style = 'momentum'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_quote_1d_close']
    upstream_factor_codes = []
    standardized_by = 'panyue'
