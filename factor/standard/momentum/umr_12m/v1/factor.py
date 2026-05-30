"""
Factor: UMR_12M
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
CLOSE = 'ricequant_cn_eq_stock_quote_1d_close'
HIGH = 'ricequant_cn_eq_stock_quote_1d_high'
LOW = 'ricequant_cn_eq_stock_quote_1d_low'
PREV_CLOSE = 'ricequant_cn_eq_stock_quote_1d_prev_close'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
MARKET_RETURN = 'wind_cn_eq_stock_market_1d_wanda_return'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _momentum_true_range(high, low, prev_close):
    tr1 = ((high - low) / prev_close).abs()
    tr2 = ((high - prev_close) / prev_close).abs()
    tr3 = ((prev_close - low) / prev_close).abs()
    tr = tr1.where((tr1 >= tr2) | tr2.isna(), tr2)
    return tr.where((tr >= tr3) | tr3.isna(), tr3)

def _time_decay_weights(length):
    h = length / 2.0
    raw = np.array([2 ** (-1.0 * (length - j) / h) for j in range(1, length + 1)], dtype='float64')
    denom = np.array([2 ** (-1.0 * x / h) for x in range(length)], dtype='float64').sum()
    return raw / denom

class RiskAdjustedMomentumMixin:
    lookback = 20
    min_count = 15

    def calc(self, data):
        if len(data[CLOSE]) <= self.lookback:
            return pd.Series(np.nan, index=data[CLOSE].columns)
        close = data[CLOSE].ffill()
        stock_ret = close.pct_change(fill_method=None)
        market_ret = data[MARKET_RETURN].astype(float)
        excess = stock_ret - market_ret.reindex(index=stock_ret.index, columns=stock_ret.columns)
        tr = _momentum_true_range(data[HIGH], data[LOW], data[PREV_CLOSE])
        risk = tr.rolling(10, min_periods=10).mean() - tr
        weighted = excess * risk.reindex(index=excess.index, columns=excess.columns)
        tail = weighted.tail(self.lookback)
        if len(tail) < self.lookback:
            return pd.Series(np.nan, index=close.columns)
        weights = pd.Series(_time_decay_weights(self.lookback), index=tail.index)
        valid = tail.count() >= self.min_count
        return (tail.mul(weights, axis=0).mean() * 100.0 * self.lookback).where(valid)

class Factor(RiskAdjustedMomentumMixin, BaseFactor):
    factor_code = 'UMR_12M'
    factor_name = '12个月风险溢价调整动量'
    author = 'lintuoyu'
    version = '0.2.1'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.MOMENTUM.UMR_12M r3 全量迁移; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (Dependency(CLOSE, window=251), Dependency(HIGH, window=260), Dependency(LOW, window=260), Dependency(PREV_CLOSE, window=260), Dependency(MARKET_RETURN, window=251))
    masks = COMMON_MASKS
    post_processing = ()
    lookback = 250
    min_count = 187
    origin = 'research_replication'
    category = 'momentum'
    style = 'momentum'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_quote_1d_close', 'ricequant_cn_eq_stock_quote_1d_high', 'ricequant_cn_eq_stock_quote_1d_low', 'ricequant_cn_eq_stock_quote_1d_prev_close', 'wind_cn_eq_stock_market_1d_wanda_return']
    upstream_factor_codes = []
    standardized_by = 'panyue'
