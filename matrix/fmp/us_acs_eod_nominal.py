"""FMP 美股未复权（原始成交口径）日行情 matrix。"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.raw_loader import MatrixBuildError

_RAW_FIELDS = ("symbol", "date", "adjopen", "adjhigh", "adjlow", "adjclose", "volume")
_CALENDAR_MATRIX = "fmp_us_all_market_trading_calendar_1d_is_open"
_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "incremental_with_overlap",
    "overlap_days": 10,
    "merge_policy": "keep_last",
    "select_columns": list(_RAW_FIELDS),
}


class _FmpUsAcsEodNominalBase(BaseMatrix):
    """统一清洗原始成交价量，子类只选择一个输出字段。"""

    def build(self, ctx):
        raw = ctx.load_raw(
            self.definition().dependencies[0],
            loader=_LOADER,
            date_col="date",
            unique_key=("date", "symbol"),
            start=ctx.since,
        )
        missing = [column for column in _RAW_FIELDS if column not in raw.columns]
        if missing:
            raise ValueError(f"FMP us_acs_eod_non_split_adjusted raw 缺字段: {missing}")
        normalized = raw[list(_RAW_FIELDS)].copy()
        normalized["date"] = pd.to_datetime(normalized["date"], errors="coerce").dt.normalize()
        if normalized["date"].isna().any():
            raise MatrixBuildError("FMP 未复权 EOD raw 含无效 date")
        normalized["symbol"] = normalized["symbol"].astype("string").str.strip()
        normalized = normalized.loc[normalized["symbol"].notna() & normalized["symbol"].ne("")].copy()
        raw_symbols = pd.Index(
            sorted(normalized["symbol"].astype(str).unique()),
            name="symbol",
        )
        if raw_symbols.empty:
            raise MatrixBuildError("FMP 未复权 EOD raw 无有效 symbol")
        for column in _RAW_FIELDS[2:]:
            normalized[column] = pd.to_numeric(normalized[column], errors="coerce")

        calendar = ctx.load_matrix(_CALENDAR_MATRIX, keep_ann=True)
        if not isinstance(calendar.index, pd.MultiIndex) or calendar.index.nlevels != 2:
            raise MatrixBuildError(f"{_CALENDAR_MATRIX} 必须是双 index matrix")
        ann_dates = pd.DatetimeIndex(calendar.index.get_level_values("ann_date"))
        biz_dates = pd.DatetimeIndex(calendar.index.get_level_values("biz_date"))
        if not ann_dates.equals(biz_dates) or biz_dates.has_duplicates:
            raise MatrixBuildError(f"{_CALENDAR_MATRIX} 必须满足 ann_date==biz_date 且日期唯一")
        sessions = biz_dates.drop_duplicates().sort_values()
        raw_min = normalized["date"].min()
        raw_max = normalized["date"].max()
        target_dates = sessions[(sessions >= raw_min) & (sessions <= raw_max)]
        if target_dates.empty:
            raise MatrixBuildError("FMP 未复权 EOD 与官方 session 轴无交集")
        normalized = normalized.loc[normalized["date"].isin(sessions)].copy()
        if normalized.empty:
            raise MatrixBuildError("FMP 未复权 EOD 过滤非 session 行后为空")

        open_ = normalized["adjopen"]
        high = normalized["adjhigh"]
        low = normalized["adjlow"]
        close = normalized["adjclose"]
        bad_bar = (
            normalized[["adjopen", "adjhigh", "adjlow", "adjclose"]].le(0).any(axis=1)
            | high.lt(open_)
            | high.lt(low)
            | high.lt(close)
            | low.gt(open_)
            | low.gt(close)
            | normalized["volume"].lt(0)
        )
        field = str(self.fields_spec["field"])
        normalized[field] = normalized[field].mask(bad_bar)
        wide = OTVHandler().fit(normalized, self.fields_spec)
        target_index = pd.MultiIndex.from_arrays(
            [target_dates, target_dates],
            names=["ann_date", "biz_date"],
        )
        return wide.reindex(index=target_index, columns=raw_symbols).astype("float32")


class FmpUsAcsEodNominal1dOpenMatrix(_FmpUsAcsEodNominalBase):
    matrix_name = "fmp_us_acs_eod_nominal_1d_open"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_eod_non_split_adjusted"
    matrix_source = "fmp.us_acs_eod_non_split_adjusted - adjOpen"
    transform_desc = "FMP non-split-adjusted endpoint native adjOpen -> nominal open; invalid bar quarantine"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "nominal / as-traded"
    frequency = "1d"
    known_limitations = (
        "FMP 原生字段名含 adj 前缀，但 non-split-adjusted 端点语义为未拆股调整价格。",
        "证券身份仍按当时可用 ticker，后续需与 PIT security master 映射。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "adjopen",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["symbol", "date", "adjopen", "adjhigh", "adjlow", "adjclose", "volume"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_eod_non_split_adjusted",
            ref_type="raw",
            fields=("symbol", "date", "adjopen", "adjhigh", "adjlow", "adjclose", "volume"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )


class FmpUsAcsEodNominal1dHighMatrix(_FmpUsAcsEodNominalBase):
    matrix_name = "fmp_us_acs_eod_nominal_1d_high"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_eod_non_split_adjusted"
    matrix_source = "fmp.us_acs_eod_non_split_adjusted - adjHigh"
    transform_desc = "FMP non-split-adjusted endpoint native adjHigh -> nominal high; invalid bar quarantine"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "nominal / as-traded"
    frequency = "1d"
    known_limitations = (
        "FMP 原生字段名含 adj 前缀，但 non-split-adjusted 端点语义为未拆股调整价格。",
        "证券身份仍按当时可用 ticker，后续需与 PIT security master 映射。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "adjhigh",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["symbol", "date", "adjopen", "adjhigh", "adjlow", "adjclose", "volume"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_eod_non_split_adjusted",
            ref_type="raw",
            fields=("symbol", "date", "adjopen", "adjhigh", "adjlow", "adjclose", "volume"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )


class FmpUsAcsEodNominal1dLowMatrix(_FmpUsAcsEodNominalBase):
    matrix_name = "fmp_us_acs_eod_nominal_1d_low"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_eod_non_split_adjusted"
    matrix_source = "fmp.us_acs_eod_non_split_adjusted - adjLow"
    transform_desc = "FMP non-split-adjusted endpoint native adjLow -> nominal low; invalid bar quarantine"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "nominal / as-traded"
    frequency = "1d"
    known_limitations = (
        "FMP 原生字段名含 adj 前缀，但 non-split-adjusted 端点语义为未拆股调整价格。",
        "证券身份仍按当时可用 ticker，后续需与 PIT security master 映射。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "adjlow",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["symbol", "date", "adjopen", "adjhigh", "adjlow", "adjclose", "volume"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_eod_non_split_adjusted",
            ref_type="raw",
            fields=("symbol", "date", "adjopen", "adjhigh", "adjlow", "adjclose", "volume"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )


class FmpUsAcsEodNominal1dCloseMatrix(_FmpUsAcsEodNominalBase):
    matrix_name = "fmp_us_acs_eod_nominal_1d_close"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_eod_non_split_adjusted"
    matrix_source = "fmp.us_acs_eod_non_split_adjusted - adjClose"
    transform_desc = "FMP non-split-adjusted endpoint native adjClose -> nominal close; invalid bar quarantine"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "nominal / as-traded"
    frequency = "1d"
    known_limitations = (
        "FMP 原生字段名含 adj 前缀，但 non-split-adjusted 端点语义为未拆股调整价格。",
        "证券身份仍按当时可用 ticker，后续需与 PIT security master 映射。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "adjclose",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["symbol", "date", "adjopen", "adjhigh", "adjlow", "adjclose", "volume"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_eod_non_split_adjusted",
            ref_type="raw",
            fields=("symbol", "date", "adjopen", "adjhigh", "adjlow", "adjclose", "volume"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )


class FmpUsAcsEodNominal1dVolumeMatrix(_FmpUsAcsEodNominalBase):
    matrix_name = "fmp_us_acs_eod_nominal_1d_volume"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_eod_non_split_adjusted"
    matrix_source = "fmp.us_acs_eod_non_split_adjusted - volume"
    transform_desc = "FMP non-split-adjusted endpoint volume -> as-traded volume; invalid bar quarantine"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "nominal / as-traded"
    frequency = "1d"
    known_limitations = (
        "volume 为拆股发生时当日可见的原始成交股数，不做历史拆股回溯调整。",
        "证券身份仍按当时可用 ticker，后续需与 PIT security master 映射。",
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
        "select_columns": ["symbol", "date", "adjopen", "adjhigh", "adjlow", "adjclose", "volume"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_eod_non_split_adjusted",
            ref_type="raw",
            fields=("symbol", "date", "adjopen", "adjhigh", "adjlow", "adjclose", "volume"),
        ),
        MatrixDependency(
            ref="fmp_us_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
            fields=("us",),
        ),
    )
