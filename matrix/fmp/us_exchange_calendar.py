"""FMP NASDAQ/NYSE/AMEX 官方全市场交易日历 matrix。"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError

_EXCHANGES = ("NASDAQ", "NYSE", "AMEX")
_RAW_FIELDS = (
    "queryExchange",
    "date",
    "isClosed",
    "isFullyClosed",
    "queryFrom",
    "queryTo",
)


class FmpUsAllMarketTradingCalendar1dIsOpenMatrix(BaseMatrix):
    """把 FMP 稀疏休市例外表展开为确定性的美股全市场 session 轴。"""

    matrix_name = "fmp_us_all_market_trading_calendar_1d_is_open"
    source = "fmp"
    author = "panyue"
    matrix_source = "fmp.holidays-by-exchange — NASDAQ/NYSE/AMEX"
    transform_desc = (
        "weekday range minus isClosed=True per exchange; union of three exchange sessions; "
        "early closes retained"
    )
    derivation = (
        "source_normalized: expand queryFrom..queryTo weekdays, subtract full-close exceptions "
        "for each exchange, then take the NASDAQ/NYSE/AMEX union"
    )
    scope = "美国 NASDAQ/NYSE/AMEX 全市场交易日"
    adjusted = "not applicable"
    frequency = "1d"
    known_limitations = (
        "日历只表示交易所 session，不表示个股当日可交易、停牌或退市状态。",
        "早收市日保留为正常 session；具体开闭市时间仅保存在 raw sidecar/字段中。",
    )
    same_source_other = (
        {
            "name": "fmp_us_acs_eod_1d_close",
            "relation": "该日历作为 FMP 美股 EOD 行轴门禁",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_exchange_calendar",
            ref_type="raw",
            fields=_RAW_FIELDS,
        ),
    )

    def build(self, ctx):
        dependency = self.definition().dependencies[0]
        raw = ctx.load_raw(
            dependency,
            loader={"select_columns": list(_RAW_FIELDS)},
            unique_key=("queryExchange", "date"),
        )
        missing = sorted(set(_RAW_FIELDS) - set(raw.columns))
        if missing:
            raise MatrixBuildError(f"FMP us_exchange_calendar raw 缺字段: {missing}")
        if raw.empty:
            raise MatrixBuildError("FMP us_exchange_calendar raw 为空")

        calendar = raw[list(_RAW_FIELDS)].copy()
        calendar["queryExchange"] = (
            calendar["queryExchange"].fillna("").astype(str).str.strip().str.upper()
        )
        actual_exchanges = set(calendar["queryExchange"].unique())
        expected_exchanges = set(_EXCHANGES)
        if actual_exchanges != expected_exchanges:
            raise MatrixBuildError(
                "FMP us_exchange_calendar 交易所集合不匹配: "
                f"expected={sorted(expected_exchanges)} actual={sorted(actual_exchanges)}"
            )

        calendar["date"] = pd.to_datetime(calendar["date"], errors="coerce").dt.normalize()
        if calendar["date"].isna().any():
            raise MatrixBuildError("FMP us_exchange_calendar raw 含无效 date")
        if calendar.duplicated(["queryExchange", "date"]).any():
            raise MatrixBuildError("FMP us_exchange_calendar raw 主键 (queryExchange,date) 重复")

        ranges: dict[str, tuple[pd.Timestamp, pd.Timestamp]] = {}
        for exchange in _EXCHANGES:
            subset = calendar.loc[calendar["queryExchange"] == exchange]
            starts = pd.DatetimeIndex(
                pd.to_datetime(subset["queryFrom"], errors="coerce").dropna().unique()
            )
            ends = pd.DatetimeIndex(
                pd.to_datetime(subset["queryTo"], errors="coerce").dropna().unique()
            )
            if len(starts) != 1 or len(ends) != 1:
                raise MatrixBuildError(
                    f"FMP us_exchange_calendar {exchange} queryFrom/queryTo 不唯一或无效"
                )
            start = starts[0].normalize()
            end = ends[0].normalize()
            if start > end:
                raise MatrixBuildError(
                    f"FMP us_exchange_calendar {exchange} queryFrom 晚于 queryTo"
                )
            if not subset["date"].between(start, end).all():
                raise MatrixBuildError(
                    f"FMP us_exchange_calendar {exchange} 例外日期超出查询范围"
                )
            ranges[exchange] = (start, end)
        if len(set(ranges.values())) != 1:
            raise MatrixBuildError(
                f"FMP us_exchange_calendar 三交易所查询范围不一致: {ranges}"
            )

        sessions: set[pd.Timestamp] = set()
        for exchange in _EXCHANGES:
            start, end = ranges[exchange]
            weekdays = pd.bdate_range(start, end)
            subset = calendar.loc[calendar["queryExchange"] == exchange]
            closed = pd.DatetimeIndex(
                subset.loc[subset["isClosed"].eq(True).fillna(False), "date"].unique()
            )
            sessions.update(weekdays.difference(closed).tolist())

        dates = pd.DatetimeIndex(sorted(sessions))
        if dates.empty:
            raise MatrixBuildError("FMP us_exchange_calendar 展开后无 session")
        index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
        return pd.DataFrame(
            1.0,
            index=index,
            columns=pd.Index(["us"], name="symbol"),
            dtype="float32",
        )
