"""
Factor: NP_Q_STDADJ_PBADJ_ACCELERATION
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
PB_RATIO = 'ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr'
NP_Q_FIELD = 'gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners'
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

class StdAdjustedAccelerationMixin:
    source_field = ''
    pb_adjust = False

    def calc(self, data):
        frame = _numeric_ffill(data[self.source_field])
        accel = _acceleration_latest(frame, 252, 63)
        growth = frame.pct_change(252, fill_method=None).tail(756)
        out = _safe_div(accel, growth.std().where(lambda s: s != 0))
        if self.pb_adjust and PB_RATIO in data:
            out = out - data[PB_RATIO].tail(252).rank(axis=0, pct=True).iloc[-1].reindex(out.index)
        return out

class Factor(StdAdjustedAccelerationMixin, BaseFactor):
    factor_code = 'NP_Q_STDADJ_PBADJ_ACCELERATION'
    factor_name = '单季度扣非归母净利润标准差调整PB调整加速度'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'growth'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.GROWTH.NP_Q_STDADJ_PBADJ_ACCELERATION r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(NP_Q_FIELD, window=756, sparse_ffill=True), Dependency(PB_RATIO, window=252))
    masks = COMMON_MASKS
    post_processing = ()
    source_field = NP_Q_FIELD
    pb_adjust = True
    origin = 'research_replication'
    category = 'growth'
    style = 'growth'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners', 'ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr']
    upstream_factor_codes = []
    standardized_by = 'panyue'
