"""独立 standard factor — 不引用 research 路径."""

from __future__ import annotations
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency


_DEP_1M_HIGH  = Dependency("manual_cn_eq_stock_quote_1m_*_high",  window=1, intraday_1min=True)
_DEP_1M_LOW   = Dependency("manual_cn_eq_stock_quote_1m_*_low",   window=1, intraday_1min=True)
_DEP_1M_CLOSE = Dependency("manual_cn_eq_stock_quote_1m_*_close", window=1, intraday_1min=True)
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



class HfAggrAcdDaily(BaseFactor):
    """ACD 收集派发日聚合 (SPEC §3.2.1)."""
    factor_code = "HF_AGGR_ACD_DAILY"
    factor_name = "ACD收集派发日聚合"
    author = "panyue"
    version = "0.2.0"
    category = "momentum"
    market = "CN_STOCK"
    frequency = "D"
    description = "分钟级 ACD 累加 (DIF·sign), 跨午间断点过滤"
    origin = "matrix_derived"
    dependencies = (_DEP_1M_HIGH, _DEP_1M_LOW, _DEP_1M_CLOSE, _DEP_ADJ)

    def calc(self, data: dict) -> pd.Series:
        data = _apply_adj_factor(data, _F_HIGH, _F_LOW, _F_CLOSE, _F_OPEN)
        h, l, c = data[_F_HIGH], data[_F_LOW], data[_F_CLOSE]
        # DIF = C - IF(C>prev_C, min(L, prev_C), max(H, prev_C))
        prev_c = c.shift(1)
        # 跨午间断点处置 prev_c
        bp_mask = (c.index.hour == 13) & (c.index.minute == 1)
        prev_c.loc[bp_mask] = np.nan
        up = c > prev_c
        dif = c - np.where(up, np.minimum(l, prev_c), np.maximum(h, prev_c))
        # IF(C == prev_C, 0, DIF) 累加
        same = c == prev_c
        dif = np.where(same, 0, dif)
        return pd.Series(np.nansum(dif, axis=0), index=c.columns)



Factor = HfAggrAcdDaily
