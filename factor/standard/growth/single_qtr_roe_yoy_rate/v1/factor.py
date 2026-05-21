"""
Factor: SINGLE_QTR_ROE_YOY_RATE
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency, Mask, WINSORIZE_3SIGMA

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

_M_TOTALMV = 'gild_cn_eq_stock_valuation_1d_totalmv'

_M_NP_Q = 'gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners'

_M_SE = 'gild_cn_eq_stock_fininfo_bs_pit_sewithoutmi'

_ROE_EPS_FLOOR = 0.005

_QTR_WINDOW = 500

class Factor(BaseFactor):
    """单季 ROE 同比比率 (相对变化率).

    ROE_q = NP_q / avg(SE_q_end, SE_q-1_end)
    signal = (ROE_q(t) - ROE_q(t-4)) / max(|ROE_q(t-4)|, 0.005)
    """
    factor_code = 'SINGLE_QTR_ROE_YOY_RATE'
    factor_name = '单季ROE同比比率'
    author = 'panyue'
    version = '0.1.0'
    category = 'growth'
    market = 'CN_STOCK'
    frequency = 'M'
    origin = 'research_replication'
    description = '(ROE_q - ROE_q-4) / |ROE_q-4|, ROE_q=单季归母净利/平均归母权益'
    dependencies = (Dependency(_M_TOTALMV, window=1), Dependency(_M_NP_Q, window=_QTR_WINDOW, sparse_ffill=True), Dependency(_M_SE, window=_QTR_WINDOW, sparse_ffill=True))
    masks = (_ST_MASK,)
    post_processing = (WINSORIZE_3SIGMA,)

    def calc(self, data: dict) -> pd.Series:
        base_cols = data[_M_TOTALMV].columns
        np_arr = data[_M_NP_Q].reindex(columns=base_cols).values
        se_arr = data[_M_SE].reindex(columns=base_cols).values
        cols = base_cols
        np_quarters = _extract_recent_quarters(np_arr, 5)
        se_quarters = _extract_recent_quarters(se_arr, 6)
        avg_se_t = (se_quarters[5, :] + se_quarters[4, :]) / 2.0
        avg_se_t4 = (se_quarters[1, :] + se_quarters[0, :]) / 2.0
        with np.errstate(divide='ignore', invalid='ignore'):
            roe_t = np.where(np.abs(avg_se_t) > 0.001, np_quarters[4, :] / avg_se_t, np.nan)
            roe_t4 = np.where(np.abs(avg_se_t4) > 0.001, np_quarters[0, :] / avg_se_t4, np.nan)
        denom = np.maximum(np.abs(roe_t4), _ROE_EPS_FLOOR)
        with np.errstate(divide='ignore', invalid='ignore'):
            sig = (roe_t - roe_t4) / denom
        return pd.Series(sig, index=cols, name=self.factor_code)
