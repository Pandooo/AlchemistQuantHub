"""
Factor: NET_CASH_YTD
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
CF_Q_FIELD = 'gild_cn_eq_stock_fininfo_cf_q_netoperatecashflow'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _clean_series(series, index=None):
    if isinstance(series, pd.Series):
        return series.astype(float, errors='ignore').replace([np.inf, -np.inf], np.nan)
    return pd.Series(series, index=index, dtype='float64').replace([np.inf, -np.inf], np.nan)

def _latest(data, field):
    return _clean_series(data[field].iloc[-1])

class DirectLatestMixin:
    source_field = ''
    source_sign = 1.0

    def calc(self, data):
        return _latest(data, self.source_field) * self.source_sign

class Factor(DirectLatestMixin, BaseFactor):
    factor_code = 'NET_CASH_YTD'
    factor_name = 'YTD经营性净现金流'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'quality'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.PROFIT.NET_CASH_YTD r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(CF_Q_FIELD, window=1, sparse_ffill=True),)
    masks = COMMON_MASKS
    post_processing = ()
    source_field = CF_Q_FIELD
    source_sign = 1.0
    origin = 'research_replication'
    category = 'profit'
    style = 'profit'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['gild_cn_eq_stock_fininfo_cf_q_netoperatecashflow']
    upstream_factor_codes = []
    standardized_by = 'panyue'
