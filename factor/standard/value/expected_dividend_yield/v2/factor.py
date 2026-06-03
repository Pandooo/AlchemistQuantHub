"""Factor: EXPECTED_DIVIDEND_YIELD
SPEC: factor/research/panyue/expected_dividend_yield/SPEC.md

Migration fix from standard v1:
- choose GoGoal consensus FY0 inside this consumer;
- aggregate 3Y cash dividends from raw-state dividend event matrices.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency


CON_NP_BY_YEAR_FIELD = "gogoal_cn_eq_stock_consensus_by_year_con_np"
DIV_CASH_FIELD = "gild_cn_eq_stock_dividinfo_event_totalcashdivicomrmb"
DIV_FLAG_FIELD = "gild_cn_eq_stock_dividinfo_event_ifdividend"
DIV_PROC_FIELD = "gild_cn_eq_stock_dividinfo_event_eventprocedure"
DIV_EXDATE_FIELD = "gild_cn_eq_stock_dividinfo_event_exdividate_days"
NP_Y_FIELD = "gild_cn_eq_stock_fininfo_is_y_npparentcompanyowners"
NP_TTM_FIELD = "gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners"
UNALLOC_FIELD = "wind_cn_eq_stock_fininfo_bs_mrq_undistributed_profit"
MARKET_CAP_FIELD = "ricequant_cn_eq_stock_valuation_1d_market_cap"

FY_OFFSET = 0
HIST_YEARS = 3
PAYOUT_FLOOR = 0.0
PAYOUT_CAP = 2.0
YIELD_FLOOR = 0.0
YIELD_CAP = 0.5
DIVIDEND_YES = 1.0
IMPLEMENTED_EVENT_PROCEDURE = 3131.0
DAY_NS = 86_400_000_000_000


def _epoch_day(ts: pd.Timestamp) -> int:
    return int(pd.Timestamp(ts).normalize().value // DAY_NS)


def _nan_series(index: pd.Index) -> pd.Series:
    return pd.Series(np.nan, index=index, dtype="float64")


def _values(s: pd.Series) -> np.ndarray:
    return pd.to_numeric(s, errors="coerce").to_numpy(dtype="float64", na_value=np.nan)


def _latest_visible_row(frame: pd.DataFrame, columns: pd.Index) -> pd.Series:
    if frame.empty:
        return _nan_series(columns)
    ordered = frame.sort_index().reindex(columns=columns)
    return ordered.ffill().iloc[-1].reindex(columns)


def _latest_by_biz_year(frame: pd.DataFrame, year: int, columns: pd.Index) -> pd.Series:
    if frame.empty or not isinstance(frame.index, pd.MultiIndex):
        return _nan_series(columns)
    biz_dates = pd.to_datetime(frame.index.get_level_values("biz_date"))
    target_biz = pd.Timestamp(year=int(year), month=12, day=31)
    subset = frame.loc[biz_dates == target_biz]
    return _latest_visible_row(subset, columns)


def _consensus_np_fy0(data: dict, *, asof_date: pd.Timestamp, columns: pd.Index) -> pd.Series:
    target_year = int(asof_date.year) + FY_OFFSET
    con_np = _latest_by_biz_year(
        data[CON_NP_BY_YEAR_FIELD],
        target_year,
        columns,
    )
    return pd.to_numeric(con_np, errors="coerce") * 10000.0


def _annual_net_profit(data: dict, *, years: list[int], columns: pd.Index) -> pd.DataFrame:
    rows = [
        _latest_by_biz_year(data[NP_Y_FIELD], year, columns)
        for year in years
    ]
    return pd.DataFrame(rows, index=years, columns=columns)


def _annual_cash_dividend(data: dict, *, years: list[int], columns: pd.Index) -> pd.DataFrame:
    cash = data[DIV_CASH_FIELD].reindex(columns=columns)
    flag = data[DIV_FLAG_FIELD].reindex(index=cash.index, columns=columns)
    proc = data[DIV_PROC_FIELD].reindex(index=cash.index, columns=columns)
    exday = data[DIV_EXDATE_FIELD].reindex(index=cash.index, columns=columns)
    event_base = (
        cash.gt(0.0)
        & flag.eq(DIVIDEND_YES)
        & proc.eq(IMPLEMENTED_EVENT_PROCEDURE)
        & exday.notna()
    )

    rows = []
    for year in years:
        start_day = _epoch_day(pd.Timestamp(year=int(year), month=1, day=1))
        end_day = _epoch_day(pd.Timestamp(year=int(year), month=12, day=31))
        valid = event_base & exday.ge(start_day) & exday.le(end_day)
        annual_sum = cash.where(valid).sum(axis=0, min_count=1).reindex(columns)
        rows.append(annual_sum.fillna(0.0))
    return pd.DataFrame(rows, index=years, columns=columns)


def _latest_ttm_np(data: dict, columns: pd.Index) -> pd.Series:
    return _latest_visible_row(data[NP_TTM_FIELD], columns)


def _latest_undistributed_profit(data: dict, columns: pd.Index) -> pd.Series:
    return _latest_visible_row(data[UNALLOC_FIELD], columns)


class Factor(BaseFactor):
    factor_code = "EXPECTED_DIVIDEND_YIELD"
    factor_name = "预期股息率"
    author = "panyue"
    version = "0.2.0"
    category = 'value'
    market = "CN_STOCK"
    frequency = "M"
    origin = 'self_built'
    description = "预期净利润乘以3年历史支付率后除以总市值"

    dependencies = (
        Dependency(MARKET_CAP_FIELD, window=1),
        Dependency(CON_NP_BY_YEAR_FIELD, window=520, preserve_pit_history=True),
        Dependency(DIV_CASH_FIELD, window=1500, preserve_pit_history=True),
        Dependency(DIV_FLAG_FIELD, window=1500, preserve_pit_history=True),
        Dependency(DIV_PROC_FIELD, window=1500, preserve_pit_history=True),
        Dependency(DIV_EXDATE_FIELD, window=1500, preserve_pit_history=True),
        Dependency(NP_Y_FIELD, window=1500, preserve_pit_history=True),
        Dependency(NP_TTM_FIELD, window=1500, preserve_pit_history=True),
        Dependency(UNALLOC_FIELD, window=1500, preserve_pit_history=True),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        market_cap = data[MARKET_CAP_FIELD].iloc[-1]
        columns = market_cap.index
        asof_date = pd.Timestamp(data[MARKET_CAP_FIELD].index[-1])
        years = [int(asof_date.year) - i for i in range(HIST_YEARS, 0, -1)]

        con_np = _consensus_np_fy0(data, asof_date=asof_date, columns=columns)
        annual_div = _annual_cash_dividend(data, years=years, columns=columns)
        annual_np = _annual_net_profit(data, years=years, columns=columns)
        div_sum = annual_div.sum(axis=0, min_count=1).fillna(0.0)
        np_sum = annual_np.sum(axis=0, min_count=1)

        with np.errstate(divide="ignore", invalid="ignore"):
            payout = np.where(_values(np_sum) > 0.0, _values(div_sum) / _values(np_sum), np.nan)
        payout = np.clip(payout, PAYOUT_FLOOR, PAYOUT_CAP)

        np_ttm = _latest_ttm_np(data, columns)
        unalloc = _latest_undistributed_profit(data, columns)
        unalloc_v = _values(unalloc)
        with np.errstate(divide="ignore", invalid="ignore"):
            unalloc_payout = np.where(
                np.isfinite(unalloc_v) & (unalloc_v > 0.0),
                _values(div_sum) / unalloc_v,
                np.nan,
            )
        unalloc_payout = np.clip(unalloc_payout, PAYOUT_FLOOR, PAYOUT_CAP)

        con_np_v = _values(con_np)
        np_ttm_v = _values(np_ttm)
        market_cap_v = _values(market_cap)
        expected_div = np.full_like(con_np_v, np.nan, dtype="float64")
        main = (np_ttm_v > 0.0) & np.isfinite(payout) & np.isfinite(con_np_v)
        expected_div = np.where(main, con_np_v * payout, expected_div)
        loss = (np_ttm_v <= 0.0) & (unalloc_v > 0.0) & np.isfinite(unalloc_payout)
        expected_div = np.where(loss, unalloc_v * unalloc_payout, expected_div)

        with np.errstate(divide="ignore", invalid="ignore"):
            value = np.where(market_cap_v > 0.0, expected_div / market_cap_v, np.nan)
        value = np.clip(value, YIELD_FLOOR, YIELD_CAP)
        return pd.Series(value, index=columns, name=self.factor_code)
