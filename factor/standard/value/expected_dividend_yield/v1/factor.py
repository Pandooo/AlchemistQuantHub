"""
Factor: EXPECTED_DIVIDEND_YIELD
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency, Mask

def _extract_recent_quarters(ffilled_arr: np.ndarray, n_quarters: int) -> np.ndarray:
    """从 sparse_ffilled (W, N_symbols) 数组提取每列最近 n 个 unique 值 (按时间顺序).

    sparse_ffill 把 sparse OTV ffill 到日历, 同一季的值会被连续重复. 通过
    'diff != 0 || nan→非nan' 识别值变化点 ≈ 季度披露点.

    返回: (n_quarters, N_symbols) 数组, 行 0 = 最早, 行 n-1 = 最新.
    若该列 unique 值不足 n_quarters 个, 早期行填 NaN.
    """
    w, n_sym = ffilled_arr.shape
    out = np.full((n_quarters, n_sym), np.nan, dtype=np.float64)
    for j in range(n_sym):
        col = ffilled_arr[:, j]
        col = col[~np.isnan(col)]
        if col.size == 0:
            continue
        if col.size == 1:
            unique_vals = col
        else:
            change_mask = np.empty(col.size, dtype=bool)
            change_mask[0] = True
            change_mask[1:] = col[1:] != col[:-1]
            unique_vals = col[change_mask]
        k = min(unique_vals.size, n_quarters)
        out[-k:, j] = unique_vals[-k:]
    return out

_ST_MASK = Mask(field='ricequant_cn_cs_st', rule='eq', value=1.0, name='st_excl')

# Legacy derived matrix: FY selection should not be hidden in matrix storage.
# Use raw-state gogoal_cn_eq_stock_consensus_by_year_con_np, then choose FY0/FY1
# in this consumer when this factor is migrated.
_M_CON_NP = 'gogoal_cn_eq_stock_consensus_1d_con_np_fy0'

# Legacy derived matrix: annual/3Y dividend aggregation belongs in the factor.
# Use raw-state gild_cn_eq_stock_dividinfo_event_totalcashdivicomrmb together
# with event_ifdividend/event_exdividate_days/event_eventprocedure as needed.
_M_DIV_3Y = 'gild_cn_eq_stock_dividinfo_totalcashdivicomrmb'

_M_NP_Y = 'gild_cn_eq_stock_fininfo_is_y_npparentcompanyowners'

_M_NP_TTM = 'gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners'

_M_UNALLOC = 'wind_cn_eq_stock_fininfo_bs_mrq_undistributed_profit'

_M_TOTALMV = 'ricequant_cn_eq_stock_valuation_1d_market_cap'

_PAYOUT_FLOOR = 0.0

_PAYOUT_CAP = 2.0

_HIST_YEARS = 3

class Factor(BaseFactor):
    """预期股息率 — 报告 §10 框架.

    expected_dividend = E[NP_year] × E[payout_ratio]  (NP_TTM > 0 时)
                     or E[unalloc]  × E[unalloc_payout] (NP_TTM <= 0, unalloc > 0)
    signal = expected_dividend / total_mv  (单位统一为元)
    """
    factor_code = 'EXPECTED_DIVIDEND_YIELD'
    factor_name = '预期股息率'
    author = 'panyue'
    version = '0.1.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'M'
    origin = 'research_replication'
    description = '国信 §10 框架: 预期净利润×3年历史支付率均值 / 总市值'
    dependencies = (Dependency(_M_CON_NP, window=1, sparse_ffill=True), Dependency(_M_TOTALMV, window=1), Dependency(_M_NP_TTM, window=1, sparse_ffill=True), Dependency(_M_UNALLOC, window=1, sparse_ffill=True), Dependency(_M_DIV_3Y, window=365 * 4, sparse_ffill=True), Dependency(_M_NP_Y, window=365 * 4, sparse_ffill=True))
    masks = (_ST_MASK,)
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        base_cols = data[_M_TOTALMV].columns

        def _reindex(df):
            return df.reindex(columns=base_cols)
        con_np = _reindex(data[_M_CON_NP]).iloc[-1] * 10000.0
        totalmv = data[_M_TOTALMV].iloc[-1]
        np_ttm = _reindex(data[_M_NP_TTM]).iloc[-1]
        unalloc = _reindex(data[_M_UNALLOC]).iloc[-1]
        div_arr = _reindex(data[_M_DIV_3Y]).values
        npy_arr = _reindex(data[_M_NP_Y]).values
        div_quarters = _extract_recent_quarters(div_arr, _HIST_YEARS)
        np_quarters = _extract_recent_quarters(npy_arr, _HIST_YEARS)
        div_sum = np.nansum(div_quarters, axis=0)
        np_sum = np.nansum(np_quarters, axis=0)
        with np.errstate(divide='ignore', invalid='ignore'):
            payout = np.where(np_sum > 0, div_sum / np_sum, np.nan)
        payout = np.clip(payout, _PAYOUT_FLOOR, _PAYOUT_CAP)
        unalloc_v = unalloc.values.astype(np.float64)
        with np.errstate(divide='ignore', invalid='ignore'):
            unalloc_payout = np.where(np.isfinite(unalloc_v) & (unalloc_v > 0), div_sum / unalloc_v, np.nan)
        unalloc_payout = np.clip(unalloc_payout, _PAYOUT_FLOOR, _PAYOUT_CAP)
        np_ttm_v = np_ttm.values.astype(np.float64)
        con_np_v = con_np.values.astype(np.float64)
        totalmv_v = totalmv.values.astype(np.float64)
        expected_div = np.full_like(con_np_v, np.nan, dtype=np.float64)
        mask_main = (np_ttm_v > 0) & (unalloc_v > 0) & np.isfinite(payout) & np.isfinite(con_np_v)
        expected_div = np.where(mask_main, con_np_v * payout, expected_div)
        mask_loss = (np_ttm_v <= 0) & (unalloc_v > 0) & np.isfinite(unalloc_payout)
        expected_div = np.where(mask_loss, unalloc_v * unalloc_payout, expected_div)
        with np.errstate(divide='ignore', invalid='ignore'):
            yield_pct = np.where(totalmv_v > 0, expected_div / totalmv_v, np.nan)
        yield_pct = np.clip(yield_pct, 0.0, 0.5)
        return pd.Series(yield_pct, index=base_cols, name=self.factor_code)
