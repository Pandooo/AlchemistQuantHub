"""
Factor: SP_LOG_OLS_RESID
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
MARKET_CAP = 'ricequant_cn_eq_stock_valuation_1d_market_cap'
OP_TTM_FIELD = 'gild_cn_eq_stock_fininfo_is_ttm_totaloperatingrevenue'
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

def _cross_section_residual(y, x, *, log_y=False, log_x=False):
    y = _clean_series(y)
    x = _clean_series(x).reindex(y.index)
    if log_y:
        y = pd.Series(np.log(y.where(y > 0)), index=y.index)
    if log_x:
        x = pd.Series(np.log(x.where(x > 0)), index=x.index)
    common = y.dropna().index.intersection(x.dropna().index)
    out = pd.Series(np.nan, index=y.index)
    if len(common) < 5:
        return out
    xv = x.loc[common]
    yv = y.loc[common]
    xc = xv - xv.mean()
    var_x = (xc * xc).mean()
    if not np.isfinite(var_x) or var_x == 0:
        return y - y.mean()
    beta = (xc * (yv - yv.mean())).mean() / var_x
    alpha = yv.mean() - beta * xv.mean()
    out.loc[common] = yv - (alpha + beta * xv)
    return out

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

class SalesPriceResidualMixin(RatioLatestMixin):

    def calc(self, data):
        base = _safe_div(_latest(data, self.numerator_field), _latest(data, self.denominator_field))
        return _cross_section_residual(base, _latest(data, MARKET_CAP), log_y=True, log_x=True)

class Factor(SalesPriceResidualMixin, BaseFactor):
    factor_code = 'SP_LOG_OLS_RESID'
    factor_name = '市销率自然对数回归残差(OLS)'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.VALUE.SP_LOG_OLS_RESID r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(OP_TTM_FIELD, window=1, sparse_ffill=True), Dependency(MARKET_CAP, window=1))
    masks = COMMON_MASKS
    post_processing = ()
    numerator_field = OP_TTM_FIELD
    denominator_field = MARKET_CAP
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
    matrix_inputs = ['gild_cn_eq_stock_fininfo_is_ttm_totaloperatingrevenue', 'ricequant_cn_eq_stock_valuation_1d_market_cap']
    upstream_factor_codes = []
    standardized_by = 'panyue'
