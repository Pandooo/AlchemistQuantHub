"""FMP us_acs_info — 美股基础信息 matrix (静态快照字段)。

raw: .data/raw/fmp/us_acs_info/snapshot.parquet
非时序快照字段 (listed_date / delisted_date) 仅做机械转换。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError


class FmpUsAcsInfoStaticListedDateMatrix(BaseMatrix):
    """美股 IPO 日期 (上市日), 静态快照, 用于 universe 过滤 (上市≥N日)。"""

    matrix_name = "fmp_us_acs_info_static_listed_date"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_info"
    matrix_source = "fmp.us_acs_info - ipoDate"
    transform_desc = "Static snapshot pivot: ipoDate per symbol"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "不复权"
    frequency = "static"
    known_limitations = (
        "ipoDate primarily sourced from delisted-companies endpoint; may be approximate for some symbols.",
        "delistedDate not included in this matrix; delisting handled by absence in EOD data.",
    )
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build fmp_us_acs_info_static_listed_date"
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_info",
            ref_type="raw",
            fields=("symbol", "ipoDate"),
        ),
    )

    def build(self, ctx):
        raw = pd.read_parquet(".data/raw/fmp/us_acs_info/snapshot.parquet",
                              columns=["symbol", "ipoDate"])
        if raw.empty:
            raise ValueError("empty us_acs_info snapshot")
        df = raw[["symbol", "ipoDate"]].copy()
        df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
        df["ipoDate"] = pd.to_datetime(df["ipoDate"], errors="coerce").dt.normalize()
        df = df.dropna(subset=["symbol"])
        df = df.drop_duplicates("symbol", keep="first")
        df["date"] = df["ipoDate"]
        return df[["symbol", "date"]]


class FmpUsAcsInfoStaticDelistedDateMatrix(BaseMatrix):
    """FMP provider-reported 退市日静态快照；不具备 PIT 语义。"""

    matrix_name = "fmp_us_acs_info_static_delisted_date"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_info"
    matrix_source = "fmp.us_acs_info - provider-reported delistedDate"
    transform_desc = "Static snapshot mechanical projection: delistedDate per symbol"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common-stock candidate snapshot)"
    adjusted = "不适用"
    frequency = "static"
    known_limitations = (
        "NON_PIT: delistedDate is a current FMP provider snapshot, not a historical announcement date.",
        "Missing delistedDate remains NaT; isActivelyTrading and future last-bar dates are not used to infer it.",
        "Any lead-session exit rule belongs to the consuming research driver, not this shared matrix.",
    )
    rebuild_hint = (
        ".venv/bin/python3 -m quant_core.matrix build "
        "fmp_us_acs_info_static_delisted_date"
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_info",
            ref_type="raw",
            fields=("symbol", "delistedDate"),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(
            self.dependencies[0],
            loader={"select_columns": ["symbol", "delistedDate"]},
            unique_key=("symbol",),
        )
        if raw.empty:
            raise ValueError("empty us_acs_info snapshot")
        df = raw.loc[:, ["symbol", "delistedDate"]].copy()
        df["symbol"] = df["symbol"].astype("string").str.strip().str.upper()
        if df["symbol"].isna().any() or df["symbol"].eq("").any():
            raise ValueError("us_acs_info snapshot contains empty symbol")
        if df["symbol"].duplicated().any():
            raise ValueError("us_acs_info snapshot contains duplicate symbol")

        original = df["delistedDate"]
        parsed = pd.to_datetime(original, errors="coerce", format="mixed").dt.normalize()
        invalid = original.notna() & parsed.isna()
        if invalid.any():
            sample = df.loc[invalid, ["symbol", "delistedDate"]].head(20)
            raise ValueError(
                "us_acs_info snapshot contains invalid delistedDate: "
                f"{sample.to_dict('records')}"
            )
        df["date"] = parsed
        return df.loc[:, ["symbol", "date"]].sort_values(
            "symbol", kind="mergesort"
        )


def build_calendar_days_since_listing_view(
    calendar: pd.DataFrame,
    listed_dates: pd.Series,
    *,
    column_chunk_size: int = 512,
) -> pd.DataFrame:
    """按官方 session 输出自然日上市年龄；上市前与缺失上市日保持 NaN。"""
    if not isinstance(calendar.index, pd.MultiIndex) or calendar.index.nlevels != 2:
        raise MatrixBuildError("上市日龄 calendar 必须是双 index matrix")
    ann = pd.DatetimeIndex(calendar.index.get_level_values("ann_date"))
    biz = pd.DatetimeIndex(calendar.index.get_level_values("biz_date"))
    if not ann.equals(biz) or biz.has_duplicates:
        raise MatrixBuildError("上市日龄 calendar 必须满足 ann_date==biz_date 且日期唯一")
    if listed_dates.index.has_duplicates:
        raise MatrixBuildError("上市日龄 listed_dates 含重复 symbol")
    if column_chunk_size <= 0:
        raise ValueError("column_chunk_size 必须为正整数")
    symbols = pd.Index(listed_dates.index.astype(str), name="symbol")
    listed = pd.to_datetime(listed_dates, errors="coerce").to_numpy(dtype="datetime64[D]")
    sessions = biz.to_numpy(dtype="datetime64[D]")
    result = np.full((len(sessions), len(symbols)), np.nan, dtype="float32")
    for start in range(0, len(symbols), column_chunk_size):
        end = min(start + column_chunk_size, len(symbols))
        days = (sessions[:, None] - listed[None, start:end]).astype("timedelta64[D]")
        values = days.astype("float32")
        values[values < 0] = np.nan
        result[:, start:end] = values
    return pd.DataFrame(result, index=calendar.index, columns=symbols, dtype="float32")


class FmpUsAcsUniverse1dCalendarDaysSinceListingMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_universe_1d_calendar_days_since_listing"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_info"
    matrix_source = "FMP provider ipoDate + official US session calendar"
    transform_desc = "calendar-day age on each official session; pre-listing/missing ipoDate remains NaN"
    derivation = "parameter-free universe state variable"
    scope = "FMP NYSE/NASDAQ/AMEX common-stock candidate snapshot"
    adjusted = "not applicable"
    frequency = "1d"
    known_limitations = (
        "ipoDate 是 FMP 当前 provider 快照，不是历史可见日；仅用于事实性上市年龄近似。",
        "ticker 复用或 provider 日期修订可能改变历史列语义，需后续 PIT security master 校正。",
        "新股过滤阈值由下游参数决定，本 matrix 不内置天数阈值。",
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_info",
            ref_type="raw",
            fields=("symbol", "ipoDate"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(
            self.dependencies[0],
            loader={
                "type": "ParquetPartitionLoader",
                "mode": "full_snapshot",
                "select_columns": ["symbol", "ipoDate"],
                "drop_duplicates_subset": ["symbol"],
            },
            unique_key=("symbol",),
        )
        if raw.empty:
            raise MatrixBuildError("上市日龄 us_acs_info snapshot 为空")
        raw["symbol"] = raw["symbol"].astype("string").str.strip().str.upper()
        if raw["symbol"].isna().any() or raw["symbol"].eq("").any() or raw["symbol"].duplicated().any():
            raise MatrixBuildError("上市日龄 us_acs_info symbol 为空或重复")
        listed_dates = raw.set_index("symbol")["ipoDate"].sort_index()
        calendar = ctx.load_matrix(
            "fmp_us_all_market_trading_calendar_1d_is_open",
            keep_ann=True,
        )
        return build_calendar_days_since_listing_view(calendar, listed_dates)
