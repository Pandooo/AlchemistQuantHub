"""FMP us_acs_eod dataset — 美股日度行情 source-normalized matrix。

每个字段一个 BaseMatrix 子类, 声明式装载 (form=OTV, ann==biz==date)。
raw 来源: .data/raw/fmp/us_acs_eod/{year}.parquet
产出: fmp_us_acs_eod_1d_{open,high,low,close,vwap,volume}
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.raw_loader import MatrixBuildError

_EOD_VALUE_FIELDS = ("open", "high", "low", "close", "vwap", "volume")
_EOD_RAW_FIELDS = ("symbol", "date", *_EOD_VALUE_FIELDS)
_CALENDAR_MATRIX = "fmp_us_all_market_trading_calendar_1d_is_open"
_EOD_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "incremental_with_overlap",
    "overlap_days": 10,
    "merge_policy": "keep_last",
    "select_columns": list(_EOD_RAW_FIELDS),
}


class _FmpUsAcsEodNormalizedBase(BaseMatrix):
    """同行矢量门禁；子类仅选择最终输出字段。"""

    def build(self, ctx):
        raw = ctx.load_raw(
            self.definition().dependencies[0],
            loader=_EOD_LOADER,
            date_col="date",
            unique_key=("date", "symbol"),
            start=ctx.since,
        )
        missing = [column for column in _EOD_RAW_FIELDS if column not in raw.columns]
        if missing:
            raise ValueError(f"FMP us_acs_eod raw 缺字段: {missing}")
        normalized = raw[list(_EOD_RAW_FIELDS)].copy()
        normalized["date"] = pd.to_datetime(normalized["date"], errors="coerce").dt.normalize()
        if normalized["date"].isna().any():
            raise MatrixBuildError("FMP us_acs_eod raw 含无效 date")
        raw_symbols = pd.Index(
            sorted(normalized["symbol"].dropna().astype(str).unique()),
            name="symbol",
        )
        if raw_symbols.empty:
            raise MatrixBuildError("FMP us_acs_eod raw 无有效 symbol")
        raw_min = normalized["date"].min()
        raw_max = normalized["date"].max()
        for column in _EOD_VALUE_FIELDS:
            normalized[column] = pd.to_numeric(normalized[column], errors="coerce")

        calendar = ctx.load_matrix(_CALENDAR_MATRIX, keep_ann=True)
        if not isinstance(calendar.index, pd.MultiIndex) or calendar.index.nlevels != 2:
            raise MatrixBuildError(f"{_CALENDAR_MATRIX} 必须是双 index matrix")
        ann_dates = pd.DatetimeIndex(calendar.index.get_level_values("ann_date"))
        biz_dates = pd.DatetimeIndex(calendar.index.get_level_values("biz_date"))
        if not ann_dates.equals(biz_dates) or biz_dates.has_duplicates:
            raise MatrixBuildError(f"{_CALENDAR_MATRIX} 必须满足 ann_date==biz_date 且日期唯一")
        session_dates = biz_dates.drop_duplicates().sort_values()
        target_dates = session_dates[(session_dates >= raw_min) & (session_dates <= raw_max)]
        if target_dates.empty:
            raise MatrixBuildError("FMP us_acs_eod 与官方 session 轴无交集")
        normalized = normalized.loc[normalized["date"].isin(session_dates)].copy()
        if normalized.empty:
            raise MatrixBuildError("FMP us_acs_eod 过滤非 session 行后为空")

        open_ = normalized["open"]
        high = normalized["high"]
        low = normalized["low"]
        close = normalized["close"]
        bad_bar = (
            normalized[["open", "high", "low", "close"]].le(0).any(axis=1)
            | high.lt(open_)
            | high.lt(low)
            | high.lt(close)
            | low.gt(open_)
            | low.gt(close)
            | normalized["volume"].lt(0)
        )
        field = str(self.fields_spec["field"])
        normalized[field] = normalized[field].mask(bad_bar)
        if field == "vwap":
            normalized[field] = normalized[field].mask(normalized[field].le(0))
        wide = OTVHandler().fit(normalized, self.fields_spec)
        target_index = pd.MultiIndex.from_arrays(
            [target_dates, target_dates],
            names=["ann_date", "biz_date"],
        )
        return wide.reindex(index=target_index, columns=raw_symbols).astype("float32")


class FmpUsAcsEod1dOpenMatrix(_FmpUsAcsEodNormalizedBase):
    matrix_name = "fmp_us_acs_eod_1d_open"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_eod"
    matrix_source = "fmp.us_acs_eod - open"
    transform_desc = "OTV dual index (ann==biz=date); invalid OHLC/order/negative-volume bar quarantine"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "split-adjusted"
    frequency = "1d"
    known_limitations = (
        "FMP prices are split-adjusted, not dividend-adjusted.",
        "停牌/无交易日无记录。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "open",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "symbol", "open", "high", "low", "close", "vwap", "volume"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_eod",
            ref_type="raw",
            fields=("symbol", "date", "open", "high", "low", "close", "vwap", "volume"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )


class FmpUsAcsEod1dHighMatrix(_FmpUsAcsEodNormalizedBase):
    matrix_name = "fmp_us_acs_eod_1d_high"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_eod"
    matrix_source = "fmp.us_acs_eod - high"
    transform_desc = "OTV dual index (ann==biz=date); invalid OHLC/order/negative-volume bar quarantine"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "split-adjusted"
    frequency = "1d"
    known_limitations = (
        "FMP prices are split-adjusted, not dividend-adjusted.",
        "停牌/无交易日无记录。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "high",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "symbol", "open", "high", "low", "close", "vwap", "volume"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_eod",
            ref_type="raw",
            fields=("symbol", "date", "open", "high", "low", "close", "vwap", "volume"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )


class FmpUsAcsEod1dLowMatrix(_FmpUsAcsEodNormalizedBase):
    matrix_name = "fmp_us_acs_eod_1d_low"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_eod"
    matrix_source = "fmp.us_acs_eod - low"
    transform_desc = "OTV dual index (ann==biz=date); invalid OHLC/order/negative-volume bar quarantine"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "split-adjusted"
    frequency = "1d"
    known_limitations = (
        "FMP prices are split-adjusted, not dividend-adjusted.",
        "停牌/无交易日无记录。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "low",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "symbol", "open", "high", "low", "close", "vwap", "volume"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_eod",
            ref_type="raw",
            fields=("symbol", "date", "open", "high", "low", "close", "vwap", "volume"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )


class FmpUsAcsEod1dCloseMatrix(_FmpUsAcsEodNormalizedBase):
    matrix_name = "fmp_us_acs_eod_1d_close"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_eod"
    matrix_source = "fmp.us_acs_eod - close"
    transform_desc = "OTV dual index (ann==biz=date); invalid OHLC/order/negative-volume bar quarantine"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "split-adjusted"
    frequency = "1d"
    known_limitations = (
        "FMP prices are split-adjusted, not dividend-adjusted.",
        "停牌/无交易日无记录。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "close",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "symbol", "open", "high", "low", "close", "vwap", "volume"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_eod",
            ref_type="raw",
            fields=("symbol", "date", "open", "high", "low", "close", "vwap", "volume"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )


class FmpUsAcsEod1dVwapMatrix(_FmpUsAcsEodNormalizedBase):
    matrix_name = "fmp_us_acs_eod_1d_vwap"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_eod"
    matrix_source = "fmp.us_acs_eod - vwap"
    transform_desc = "OTV dual index (ann==biz=date); invalid bar quarantine; standalone nonpositive VWAP -> NaN"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "split-adjusted"
    frequency = "1d"
    known_limitations = (
        "FMP prices are split-adjusted, not dividend-adjusted.",
        "停牌/无交易日无记录。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "vwap",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "symbol", "open", "high", "low", "close", "vwap", "volume"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_eod",
            ref_type="raw",
            fields=("symbol", "date", "open", "high", "low", "close", "vwap", "volume"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )


class FmpUsAcsEod1dVolumeMatrix(_FmpUsAcsEodNormalizedBase):
    matrix_name = "fmp_us_acs_eod_1d_volume"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_eod"
    matrix_source = "fmp.us_acs_eod - volume"
    transform_desc = "OTV dual index (ann==biz=date); invalid OHLC/order/negative-volume bar quarantine"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "split-adjusted"
    frequency = "1d"
    known_limitations = (
        "FMP prices are split-adjusted, not dividend-adjusted.",
        "停牌/无交易日无记录。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "volume",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "symbol", "open", "high", "low", "close", "vwap", "volume"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_eod",
            ref_type="raw",
            fields=("symbol", "date", "open", "high", "low", "close", "vwap", "volume"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )
