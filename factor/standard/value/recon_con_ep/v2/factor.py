"""
Factor: RECON_CON_EP
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency, PostProcess

MV_FIELD = 'ricequant_cn_eq_stock_valuation_1d_market_cap'

INDUSTRY_FIELD = 'ricequant_cn_eq_stock_industry_change_industry_code'

# Legacy derived matrix: matrix storage should keep the supplier roll field only.
# Use raw-state gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll; any
# smoothing/blending must be implemented here when this factor is migrated.
CON_NP_ROLL_FIELD = 'gogoal_cn_eq_stock_consensus_roll_1d_con_np_roll'

_POST = (PostProcess('winsorize_mad_1', 'winsorize', {'sigma': 3.0, 'mode': 'clip'}, index=0), PostProcess('zscore_1', 'standardize', {'method': 'zscore'}, index=5), PostProcess('neutralize_size', 'neutralize', {'field': MV_FIELD, 'method': 'ols_residual', 'transform': 'log'}, index=10), PostProcess('neutralize_industry', 'neutralize', {'field': INDUSTRY_FIELD, 'method': 'demean', 'as_industry_dummy': True}, index=15), PostProcess('winsorize_mad_2', 'winsorize', {'sigma': 3.0, 'mode': 'clip'}, index=20), PostProcess('zscore_2', 'standardize', {'method': 'zscore'}, index=25))

def _slog(x: pd.Series) -> pd.Series:
    """sign(x) · ln(|x| + 1)"""
    s = pd.to_numeric(x, errors='coerce')
    arr = s.to_numpy(dtype='float64', na_value=np.nan)
    values = np.sign(arr) * np.log1p(np.abs(arr))
    return pd.Series(values, index=x.index, name=x.name)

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

class Factor(BaseFactor):
    factor_code = 'RECON_CON_EP'
    factor_name = '回归重构一致预期EP'
    author = 'panyue'
    version = '0.3.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'M'
    description = '一致预期滚动净利润对总市值截面回归残差'
    origin = 'research_replication'
    dependencies = (Dependency(MV_FIELD, window=1), Dependency(CON_NP_ROLL_FIELD, window=1))
    post_processing = _POST

    def calc(self, data):
        mv = data[MV_FIELD].iloc[-1]
        con_np_roll = data[CON_NP_ROLL_FIELD].iloc[-1]
        return _regression_residual(con_np_roll, mv)
