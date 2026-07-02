"""ricequant 交易日历 matrix (source_normalized, class-base)。

考证源 (逻辑真搬进 build(), 不 import 原实现):
``quant_core/matrix/executor.py::MatrixBuildExecutor._build_ricequant_trading_calendar_matrix``
(契约 ricequant_trading_calendar_matrix 的内联 custom builder; executor 分支由主线切断)。

raw calendar.parquet 每行 = 一个 market 的一个开市日; matrix 把目标 market 的行存在性
转成 MultiIndex(ann=biz=trading_date) × [region] 的 is_open=1.0 宽表。

parity 结论 (2026-07-02, 同当前 raw): executor 内联 builder == 新类, 逐字节一致
(shape 8797×1)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError


class TradingCalendarCnIsOpenMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_all_market_trading_calendar_1d_is_open"
    matrix_class = "source_normalized"
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.get_trading_dates — trading_calendar"
    transform_desc = (
        "market trading_date list -> MultiIndex(ann_date=biz_date=trading_date) x market is_open"
    )
    derivation = (
        "source_normalized: raw trading_calendar rows list open trading dates; "
        "matrix converts row existence for the requested market into is_open=1.0."
    )
    scope = "RiceQuant cn market trading days"
    adjusted = "not applicable"
    frequency = "1d"
    known_limitations = (
        "raw 只列出开市日期；matrix 值 1.0 表示该 market 当日开市。",
        "不包含自然日闭市行，也不包含日内交易时段。",
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/trading_calendar",
            ref_type="raw",
            fields=("market", "trading_date"),
        ),
    )

    _region = "cn"

    def build(self, ctx):
        dep = self.dependencies[0]
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
        raw = raw.loc[raw["market"].astype(str).str.lower() == self._region, ["trading_date"]].copy()
        if raw.empty:
            raise MatrixBuildError(f"RiceQuant trading_calendar raw 中无 market={self._region!r}")
        dates = pd.DatetimeIndex(
            pd.to_datetime(raw["trading_date"], errors="coerce").dropna().unique()
        ).sort_values()
        if dates.empty:
            raise MatrixBuildError(
                f"RiceQuant trading_calendar raw 中 market={self._region!r} 无有效 trading_date"
            )
        index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
        return pd.DataFrame(
            1.0,
            index=index,
            columns=pd.Index([self._region], name="symbol"),
            dtype="float32",
        )
