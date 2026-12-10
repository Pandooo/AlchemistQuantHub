"""FMP `^IXIC` / `SOXX` 分红复权 benchmark close matrix。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError

_RAW_FIELDS = ("symbol", "date", "adjOpen", "adjHigh", "adjLow", "adjClose", "volume")
_REQUIRED = ("^IXIC", "SOXX")
_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "incremental_with_overlap",
    "overlap_days": 10,
    "merge_policy": "keep_last",
    "select_columns": list(_RAW_FIELDS),
}


class FmpGlobalBenchmarkDividendAdjustedEod1dCloseMatrix(BaseMatrix):
    matrix_name = "fmp_global_benchmark_dividend_adjusted_eod_1d_close"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/global_benchmark_dividend_adjusted_eod"
    matrix_source = "FMP historical-price-eod/dividend-adjusted - adjClose"
    transform_desc = (
        "provider date; ann==biz=date; validate adjusted OHLCV; pivot adjClose; no fill"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/fmp/global_benchmark_dividend_adjusted_eod.py"
    rebuild_hint = (
        "先更新 fmp/global_benchmark_dividend_adjusted_eod raw，再 class-first build"
    )
    scope = "NASDAQ Composite (^IXIC) + PHLX Semiconductor/SOX ETF proxy (SOXX)"
    adjusted = "FMP split-and-dividend-adjusted price"
    frequency = "1d / US provider sessions"
    known_limitations = (
        "SOXX 是 ETF proxy，不是精确 PHLX Semiconductor/SOX 指数。",
        "^IXIC 仍是价格指数；该端点不会纳入其成分股现金分红。",
        "复权绝对价格不是当时真实成交价，只用于 benchmark 区间收益。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "adjClose",
    }
    loader = _LOADER
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/global_benchmark_dividend_adjusted_eod",
            ref_type="raw",
            fields=_RAW_FIELDS,
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(
            self.dependencies[0],
            loader=_LOADER,
            date_col="date",
            unique_key=("symbol", "date"),
            start=ctx.since,
        )
        missing = [field for field in _RAW_FIELDS if field not in raw.columns]
        if missing:
            raise MatrixBuildError(
                f"FMP dividend-adjusted benchmark raw 缺字段: {missing}"
            )
        frame = raw.loc[:, _RAW_FIELDS].copy()
        frame["symbol"] = frame["symbol"].astype("string").str.strip().str.upper()
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
        if frame["symbol"].isna().any() or frame["symbol"].eq("").any():
            raise MatrixBuildError("FMP dividend-adjusted benchmark 含空 symbol")
        if frame["date"].isna().any():
            raise MatrixBuildError("FMP dividend-adjusted benchmark 含无效 date")
        if frame.duplicated(["symbol", "date"]).any():
            raise MatrixBuildError("FMP dividend-adjusted benchmark (symbol,date) 重复")
        for field in _RAW_FIELDS[2:]:
            frame[field] = pd.to_numeric(frame[field], errors="coerce").replace(
                [np.inf, -np.inf], np.nan
            )
        symbols = pd.Index(sorted(frame["symbol"].astype(str).unique()), name="symbol")
        missing_required = sorted(set(_REQUIRED) - set(symbols))
        extra = sorted(set(symbols) - set(_REQUIRED))
        if missing_required or extra:
            raise MatrixBuildError(
                "FMP dividend-adjusted benchmark symbol 漂移: "
                f"missing={missing_required} extra={extra}"
            )
        bad_bar = (
            frame[["adjOpen", "adjHigh", "adjLow", "adjClose"]].le(0).any(axis=1)
            | frame["adjHigh"].lt(frame["adjOpen"])
            | frame["adjHigh"].lt(frame["adjLow"])
            | frame["adjHigh"].lt(frame["adjClose"])
            | frame["adjLow"].gt(frame["adjOpen"])
            | frame["adjLow"].gt(frame["adjClose"])
            | frame["volume"].lt(0)
        )
        if bad_bar.any():
            raise MatrixBuildError(
                f"FMP dividend-adjusted benchmark 含非法 adjusted bar: {int(bad_bar.sum())}"
            )
        dates = pd.DatetimeIndex(frame["date"].unique()).sort_values()
        wide = frame.pivot(index="date", columns="symbol", values="adjClose")
        wide = wide.reindex(index=dates, columns=pd.Index(_REQUIRED, name="symbol"))
        if not np.isfinite(wide.to_numpy(dtype=float)).all():
            missing_counts = wide.isna().sum().to_dict()
            raise MatrixBuildError(
                f"FMP dividend-adjusted benchmark 正式轴含缺值: {missing_counts}"
            )
        wide.index = pd.MultiIndex.from_arrays(
            [dates, dates],
            names=["ann_date", "biz_date"],
        )
        return wide.astype("float32")

