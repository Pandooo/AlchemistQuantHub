"""
Factor: EP_TTM
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
PE_RATIO = 'ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _clean_series(series, index=None):
    if isinstance(series, pd.Series):
        return series.astype(float, errors='ignore').replace([np.inf, -np.inf], np.nan)
    return pd.Series(series, index=index, dtype='float64').replace([np.inf, -np.inf], np.nan)

def _latest(data, field):
    return _clean_series(data[field].iloc[-1])

def _safe_div(numerator, denominator):
    den = _clean_series(denominator)
    den = den.where(den != 0)
    num = _clean_series(numerator, index=den.index)
    return num.div(den).replace([np.inf, -np.inf], np.nan)

class InverseLatestMixin:
    source_field = ''
    source_sign = 1.0

    def calc(self, data):
        return _safe_div(1.0, _latest(data, self.source_field)) * self.source_sign

class Factor(InverseLatestMixin, BaseFactor):
    factor_code = 'EP_TTM'
    factor_name = 'TTM市盈率倒数'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.VALUE.EP_TTM r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(PE_RATIO, window=1),)
    masks = COMMON_MASKS
    post_processing = ()
    source_field = PE_RATIO
    source_sign = 1.0
    origin = 'research_replication'
    category = 'value'
    style = 'value'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm']
    upstream_factor_codes = []
    standardized_by = 'panyue'
