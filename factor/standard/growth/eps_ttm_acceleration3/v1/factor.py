"""
Factor: EPS_TTM_ACCELERATION3
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
GOGOAL_FORECAST_EPS_FY1 = 'gogoal_cn_eq_stock_forecast_eps_fy1_med'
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

def _numeric_ffill(frame):
    return frame.infer_objects(copy=False).ffill()

def _acceleration_latest(frame, lookback, lag):
    clean = _numeric_ffill(frame)
    if len(clean) <= lookback + lag:
        return _latest({'_': frame}, '_') * np.nan
    now = _safe_div(clean.iloc[-1], clean.iloc[-lookback - 1]) - 1.0
    prev = _safe_div(clean.iloc[-lag - 1], clean.iloc[-lookback - lag - 1]) - 1.0
    return now - prev

class AccelerationMixin:
    source_field = ''
    lookback = 252
    lag = 63
    source_sign = 1.0

    def calc(self, data):
        return _acceleration_latest(data[self.source_field], self.lookback, self.lag) * self.source_sign

class Factor(AccelerationMixin, BaseFactor):
    factor_code = 'EPS_TTM_ACCELERATION3'
    factor_name = 'EPS加速(TTM，使用年报和一季报)'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'growth'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.GROWTH.EPS_TTM_ACCELERATION3 r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(GOGOAL_FORECAST_EPS_FY1, window=316),)
    masks = COMMON_MASKS
    post_processing = ()
    source_field = GOGOAL_FORECAST_EPS_FY1
    lookback = 252
    lag = 63
    source_sign = 1.0
    origin = 'research_replication'
    category = 'growth'
    style = 'growth'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['gogoal_cn_eq_stock_forecast_eps_fy1_med']
    upstream_factor_codes = []
    standardized_by = 'panyue'
