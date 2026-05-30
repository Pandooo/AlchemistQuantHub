"""
Factor: NP_TTM_AVGADJ_ACCELERATION2
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
NP_TTM_FIELD = 'gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners'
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
    factor_code = 'NP_TTM_AVGADJ_ACCELERATION2'
    factor_name = 'TTM扣非归母净利润均值调整加速度(仅使用年报)'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'growth'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.GROWTH.NP_TTM_AVGADJ_ACCELERATION2 r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(NP_TTM_FIELD, window=316, sparse_ffill=True),)
    masks = COMMON_MASKS
    post_processing = ()
    source_field = NP_TTM_FIELD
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
    matrix_inputs = ['gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners']
    upstream_factor_codes = []
    standardized_by = 'panyue'
