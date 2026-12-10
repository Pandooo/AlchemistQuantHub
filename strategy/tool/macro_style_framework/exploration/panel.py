"""共用面板: 信号日历 / 股票域 / 持有期收益 (r3 起使用; r2 首版内联了同一套逻辑, 落地阶段统一改用本模块)。

口径 (SPEC.3 / SPEC.6): 月末出信号, 次月首个交易日收盘换仓; 域 = 全 A 剔除 ST、上市不足 120 个交易日、
信号日停牌或无成交、无流通市值。
"""
from __future__ import annotations

import os

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

ROOT = Path(__file__).resolve().parents[4]
LIVE = os.environ.get("STYLE_LIVE") == "1"                     # 延伸模式 (SPEC.4.30)
SIG_START, SIG_END = "2009-12-01", ("2099-12-31" if LIVE else "2026-05-31")
LOAD_START, LOAD_END = "2009-06-01", ("2099-12-31" if LIVE else "2026-07-10")
MIN_LISTED_DAYS = 120


def mat(adapter: MatrixAdapter, name: str, start: str = LOAD_START, end: str = LOAD_END) -> pd.DataFrame:
    df = adapter.get_matrix(name)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df[df.index.notna()]          # 个别 matrix 的索引里混有空日期行, 不剔除会让按日期切片报错
    return df.sort_index().loc[start:end]


def at(df: pd.DataFrame, dates: pd.DatetimeIndex, cols: pd.Index, limit: int = 5) -> pd.DataFrame:
    out = df.reindex(df.index.union(dates)).sort_index()
    if limit > 0:
        out = out.ffill(limit=limit)
    return out.reindex(dates).reindex(columns=cols)


def load_score(code: str) -> pd.DataFrame:
    df = pd.read_parquet(ROOT / ".data" / "factor" / "result" / code / "score.parquet")
    df.index = pd.to_datetime(df.index)
    return df.sort_index().loc[LOAD_START:LOAD_END]


@dataclass
class Panel:
    sig: pd.DatetimeIndex       # 信号月末
    entry: pd.DatetimeIndex     # 次月首个交易日 (收盘买入)
    exit_: pd.DatetimeIndex     # 再次月首个交易日 (收盘卖出)
    cols: pd.Index
    univ: pd.DataFrame          # sig × 股票, bool
    ret: pd.DataFrame           # sig × 股票, 持有期收益
    mv: pd.DataFrame            # sig × 股票, 流通市值


def load_panel() -> Panel:
    a = MatrixAdapter()
    px = mat(a, "ricequant_cn_eq_stock_quote_1d_close_adj", "2000-01-01")
    listed_days = px.notna().cumsum().loc[LOAD_START:]
    px = px.loc[LOAD_START:].ffill()
    cols, days = px.columns, px.index
    amt = mat(a, "ricequant_cn_eq_stock_quote_1d_total_turnover").reindex(columns=cols)
    mv = mat(a, "gild_cn_eq_stock_valuation_1d_negotiablemv").reindex(columns=cols)
    st = mat(a, "ricequant_cn_cs_st").reindex(columns=cols)
    susp = mat(a, "ricequant_cn_eq_stock_quote_1d_suspended").reindex(columns=cols)
    ser = pd.Series(days, index=days)
    month_last = ser.groupby([days.year, days.month]).last()
    entry_all = pd.DatetimeIndex(ser.groupby([days.year, days.month]).first().values)
    sig = pd.DatetimeIndex(month_last[(month_last >= SIG_START) & (month_last <= SIG_END)].values)
    entry = pd.DatetimeIndex([entry_all[entry_all > d][0] for d in sig])
    exit_ = pd.DatetimeIndex(list(entry[1:]) + [entry_all[entry_all > entry[-1]][0]])
    mv_s = at(mv, sig, cols)
    univ = ((at(listed_days, sig, cols, 0) >= MIN_LISTED_DAYS) & at(st, sig, cols, 0).isna()
            & at(susp, sig, cols, 0).isna() & (at(amt, sig, cols, 0) > 0) & mv_s.notna() & (mv_s > 0))
    ret = pd.DataFrame(px.reindex(exit_).values / px.reindex(entry).values - 1, index=sig, columns=cols)
    return Panel(sig=sig, entry=entry, exit_=exit_, cols=cols, univ=univ, ret=ret, mv=mv_s)
