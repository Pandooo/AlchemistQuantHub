"""FMP us_acs_mkt_cap — 美股日度历史市值 source-normalized matrix。

raw: .data/raw/fmp/us_acs_mkt_cap/{year}.parquet
产出: fmp_us_acs_mkt_cap_1d_market_cap
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.raw_loader import MatrixBuildError

_CLOSE_MATRIX = "fmp_us_acs_eod_1d_close"


class FmpUsAcsMktCap1dMarketCapMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_mkt_cap_1d_market_cap"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_mkt_cap"
    matrix_source = "fmp.us_acs_mkt_cap - marketCap"
    transform_desc = "OTV dual index (ann==biz=date); nonpositive marketCap -> NaN, axes preserved"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "split-adjusted"
    frequency = "1d"
    known_limitations = (
        "marketCap = price × shares outstanding (total market cap, not float).",
        "5000-row API cap: ~400 oldest days of 2005 may be missing for some symbols.",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "marketCap",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "symbol", "marketCap"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_mkt_cap",
            ref_type="raw",
            fields=("symbol", "date", "marketCap"),
        ),
        MatrixDependency(
            ref="fmp_us_acs_eod_1d_close",
            ref_type="matrix",
            fields=(),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(
            self.definition().dependencies[0],
            loader=self.loader,
            date_col="date",
            unique_key=("date", "symbol"),
            start=ctx.since,
        )
        if "marketCap" not in raw.columns:
            raise ValueError("FMP us_acs_mkt_cap raw 缺字段: marketCap")
        normalized = raw[["date", "symbol", "marketCap"]].copy()
        normalized["date"] = pd.to_datetime(normalized["date"], errors="coerce").dt.normalize()
        if normalized["date"].isna().any():
            raise MatrixBuildError("FMP us_acs_mkt_cap raw 含无效 date")
        raw_symbols = pd.Index(
            sorted(normalized["symbol"].dropna().astype(str).unique()),
            name="symbol",
        )
        if raw_symbols.empty:
            raise MatrixBuildError("FMP us_acs_mkt_cap raw 无有效 symbol")
        market_cap = pd.to_numeric(normalized["marketCap"], errors="coerce")
        normalized["marketCap"] = market_cap.mask(market_cap.le(0))
        wide = OTVHandler().fit(normalized, self.fields_spec)

        close = ctx.load_matrix(_CLOSE_MATRIX, keep_ann=True)
        if not isinstance(close.index, pd.MultiIndex) or close.index.nlevels != 2:
            raise MatrixBuildError(f"{_CLOSE_MATRIX} 必须是双 index matrix")
        ann_dates = pd.DatetimeIndex(close.index.get_level_values("ann_date"))
        biz_dates = pd.DatetimeIndex(close.index.get_level_values("biz_date"))
        if not ann_dates.equals(biz_dates) or biz_dates.has_duplicates:
            raise MatrixBuildError(f"{_CLOSE_MATRIX} 必须满足 ann_date==biz_date 且日期唯一")
        return wide.reindex(index=close.index, columns=raw_symbols).astype("float32")
