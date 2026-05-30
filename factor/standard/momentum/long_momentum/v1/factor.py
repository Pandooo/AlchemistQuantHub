"""
Factor: LONG_MOMENTUM
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
CLOSE = 'ricequant_cn_eq_stock_quote_1d_close'
HIGH = 'ricequant_cn_eq_stock_quote_1d_high'
LOW = 'ricequant_cn_eq_stock_quote_1d_low'
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _long_momentum(close, high, low):
    ret = close.pct_change(fill_method=None)
    amplitude = (high - low) / close.shift(1)
    amplitude = amplitude.where(amplitude != 0)
    ret = ret * (amplitude / amplitude)
    ret160 = ret.tail(160)
    market_ret = ret160.mean(axis=1)
    excess_ret = ret160.sub(market_ret, axis=0)
    amp160 = amplitude.tail(160)
    low_amplitude_mask = amp160.rank(axis=1, pct=True).where(lambda_df(amp160.rank(axis=1, pct=True), 0.7))
    low_amplitude_mask = low_amplitude_mask / low_amplitude_mask
    y = (excess_ret * low_amplitude_mask).sum(min_count=1)
    ret20 = close.ffill().iloc[-1] / close.ffill().iloc[-21] - 1.0
    common = y.dropna().index.intersection(ret20.dropna().index)
    if len(common) < 5:
        return y
    x = ret20.loc[common].astype(float)
    y = y.loc[common].astype(float)
    x_centered = x - x.mean()
    y_centered = y - y.mean()
    var_x = (x_centered * x_centered).mean()
    if var_x == 0:
        return y_centered
    beta = (x_centered * y_centered).mean() / var_x
    alpha = y.mean() - beta * x.mean()
    return y - (alpha + beta * x)

def lambda_df(df, threshold):
    return df <= threshold

class Factor(BaseFactor):
    factor_code = 'LONG_MOMENTUM'
    factor_name = '长端动量'
    author = 'lintuoyu'
    version = '0.2.0'
    category = 'momentum'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '过去160日超额收益保留低振幅70%交易日后对20日反转回归取残差'
    origin = 'research_replication'
    dependencies = (Dependency(CLOSE, window=161), Dependency(HIGH, window=161), Dependency(LOW, window=161))
    masks = COMMON_MASKS
    post_processing = ()

    def calc(self, data):
        return _long_momentum(data[CLOSE], data[HIGH], data[LOW])
    origin = 'research_replication'
    category = 'momentum'
    style = 'momentum'
    source_path = 'factor/research/panyue/legacy_single_factors_daily'
    audit_status = 'passed'
    validation_status = 'accepted_with_residual'
    validation_scope = 'backtest_factors done + leakage audit PASS + align_full done'
    residual_explanation = None
    matrix_inputs = ['ricequant_cn_eq_stock_quote_1d_close', 'ricequant_cn_eq_stock_quote_1d_high', 'ricequant_cn_eq_stock_quote_1d_low']
    upstream_factor_codes = []
    standardized_by = 'panyue'
