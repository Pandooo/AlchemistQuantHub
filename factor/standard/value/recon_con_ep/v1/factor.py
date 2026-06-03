"""
Factor: RECON_CON_EP
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency

def _slog(x: pd.Series) -> pd.Series:
    """sign(x) · ln(|x| + 1)"""
    values = pd.to_numeric(x, errors='coerce')
    return np.sign(values) * np.log1p(np.abs(values))

def _cs_fill_winsorize(s: pd.Series) -> pd.Series:
    """截面中位数填充 + MAD 3 倍去极值"""
    if s.notna().sum() == 0:
        return s
    filled = s.fillna(s.median())
    med = filled.median()
    mad = (filled - med).abs().median()
    if mad < 1e-15:
        return filled
    return filled.clip(med - 3 * mad, med + 3 * mad)

def _regression_residual(a: pd.Series, b: pd.Series) -> pd.Series:
    """slog → fill → winsorize → OLS → residual"""
    sa = _cs_fill_winsorize(_slog(a))
    sb = _cs_fill_winsorize(_slog(b))
    mask = sa.notna() & sb.notna()
    n = mask.sum()
    if n < 10:
        return pd.Series(np.nan, index=a.index)
    y = sa[mask].values
    X = np.column_stack([sb[mask].values, np.ones(n)])
    beta, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
    result = pd.Series(np.nan, index=a.index)
    result[mask] = y - X @ beta
    return result

# Legacy derived matrices: FY0/FY1 selection should not be hidden in matrix
# storage. Use raw-state gogoal_cn_eq_stock_consensus_by_year_con_np and compute
# the fiscal-year blend in this consumer when this inactive v1 package is migrated.

class Factor(BaseFactor):
    factor_code = 'RECON_CON_EP'
    factor_name = '回归重构一致预期EP'
    author = 'panyue'
    version = '0.1.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'M'
    description = '一致预期滚动净利润对总市值截面回归残差'
    origin = 'research_replication'
    dependencies = (Dependency('ricequant_cn_eq_stock_valuation_1d_market_cap', window=1), Dependency('gogoal_cn_eq_stock_consensus_1d_con_np_fy0', window=1), Dependency('gogoal_cn_eq_stock_consensus_1d_con_np_fy1', window=1))
    post_processing = ()

    def calc(self, data):
        mv = data['ricequant_cn_eq_stock_valuation_1d_market_cap'].iloc[-1]
        fy0 = data['gogoal_cn_eq_stock_consensus_1d_con_np_fy0'].iloc[-1]
        fy1 = data['gogoal_cn_eq_stock_consensus_1d_con_np_fy1'].iloc[-1]
        bar_date = pd.Timestamp(data['ricequant_cn_eq_stock_valuation_1d_market_cap'].index[-1])
        m = bar_date.month
        con_np_roll = (12 - m) / 12 * fy0 + m / 12 * fy1
        return _regression_residual(con_np_roll, mv)
