"""
Factor: SUE
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
NP_Q_FIELD = 'gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _clean_series(series, index=None):
    if isinstance(series, pd.Series):
        return series.astype(float, errors='ignore').replace([np.inf, -np.inf], np.nan)
    return pd.Series(series, index=index, dtype='float64').replace([np.inf, -np.inf], np.nan)

def _safe_div(numerator, denominator):
    den = _clean_series(denominator)
    den = den.where(den != 0)
    num = _clean_series(numerator, index=den.index)
    return num.div(den).replace([np.inf, -np.inf], np.nan)

def _numeric_ffill(frame):
    return frame.infer_objects(copy=False).ffill()

class SurpriseMixin:
    source_field = ''
    surprise_window = 756
    source_sign = 1.0

    def calc(self, data):
        frame = _numeric_ffill(data[self.source_field])
        current = _clean_series(frame.iloc[-1])
        hist = frame.iloc[:-1].tail(self.surprise_window)
        std = hist.std().where(lambda s: s != 0)
        return _safe_div(current - hist.mean(), std) * self.source_sign

class Factor(SurpriseMixin, BaseFactor):
    factor_code = 'SUE'
    factor_name = '标准化预期外盈利'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'growth'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.GROWTH.SUE r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(NP_Q_FIELD, window=756, sparse_ffill=True),)
    masks = COMMON_MASKS
    post_processing = ()
    source_field = NP_Q_FIELD
    surprise_window = 756
    source_sign = 1.0
    origin = 'research_replication'
    category = 'growth'
    style = 'growth'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners']
    upstream_factor_codes = []
    standardized_by = 'panyue'
