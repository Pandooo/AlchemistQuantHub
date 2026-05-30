"""
Factor: VICR
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
CLOSE = 'ricequant_cn_eq_stock_quote_1d_close'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
VOLUME = 'ricequant_cn_eq_stock_quote_1d_volume'
INDUSTRY_SW1 = 'gild_cn_eq_stock_industry_sw1_firstindustrycode'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

class IndustryMomentumMixin:
    source_sign = 1.0
    vol_weighted = False

    def calc(self, data):
        ret = data[CLOSE].ffill().pct_change(fill_method=None).tail(30)
        valid = ret.count() >= 20
        if self.vol_weighted:
            vol = data[VOLUME].tail(30).reindex(index=ret.index, columns=ret.columns)
            ret = ret * vol
        stock_signal = ret.sum().where(valid)
        industry = data[INDUSTRY_SW1].iloc[-1].reindex(stock_signal.index)
        grouped = stock_signal.groupby(industry).mean()
        return industry.map(grouped) * self.source_sign

class Factor(IndustryMomentumMixin, BaseFactor):
    factor_code = 'VICR'
    factor_name = '量价齐跌行业联合反转'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.MOMENTUM.VICR r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(CLOSE, window=31), Dependency(INDUSTRY_SW1, window=1), Dependency(VOLUME, window=31))
    masks = COMMON_MASKS
    post_processing = ()
    source_sign = -1.0
    vol_weighted = True
    origin = 'research_replication'
    category = 'momentum'
    style = 'momentum'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_quote_1d_close', 'gild_cn_eq_stock_industry_sw1_firstindustrycode', 'ricequant_cn_eq_stock_quote_1d_volume']
    upstream_factor_codes = []
    standardized_by = 'panyue'
