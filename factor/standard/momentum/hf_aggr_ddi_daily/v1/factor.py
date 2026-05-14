"""独立 standard factor — 不引用 research 路径."""

from __future__ import annotations
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency


_DEP_1M_HIGH  = Dependency("manual_cn_eq_stock_quote_1m_*_high",  window=1, intraday_1min=True)
_DEP_1M_LOW   = Dependency("manual_cn_eq_stock_quote_1m_*_low",   window=1, intraday_1min=True)
_DEP_ADJ      = Dependency("gild_cn_eq_stock_quote_1d_adj_factor", sparse_ffill=True, window=1)
_F_HIGH  = "manual_cn_eq_stock_quote_1m_*_high"
_F_LOW   = "manual_cn_eq_stock_quote_1m_*_low"
_F_OPEN  = "manual_cn_eq_stock_quote_1m_*_open"
_F_CLOSE = "manual_cn_eq_stock_quote_1m_*_close"
_F_VOL   = "manual_cn_eq_stock_quote_1m_*_vol"
_F_ADJ   = "gild_cn_eq_stock_quote_1d_adj_factor"



def _apply_adj_factor(data: dict, *fields: str) -> dict:
    """对 1min OHLC 应用 adj_factor 前复权 (当日 adj_factor × 1min close/high/low/open).

    adj_factor 是日频 (sparse_ffill 后, 每个 bar_date 一行), 乘以当日所有 241 根 1min 价格.
    成交量不复权 (原始手数不受除权影响).
    ★ 优化: 使用 .values 做 numpy broadcast 避免 pandas DataFrame 运算开销 (~50% 加速)
    """
    adj = data.get(_F_ADJ)
    if adj is None or adj.empty:
        return data
    adj_row = adj.iloc[-1] if len(adj) > 0 else None
    if adj_row is None:
        return data
    out = dict(data)
    for f in fields:
        if f in out and f != _F_VOL:
            df = out[f]
            adj_aligned = adj_row.reindex(df.columns).fillna(1.0).values.astype(float)
            out[f] = pd.DataFrame(df.values * adj_aligned, index=df.index, columns=df.columns)
    return out



class HfAggrDdiDaily(BaseFactor):
    """DDI 日聚合 (SPEC §3.2.4)."""
    factor_code = "HF_AGGR_DDI_DAILY"
    factor_name = "DDI日聚合"
    author = "panyue"
    version = "0.2.0"
    category = "momentum"
    market = "CN_STOCK"
    frequency = "D"
    description = "分钟级 DMZ/DMF 净比"
    origin = "matrix_derived"
    dependencies = (_DEP_1M_HIGH, _DEP_1M_LOW, _DEP_ADJ)

    def calc(self, data: dict) -> pd.Series:
        data = _apply_adj_factor(data, _F_HIGH, _F_LOW, _F_CLOSE, _F_OPEN)
        h, l = data[_F_HIGH], data[_F_LOW]
        sum_hl = h + l
        prev_sum_hl = sum_hl.shift(1)
        # 跨午间断点
        bp_mask = (h.index.hour == 13) & (h.index.minute == 1)
        prev_sum_hl.loc[bp_mask] = np.nan
        # max(|H-prev_H|, |L-prev_L|)
        diff_h = (h - h.shift(1)).abs()
        diff_l = (l - l.shift(1)).abs()
        diff_h.loc[bp_mask] = np.nan
        diff_l.loc[bp_mask] = np.nan
        max_diff = np.maximum(diff_h, diff_l)
        dmz = np.where(sum_hl > prev_sum_hl, max_diff, 0)
        dmf = np.where(sum_hl < prev_sum_hl, max_diff, 0)
        sum_dmz = np.nansum(dmz, axis=0)
        sum_dmf = np.nansum(dmf, axis=0)
        denom = sum_dmz + sum_dmf
        result = np.where(denom != 0, (sum_dmz - sum_dmf) / denom, 0)
        return pd.Series(result, index=h.columns)



Factor = HfAggrDdiDaily
