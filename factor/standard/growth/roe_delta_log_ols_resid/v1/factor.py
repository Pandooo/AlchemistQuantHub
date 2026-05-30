"""
Factor: ROE_DELTA_LOG_OLS_RESID
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
NP_Q_FIELD = 'gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners'
EQUITY_FIELD = 'gild_cn_eq_stock_fininfo_bs_pit_sewithoutmi'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _clean_series(series, index=None):
    if isinstance(series, pd.Series):
        return series.astype(float, errors='ignore').replace([np.inf, -np.inf], np.nan)
    return pd.Series(series, index=index, dtype='float64').replace([np.inf, -np.inf], np.nan)

def _latest(data, field):
    return _clean_series(data[field].iloc[-1])

def _numeric_ffill(frame):
    return frame.infer_objects(copy=False).ffill()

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

def _signed_log(series):
    series = _clean_series(series)
    return np.sign(series) * np.log(series.abs() + 1.0)

def _winsorize_quantile_filter(series, lower=0.005, upper=0.995):
    series = _clean_series(series)
    valid = series.dropna()
    if len(valid) < 5:
        return series * np.nan
    lo = valid.quantile(lower)
    hi = valid.quantile(upper)
    return series.where((series > lo) & (series < hi))

def _signed_log_ols_residual(y, x):
    """Legacy get_ratio_factor: signed-log OLS without intercept + 0.5/99.5 filter."""
    y = _winsorize_quantile_filter(y)
    x = _winsorize_quantile_filter(x).reindex(y.index)
    common = y.dropna().index.intersection(x.dropna().index)
    out = pd.Series(np.nan, index=y.index)
    if len(common) < 5:
        return out
    yv = _signed_log(y.loc[common])
    xv = _signed_log(x.loc[common])
    denom = float((xv * xv).sum())
    if not np.isfinite(denom) or denom == 0.0:
        return out
    beta = float((xv * yv).sum() / denom)
    resid = yv - beta * xv
    out.loc[common] = _winsorize_quantile_filter(resid)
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
    factor_code = 'ROE_DELTA_LOG_OLS_RESID'
    factor_name = 'ROE单季度增长率自然对数回归残差(OLS)'
    author = 'lintuoyu'
    version = '0.2.1'
    category = 'growth'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.GROWTH.ROE_DELTA_LOG_OLS_RESID r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(NP_Q_FIELD, window=253, sparse_ffill=True), Dependency(EQUITY_FIELD, window=1, sparse_ffill=True))
    masks = COMMON_MASKS
    post_processing = ()

    def calc(self, data):
        np_frame = _numeric_ffill(data[NP_Q_FIELD])
        if len(np_frame) <= 252:
            return pd.Series(np.nan, index=np_frame.columns)
        delta_np = _clean_series(np_frame.iloc[-1]) - _clean_series(np_frame.iloc[-253])
        equity = _latest(data, EQUITY_FIELD).reindex(delta_np.index)
        return _signed_log_ols_residual(delta_np, equity)
    origin = 'research_replication'
    category = 'growth'
    style = 'growth'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners', 'gild_cn_eq_stock_fininfo_bs_pit_sewithoutmi']
    upstream_factor_codes = []
    standardized_by = 'panyue'
