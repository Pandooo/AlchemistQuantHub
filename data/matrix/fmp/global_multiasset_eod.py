"""FMP 跨资产日线 (贵金属/能源/铜/外汇/加密/韩港个股) OHLCV matrix。

raw 来源: ``.data/raw/fmp/global_multiasset_eod/{year}.parquet`` (显式标的清单,
见 ``data/pipeline/sources/fmp/config.yaml#global_multiasset_eod``)。
与 ``global_benchmark_eod`` 同端点同形态, 但实体不同 (非指数), 故独立成类。
混合交易日历: 只采用 provider date 并集, ``ann_date == biz_date == date``, 不填充缺口。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError

_RAW_FIELDS = ("symbol", "date", "open", "high", "low", "close", "volume")
_VALUE_FIELDS = _RAW_FIELDS[2:]
_REQUIRED_SYMBOLS = ("XAUUSD", "GCUSD", "CLUSD", "000660.KS")
_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "incremental_with_overlap",
    "overlap_days": 10,
    "merge_policy": "keep_last",
    "select_columns": list(_RAW_FIELDS),
}


def _multiasset_output(matrix_name: str, raw_field: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name,
        fields_spec={
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "symbol",
            "raw_field": raw_field,
            "field": raw_field,
        },
        md_overrides={
            "matrix_source": f"fmp.global_multiasset_eod - {raw_field}",
            "transform_desc": (
                f"provider-date union; ann==biz=date; raw {raw_field} -> matrix {raw_field}; "
                "invalid bar quarantine; no fill"
            ),
            "raw_fields": list(_RAW_FIELDS),
            "extract_snippet": (
                f"global_multiasset_eod provider dates; field={raw_field}; explicit symbol list"
            ),
        },
    )


class FmpGlobalMultiassetEodMatrix(BaseMatrix):
    """跨资产 EOD 一次扫描五字段多产出。"""

    matrix_name = "fmp_global_multiasset_eod_1d_close"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/global_multiasset_eod"
    matrix_source = "FMP stable/historical-price-eod/full (显式跨资产清单)"
    transform_desc = (
        "跨资产 provider-date 并集 OTV 双索引 (ann==biz=date)，坏 bar 隔离；"
        "保留全 symbol 轴且不跨市场填充"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/fmp/global_multiasset_eod.py"
    rebuild_hint = (
        "先 `python -m data.pipeline.sources.fmp.cli update global_multiasset_eod`，"
        "再 class-first update 任一声明产出名"
    )
    scope = (
        "24 标的: XAUUSD/XAGUSD 现货, GCUSD/SIUSD/CLUSD/BZUSD/HGUSD 期货连续, "
        "USDCNH/USDJPY, BTCUSD/ETHUSD, 000660.KS/005930.KS, 0700.HK/1810.HK/9988.HK, "
        "美股 ADR ASML/TSM/ARM/NBIS/NVO/BIDU/PDD/BABA (us_acs 池按 isAdr 排除)"
    )
    adjusted = "FMP split-adjusted price (个股); 期货为 provider 连续合约, 换月未后复权; 不含分红"
    frequency = "1d / mixed provider sessions (加密含周末, 外汇含周日)"
    known_limitations = (
        "混合交易所、币种、时区与交易日历；matrix 不做统一日历重索引或填充。",
        "期货连续合约换月规则未公开, 换月跳空未做后复权; 现货与期货价差可达数十美元。",
        "抓取发生在亚洲时段时最新一根为盘中快照, 由下次 update 的重叠窗覆盖; 事件评估应截掉抓取当日。",
        "个股价格未含分红, 币种为本地货币 (韩元/港元)。",
    )
    loader = _LOADER
    outputs = (
        _multiasset_output("fmp_global_multiasset_eod_1d_open", "open"),
        _multiasset_output("fmp_global_multiasset_eod_1d_high", "high"),
        _multiasset_output("fmp_global_multiasset_eod_1d_low", "low"),
        _multiasset_output("fmp_global_multiasset_eod_1d_close", "close"),
        _multiasset_output("fmp_global_multiasset_eod_1d_volume", "volume"),
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/global_multiasset_eod",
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
            raise MatrixBuildError(f"FMP global_multiasset_eod raw 缺字段: {missing}")

        normalized = raw[list(_RAW_FIELDS)].copy()
        normalized["date"] = pd.to_datetime(
            normalized["date"], errors="coerce", format="mixed"
        ).dt.normalize()
        if normalized["date"].isna().any():
            raise MatrixBuildError("FMP global_multiasset_eod raw 含无效 date")
        normalized["symbol"] = normalized["symbol"].astype("string").str.strip()
        if normalized["symbol"].isna().any() or normalized["symbol"].eq("").any():
            raise MatrixBuildError("FMP global_multiasset_eod raw 含空 symbol")
        if normalized.duplicated(["date", "symbol"]).any():
            duplicates = normalized.loc[
                normalized.duplicated(["date", "symbol"], keep=False), ["date", "symbol"]
            ].head(20)
            raise MatrixBuildError(
                f"FMP global_multiasset_eod raw (date,symbol) 重复: {duplicates.to_dict('records')}"
            )

        symbols = pd.Index(sorted(normalized["symbol"].astype(str).unique()), name="symbol")
        dates = pd.DatetimeIndex(normalized["date"].unique()).sort_values()
        if dates.empty or dates.has_duplicates:
            raise MatrixBuildError("FMP global_multiasset_eod provider date 轴为空或重复")
        if ctx.since is None:  # 全量构建时才校验必需标的 (增量窗口可能只含部分标的)
            missing_required = sorted(set(_REQUIRED_SYMBOLS) - set(symbols))
            if missing_required:
                raise MatrixBuildError(f"FMP global_multiasset_eod 缺必需标的: {missing_required}")

        for field in _VALUE_FIELDS:
            normalized[field] = pd.to_numeric(normalized[field], errors="coerce").replace(
                [np.inf, -np.inf], np.nan
            )
        open_, high, low, close = (normalized[c] for c in ("open", "high", "low", "close"))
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

        target_index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
        frames: dict[str, pd.DataFrame] = {}
        for output in self.outputs:
            raw_field = str(output.fields_spec["raw_field"])
            wide = normalized.pivot(index="date", columns="symbol", values=raw_field)
            wide = wide.reindex(index=dates, columns=symbols)
            wide.index = target_index
            # 韩元/BTC 成交额级数值超 float32 有效位 (000660.KS 价格 1e6 级), 统一 float64
            frames[output.matrix_name] = wide.astype("float64")

        expected = {output.matrix_name for output in self.outputs}
        if set(frames) != expected:
            raise MatrixBuildError(
                f"FMP global_multiasset_eod 产出集合漂移: {sorted(set(frames) ^ expected)}"
            )
        return frames
