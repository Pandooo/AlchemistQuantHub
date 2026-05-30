"""
Factor: FORECAST_NP_YOY_FY2_WIND
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
GOGOAL_FORECAST_NP_FY1 = 'gogoal_cn_eq_stock_forecast_np_fy1_med'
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

def _pct_change_latest(frame, lookback, min_count):
    clean = _numeric_ffill(frame)
    if len(clean) <= lookback:
        return _latest({'_': frame}, '_') * np.nan
    current = clean.iloc[-1]
    base = clean.iloc[-lookback - 1]
    valid = frame.tail(lookback).count() >= min_count
    return (_safe_div(current, base) - 1.0).where(valid)

class PctChangeMixin:
    source_field = ''
    lookback = 252
    min_count = 180
    source_sign = 1.0

    def calc(self, data):
        return _pct_change_latest(data[self.source_field], self.lookback, self.min_count) * self.source_sign

class Factor(PctChangeMixin, BaseFactor):
    factor_code = 'FORECAST_NP_YOY_FY2_WIND'
    factor_name = '下一年度一致预期净利润同比增速(Wind)'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'growth'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.GROWTH.FORECAST_NP_YOY_FY2_WIND r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(GOGOAL_FORECAST_NP_FY1, window=253),)
    masks = COMMON_MASKS
    post_processing = ()
    source_field = GOGOAL_FORECAST_NP_FY1
    lookback = 252
    min_count = 189
    source_sign = 1.0
    origin = 'research_replication'
    category = 'growth'
    style = 'growth'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['gogoal_cn_eq_stock_forecast_np_fy1_med']
    upstream_factor_codes = []
    standardized_by = 'panyue'
