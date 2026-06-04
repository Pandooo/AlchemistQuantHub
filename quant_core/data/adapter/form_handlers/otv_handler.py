"""OTV — 标准时序 (例: 收盘价, PIT 财务数据, 一致预期)。

matrix 设计: index=MultiIndex(ann_date, biz_date), columns=[symbol], value=field, dtype=float32

★ 双 index 架构:
  - ann_date: 数据事件/公告/可见日期 (用于 PIT 切片: ann_date <= T)
  - biz_date: 数据对应的业务截止期/报告期/预测期 (用于业务逻辑: 季度识别, 年度聚合)
  - 行情等 ann==biz 的数据两层值相同 (架构统一性优先)

消费端: MatrixAdapter.get_matrix(name, T=截面日期) 自动完成 PIT 切片 + groupby.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd

from quant_core.data.adapter.event_state import sparse_observation_asof_to_calendar


def _coerce_biz_dates(values: pd.Series, spec: dict[str, Any]) -> pd.Series:
    if spec.get("biz_date_is_year", False):
        years = values.astype(str).str.slice(0, 4)
        return pd.to_datetime(years + "-12-31")
    if spec.get("biz_date_is_quarter", False):
        periods = pd.PeriodIndex(values.astype(str).str.upper(), freq="Q")
        return pd.Series(
            periods.to_timestamp(how="end").normalize(),
            index=values.index,
        )
    return pd.to_datetime(values)


def _coerce_ann_dates(values: pd.Series, spec: dict[str, Any]) -> pd.Series:
    if spec.get("ann_date_is_year", False):
        years = values.astype(str).str.slice(0, 4)
        return pd.to_datetime(years + "-12-31")
    if spec.get("ann_date_is_quarter", False):
        periods = pd.PeriodIndex(values.astype(str).str.upper(), freq="Q")
        return pd.Series(
            periods.to_timestamp(how="end").normalize(),
            index=values.index,
        )
    return pd.to_datetime(values)


@dataclass
class OTVHandler:
    form: ClassVar[str] = "OTV"

    def fit(self, raw_df: pd.DataFrame, spec: dict[str, Any]) -> pd.DataFrame:
        date_col = spec.get("date_col", "date")
        ann_date_col = spec.get("ann_date_col", date_col)
        biz_date_col = spec.get("biz_date_col", date_col)
        symbol_col = spec.get("symbol_col", "symbol")
        field = spec["field"]

        for col in (ann_date_col, biz_date_col, symbol_col, field):
            if col not in raw_df.columns:
                raise ValueError(f"OTV.fit: raw_df 必须含 {col!r}, 实际列: {list(raw_df.columns)[:10]}")

        need_cols = list(dict.fromkeys([ann_date_col, biz_date_col, symbol_col, field]))
        cleaned = raw_df[need_cols].copy()
        cleaned["_ann"] = _coerce_ann_dates(cleaned[ann_date_col], spec)
        cleaned["_biz"] = _coerce_biz_dates(cleaned[biz_date_col], spec)
        cleaned = cleaned.drop_duplicates(
            ["_ann", "_biz", symbol_col], keep="last"
        )

        wide = cleaned.pivot(
            index=["_ann", "_biz"],
            columns=symbol_col,
            values=field,
        )
        wide.index = pd.MultiIndex.from_arrays(
            [wide.index.get_level_values(0), wide.index.get_level_values(1)],
            names=["ann_date", "biz_date"],
        )
        wide.columns = pd.Index([str(v) for v in wide.columns], name="symbol")
        wide = wide.sort_index().sort_index(axis=1)

        symbols = spec.get("symbols")
        if symbols is not None:
            wide = wide.reindex(columns=pd.Index([str(v) for v in symbols], name="symbol"))

        calendar_dates = spec.get("calendar_dates")
        if calendar_dates is not None:
            calendar = pd.DatetimeIndex(pd.to_datetime(calendar_dates)).drop_duplicates().sort_values()
            single_idx = wide.index.get_level_values("biz_date")
            if not wide.index.get_level_values("ann_date").equals(single_idx):
                raise ValueError("OTV.fit: calendar_dates 日度前填仅支持 ann_date == biz_date 的事件序列")
            daily = wide.copy()
            daily.index = pd.DatetimeIndex(single_idx)
            daily = sparse_observation_asof_to_calendar(daily, calendar)
            if "fill_value" in spec:
                daily = daily.fillna(spec["fill_value"])
            daily.index = pd.MultiIndex.from_arrays([calendar, calendar], names=["ann_date", "biz_date"])
            wide = daily

        return wide.astype("float32")

    def validate(self, matrix_df: pd.DataFrame) -> None:
        if not isinstance(matrix_df.index, pd.MultiIndex):
            raise ValueError(
                "OTV index 必须是 MultiIndex(ann_date, biz_date)。"
                "如果是旧单 index matrix, 请用 bin/rebuild_all_matrices.py 迁移。"
            )
        if matrix_df.index.nlevels != 2:
            raise ValueError(
                f"OTV index 必须正好 2 levels, 收到 {matrix_df.index.nlevels}"
            )
        if list(matrix_df.index.names) != ["ann_date", "biz_date"]:
            raise ValueError(
                f"OTV index names 必须是 ['ann_date', 'biz_date'], "
                f"收到 {list(matrix_df.index.names)}"
            )

    def write(
        self, matrix_df: pd.DataFrame, name: str, root: str | Path = ".data/matrix"
    ) -> Path:
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        out_path = root / f"{name}.parquet"
        matrix_df.to_parquet(out_path)
        return out_path
