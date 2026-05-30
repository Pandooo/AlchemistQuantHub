"""
Factor: AOG
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
CLOSE = 'ricequant_cn_eq_stock_quote_1d_close'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
OPEN = 'ricequant_cn_eq_stock_quote_1d_open'
ANN_DAYS_FIELD = 'gild_cn_eq_stock_fininfo_is_q_infopubldate_days'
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

class AnnouncementOpenGapMixin:

    def calc(self, data):
        date = pd.Timestamp(data[CLOSE].index[-1])
        current_days = (date - pd.Timestamp('1970-01-01')).days
        ann_days = _latest(data, ANN_DAYS_FIELD)
        prev_close = data[CLOSE].ffill().iloc[-2]
        gap = _safe_div(data[OPEN].iloc[-1], prev_close) - 1.0
        return gap.where(ann_days == current_days)

class Factor(AnnouncementOpenGapMixin, BaseFactor):
    factor_code = 'AOG'
    factor_name = '盈余公告次日开盘跳空超额'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'event'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.PEAD.AOG r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(CLOSE, window=2), Dependency(OPEN, window=1), Dependency(ANN_DAYS_FIELD, window=1, sparse_ffill=True))
    masks = COMMON_MASKS
    post_processing = ()
    origin = 'research_replication'
    category = 'sentiment'
    style = 'sentiment'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_quote_1d_close', 'ricequant_cn_eq_stock_quote_1d_open', 'gild_cn_eq_stock_fininfo_is_q_infopubldate_days']
    upstream_factor_codes = []
    standardized_by = 'panyue'
