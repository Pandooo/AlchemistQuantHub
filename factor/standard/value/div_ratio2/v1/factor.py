"""
Factor: DIV_RATIO2
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
NP_Y_FIELD = 'gild_cn_eq_stock_fininfo_is_y_npparentcompanyowners'
DIVIDEND_YEAR_FIELD = 'gild_cn_eq_stock_dividinfo_totalcashdivicomrmb'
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

class RatioLatestMixin:
    numerator_field = ''
    denominator_field = ''
    denominator_subtract_fields = ()
    ratio_sign = 1.0
    ratio_scale = 1.0

    def calc(self, data):
        numerator = _latest(data, self.numerator_field)
        denominator = _latest(data, self.denominator_field)
        for field in self.denominator_subtract_fields:
            denominator = denominator - _latest(data, field).reindex(denominator.index)
        return _safe_div(numerator, denominator) * self.ratio_scale * self.ratio_sign

class PositiveRatioLatestMixin(RatioLatestMixin):

    def calc(self, data):
        return super().calc(data).where(lambda s: s >= 0)

class Factor(PositiveRatioLatestMixin, BaseFactor):
    factor_code = 'DIV_RATIO2'
    factor_name = '分红比率(负数置0)'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.VALUE.DIV_RATIO2 r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(DIVIDEND_YEAR_FIELD, window=1, sparse_ffill=True), Dependency(NP_Y_FIELD, window=1, sparse_ffill=True))
    masks = COMMON_MASKS
    post_processing = ()
    numerator_field = DIVIDEND_YEAR_FIELD
    denominator_field = NP_Y_FIELD
    denominator_subtract_fields = ()
    ratio_sign = 1.0
    ratio_scale = 1.0
    origin = 'research_replication'
    category = 'value'
    style = 'value'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['gild_cn_eq_stock_dividinfo_totalcashdivicomrmb', 'gild_cn_eq_stock_fininfo_is_y_npparentcompanyowners']
    upstream_factor_codes = []
    standardized_by = 'panyue'
