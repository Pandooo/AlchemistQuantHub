"""FMP 全球指数目录与显式代理的日度全字段 benchmark matrix。

raw 来源: ``.data/raw/fmp/global_benchmark_eod/{year}.parquet``。
一次装载产生八张同轴 matrix；全球混合市场只采用 provider date 并集，
``ann_date == biz_date == date``，不套用任何单一市场日历，也不填充缺口。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError

_RAW_FIELDS = (
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "change",
    "changePercent",
    "vwap",
)
_VALUE_FIELDS = _RAW_FIELDS[2:]
_REQUIRED_BENCHMARKS = ("^IXIC", "SOXX")
_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "incremental_with_overlap",
    "overlap_days": 10,
    "merge_policy": "keep_last",
    "select_columns": list(_RAW_FIELDS),
}


def _benchmark_output(
    matrix_name: str,
    raw_field: str,
    field: str,
) -> MatrixOutput:
    return MatrixOutput(
        matrix_name,
        fields_spec={
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "symbol",
            "raw_field": raw_field,
            "field": field,
        },
        md_overrides={
            "matrix_source": f"fmp.global_benchmark_eod - {raw_field}",
            "transform_desc": (
                f"provider-date union; ann==biz=date; raw {raw_field} -> "
                f"matrix {field}; invalid bar quarantine; no fill"
            ),
            "raw_fields": list(_RAW_FIELDS),
            "extract_snippet": (
                f"global_benchmark_eod provider dates; field={raw_field}; "
                "preserve all catalog/proxy symbols"
            ),
        },
    )


class FmpGlobalBenchmarkEodMatrix(BaseMatrix):
    """全球 benchmark EOD 一次扫描八字段多产出。"""

    matrix_name = "fmp_global_benchmark_eod_1d_close"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/global_benchmark_eod"
    matrix_source = "FMP stable/index-list universe + historical-price-eod/full"
    transform_desc = (
        "全球 provider-date 并集 OTV 双索引 (ann==biz=date)，坏 bar 隔离；"
        "保留全 symbol 轴且不跨市场填充"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/fmp/global_benchmark_eod.py"
    rebuild_hint = (
        "先更新 fmp/global_index_info 与 fmp/global_benchmark_eod raw，"
        "再 class-first build 任一声明产出名"
    )
    scope = "FMP 当前全球指数目录 + 显式 SOXX ETF benchmark proxy"
    adjusted = "FMP split-adjusted price; not dividend-adjusted"
    frequency = "1d / mixed global provider sessions"
    known_limitations = (
        "index-list 是 FMP 当前可列举目录，不等价于 2010 年以来全部已退役指数；已落 EOD 历史不会删除。",
        "混合交易所、币种、时区与交易日历；matrix 不做统一日历重索引或填充。",
        "SOXX 是 PHLX Semiconductor/SOX 的可交易 ETF proxy，不是精确 SOX 指数。",
        "价格为 split-adjusted 且未含分红，不代表 total return。",
    )
    loader = _LOADER
    outputs = (
        _benchmark_output("fmp_global_benchmark_eod_1d_open", "open", "open"),
        _benchmark_output("fmp_global_benchmark_eod_1d_high", "high", "high"),
        _benchmark_output("fmp_global_benchmark_eod_1d_low", "low", "low"),
        _benchmark_output("fmp_global_benchmark_eod_1d_close", "close", "close"),
        _benchmark_output("fmp_global_benchmark_eod_1d_volume", "volume", "volume"),
        _benchmark_output("fmp_global_benchmark_eod_1d_change", "change", "change"),
        _benchmark_output(
            "fmp_global_benchmark_eod_1d_change_percent",
            "changePercent",
            "change_percent",
        ),
        _benchmark_output("fmp_global_benchmark_eod_1d_vwap", "vwap", "vwap"),
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/global_benchmark_eod",
            ref_type="raw",
            fields=_RAW_FIELDS,
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(
            self.dependencies[0],
            loader=_LOADER,
            date_col="date",
            unique_key=("date", "symbol"),
            start=ctx.since,
        )
        missing = [column for column in _RAW_FIELDS if column not in raw.columns]
        if missing:
            raise MatrixBuildError(f"FMP global_benchmark_eod raw 缺字段: {missing}")

        normalized = raw[list(_RAW_FIELDS)].copy()
        normalized["date"] = pd.to_datetime(
            normalized["date"],
            errors="coerce",
            format="mixed",
        ).dt.normalize()
        if normalized["date"].isna().any():
            raise MatrixBuildError("FMP global_benchmark_eod raw 含无效 date")
        normalized["symbol"] = normalized["symbol"].astype("string").str.strip()
        if normalized["symbol"].isna().any() or normalized["symbol"].eq("").any():
            raise MatrixBuildError("FMP global_benchmark_eod raw 含空 symbol")
        if normalized.duplicated(["date", "symbol"]).any():
            duplicates = normalized.loc[
                normalized.duplicated(["date", "symbol"], keep=False),
                ["date", "symbol"],
            ].head(20)
            raise MatrixBuildError(
                "FMP global_benchmark_eod raw (date,symbol) 重复: "
                f"{duplicates.to_dict('records')}"
            )

        symbols = pd.Index(
            sorted(normalized["symbol"].astype(str).unique()),
            name="symbol",
        )
        missing_required = sorted(set(_REQUIRED_BENCHMARKS) - set(symbols))
        if missing_required:
            raise MatrixBuildError(
                f"FMP global_benchmark_eod 缺 required benchmark: {missing_required}"
            )
        dates = pd.DatetimeIndex(normalized["date"].unique()).sort_values()
        if dates.empty or dates.has_duplicates:
            raise MatrixBuildError("FMP global_benchmark_eod provider date 轴为空或重复")

        for field in _VALUE_FIELDS:
            normalized[field] = pd.to_numeric(
                normalized[field],
                errors="coerce",
            ).replace([np.inf, -np.inf], np.nan)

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
        normalized.loc[bad_bar, list(_VALUE_FIELDS)] = np.nan
        normalized["vwap"] = normalized["vwap"].mask(normalized["vwap"].le(0))

        for symbol in _REQUIRED_BENCHMARKS:
            close_values = normalized.loc[
                normalized["symbol"].eq(symbol),
                "close",
            ].to_numpy(dtype="float64", na_value=np.nan)
            if not np.isfinite(close_values).any():
                raise MatrixBuildError(f"FMP required benchmark {symbol} 无有限 close")

        target_index = pd.MultiIndex.from_arrays(
            [dates, dates],
            names=["ann_date", "biz_date"],
        )
        frames: dict[str, pd.DataFrame] = {}
        for output in self.outputs:
            raw_field = str(output.fields_spec["raw_field"])
            values = normalized[raw_field].to_numpy(
                dtype="float64",
                na_value=np.nan,
            )
            if not np.isfinite(values).any():
                raise MatrixBuildError(
                    f"FMP global_benchmark_eod 字段 {raw_field} 全无有限值"
                )
            wide = normalized.pivot(index="date", columns="symbol", values=raw_field)
            wide = wide.reindex(index=dates, columns=symbols)
            wide.index = target_index
            frames[output.matrix_name] = wide.astype("float32")

        expected = {output.matrix_name for output in self.outputs}
        if set(frames) != expected:
            raise MatrixBuildError(
                f"FMP global_benchmark_eod 产出集合漂移: {sorted(set(frames) ^ expected)}"
            )
        first_index = next(iter(frames.values())).index
        first_columns = next(iter(frames.values())).columns
        if any(
            not frame.index.equals(first_index) or not frame.columns.equals(first_columns)
            for frame in frames.values()
        ):
            raise MatrixBuildError("FMP global_benchmark_eod 八字段产出轴不一致")
        return frames
