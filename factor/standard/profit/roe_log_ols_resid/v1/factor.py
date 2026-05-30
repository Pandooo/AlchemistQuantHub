"""
Factor: ROE_LOG_OLS_RESID
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
MARKET_CAP = 'ricequant_cn_eq_stock_valuation_1d_market_cap'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _clean_series(series, index=None):
    if isinstance(series, pd.Series):
        return series.astype(float, errors='ignore').replace([np.inf, -np.inf], np.nan)
    return pd.Series(series, index=index, dtype='float64').replace([np.inf, -np.inf], np.nan)

def _latest(data, field):
    return _clean_series(data[field].iloc[-1])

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

class ResidualPairMixin:
    y_field = ''
    x_field = ''
    resid_sign = 1.0
    log_y = False
    log_x = False

    def calc(self, data):
        return _cross_section_residual(_latest(data, self.y_field), _latest(data, self.x_field), log_y=self.log_y, log_x=self.log_x) * self.resid_sign

class Factor(ResidualPairMixin, BaseFactor):
    factor_code = 'ROE_LOG_OLS_RESID'
    factor_name = 'ROE单季度自然对数回归残差(OLS)'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'quality'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.PROFIT.ROE_LOG_OLS_RESID r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency('ROE_Q', window=1), Dependency(MARKET_CAP, window=1))
    masks = COMMON_MASKS
    post_processing = ()
    y_field = 'ROE_Q'
    x_field = MARKET_CAP
    resid_sign = 1.0
    log_y = True
    log_x = True
    origin = 'research_replication'
    category = 'profit'
    style = 'profit'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_valuation_1d_market_cap']
    upstream_factor_codes = ['ROE_Q']
    standardized_by = 'panyue'
