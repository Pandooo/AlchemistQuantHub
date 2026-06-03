"""
Factor: RECON_DIV_YIELD_TTM
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency, PostProcess

MV_FIELD = 'ricequant_cn_eq_stock_valuation_1d_market_cap'

INDUSTRY_FIELD = 'ricequant_cn_eq_stock_industry_change_industry_code'

DIV_CASH_FIELD = 'gild_cn_eq_stock_dividinfo_event_totalcashdivicomrmb'

DIV_FLAG_FIELD = 'gild_cn_eq_stock_dividinfo_event_ifdividend'

DIV_PROC_FIELD = 'gild_cn_eq_stock_dividinfo_event_eventprocedure'

DIV_EXDATE_FIELD = 'gild_cn_eq_stock_dividinfo_event_exdividate_days'

_IMPLEMENTED_DIV_PROC = 3131.0

_DIVIDEND_YES = 1.0

_DAY_NS = 86400000000000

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

def _epoch_day(ts: pd.Timestamp) -> int:
    return int(pd.Timestamp(ts).normalize().value // _DAY_NS)

def _implemented_cash_dividend_sum(data: dict, *, asof_date: pd.Timestamp, trailing_days: int) -> pd.Series:
    """Sum implemented cash-dividend events by ex-dividend date."""
    cash = data[DIV_CASH_FIELD]
    base_cols = cash.columns
    flag = data[DIV_FLAG_FIELD].reindex(index=cash.index, columns=base_cols)
    proc = data[DIV_PROC_FIELD].reindex(index=cash.index, columns=base_cols)
    exday = data[DIV_EXDATE_FIELD].reindex(index=cash.index, columns=base_cols)
    end_day = _epoch_day(asof_date)
    start_day = end_day - int(trailing_days)
    valid = cash.gt(0.0) & flag.eq(_DIVIDEND_YES) & proc.eq(_IMPLEMENTED_DIV_PROC) & exday.gt(start_day) & exday.le(end_day)
    return cash.where(valid).sum(axis=0, min_count=1)

class Factor(BaseFactor):
    factor_code = 'RECON_DIV_YIELD_TTM'
    factor_name = '回归重构股息率TTM'
    author = 'panyue'
    version = '0.3.1'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'M'
    description = 'TTM分红对总市值截面回归残差'
    origin = 'research_replication'
    dependencies = (Dependency(MV_FIELD, window=1), Dependency(DIV_CASH_FIELD, window=1000, preserve_pit_history=True), Dependency(DIV_FLAG_FIELD, window=1000, preserve_pit_history=True), Dependency(DIV_PROC_FIELD, window=1000, preserve_pit_history=True), Dependency(DIV_EXDATE_FIELD, window=1000, preserve_pit_history=True))
    post_processing = _POST

    def calc(self, data):
        mv = data[MV_FIELD].iloc[-1]
        asof_date = pd.Timestamp(data[MV_FIELD].index[-1])
        div_ttm = _implemented_cash_dividend_sum(data, asof_date=asof_date, trailing_days=365).reindex(mv.index)
        return _regression_residual(div_ttm, mv)
