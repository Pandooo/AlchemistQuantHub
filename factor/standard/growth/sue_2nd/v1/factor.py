"""
Factor: SUE_2ND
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

def _quarterly_point(frame, quarters_back, *, quarter_days=63):
    pos = 1 + quarters_back * quarter_days
    if len(frame) < pos:
        return pd.Series(np.nan, index=frame.columns)
    return _clean_series(frame.iloc[-pos])

def _sue_second_order(frame):
    """Approximate legacy SUE_2ND from PIT daily-expanded quarterly net profit."""
    clean = _numeric_ffill(frame)
    points = [_quarterly_point(clean, i) for i in range(14)]
    yoy = [points[i] - points[i + 4] for i in range(10)]
    current_yoy = yoy[0]
    previous_yoy = yoy[1]
    qoq_lags = [yoy[i] - yoy[i + 1] for i in range(1, 9)]
    qoq_frame = pd.DataFrame(qoq_lags)
    valid = qoq_frame.count() >= 6
    std = qoq_frame.std().where(lambda s: s != 0)
    expected = previous_yoy + qoq_frame.mean()
    return _safe_div(current_yoy - expected, std).where(valid)

class Factor(BaseFactor):
    factor_code = 'SUE_2ND'
    factor_name = '标准化预期外盈利加速'
    author = 'lintuoyu'
    version = '0.2.1'
    category = 'growth'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.GROWTH.SUE_2ND r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(NP_Q_FIELD, window=820, sparse_ffill=True),)
    masks = COMMON_MASKS
    post_processing = ()

    def calc(self, data):
        return _sue_second_order(data[NP_Q_FIELD])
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
