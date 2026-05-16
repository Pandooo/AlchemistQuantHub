"""独立 standard factor — 不引用 research 路径."""

from __future__ import annotations
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency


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



class HfAggrCoppockDaily(BaseFactor):
    """Coppock 估波日聚合 (SPEC §3.6.1, 单日 daily 内只能近似)."""
    factor_code = "HF_AGGR_COPPOCK_DAILY"
    factor_name = "Coppock估波日聚合"
    author = "panyue"
    version = "0.2.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "近似: R(240)+R(480) 当日内退化为日内动量均值 [假设, 跨日比较需多日 window]"
    origin = "matrix_derived"
    dependencies = (_DEP_1M_CLOSE, _DEP_ADJ)

    def calc(self, data: dict) -> pd.Series:
        data = _apply_adj_factor(data, _F_HIGH, _F_LOW, _F_CLOSE, _F_OPEN)
        # 注: 完整 Coppock 需要前 1-2 日数据 (R(240)/R(480) 跨日比较),
        # 单日窗口 window=1 只能算日内动量近似. 完整实现需 window=3 + 跨日同位 close 差.
        # SPEC §3.6.1 标 [假设], backtest 后若 IC 偏差 >30% 升级到 window=3.
        c = data[_F_CLOSE]
        # 日内动量: 各 τ 相对开盘的涨跌幅
        c0 = c.iloc[0]
        rc = (c - c0) / c0 * 100
        return rc.mean(axis=0)



Factor = HfAggrCoppockDaily
