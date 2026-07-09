"""OTTV — 日内高频时间点 (例: 1min / 5min / 15min K 线)。

matrix 设计: index=单 DatetimeIndex (分钟级 / 秒级 timestamp), columns=[symbol], value=field

★ 历史修订 (2026-05-12): 原 OTTV 设计为 MultiIndex(date, datetime), 但 date 是 datetime
的截断, 100% 冗余, 且 MultiIndex 无法被 `MatrixAdapter.get_matrix(start, end)` 切片
(tuple vs str 比较 TypeError). 改为单 DatetimeIndex 后:
- `df.loc['2023-01-03']` 通过 pandas partial datetime indexing 自动取当日所有分钟
- `df.loc[df.index >= '2023-01-01']` 直接工作 (datetime vs str 自动比较)
- `df.between_time('09:30', '11:30')` 取上午段, `df.index.date` 取日期 level

raw 接入约定: spec 接收 `datetime_col` (优先) 或 `date_col + time_col` (兼容历史 raw).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd


@dataclass
class OTTVHandler:
    form: ClassVar[str] = "OTTV"

    def fit(self, raw_df: pd.DataFrame, spec: dict[str, Any]) -> pd.DataFrame:
        symbol_col = spec.get("symbol_col", "symbol")
        field = spec["field"]
        # 优先使用 datetime_col; 若 raw 仅提供 date_col + time_col 则合并
        datetime_col = spec.get("datetime_col")
        if datetime_col and datetime_col in raw_df.columns:
            df = raw_df[[datetime_col, symbol_col, field]].copy()
            df["_dt"] = pd.to_datetime(df[datetime_col])
        else:
            date_col = spec.get("date_col", "date")
            time_col = spec.get("time_col", "time")
            for col in (date_col, time_col, symbol_col, field):
                if col not in raw_df.columns:
                    raise ValueError(
                        f"OTTV.fit: raw_df 必须含 {col} (或提供 datetime_col)"
                    )
            df = raw_df[[date_col, time_col, symbol_col, field]].copy()
            # 把 date + time 合并为 datetime
            # 兼容 time_col 已经是完整 datetime ('YYYY-MM-DD HH:MM:SS') 的情况
            sample_time = str(df[time_col].iloc[0])
            if len(sample_time) >= 16 and "-" in sample_time:
                df["_dt"] = pd.to_datetime(df[time_col])
            else:
                df["_dt"] = pd.to_datetime(
                    df[date_col].astype(str) + " " + df[time_col].astype(str)
                )
        # 去重 (datetime, symbol) 取最后值
        cleaned = df[["_dt", symbol_col, field]].drop_duplicates(
            ["_dt", symbol_col], keep="last"
        )
        wide = cleaned.pivot(index="_dt", columns=symbol_col, values=field)
        wide.index = pd.DatetimeIndex(wide.index, name="datetime")
        wide.columns = pd.Index([str(c) for c in wide.columns], name="symbol")
        wide = wide.sort_index().sort_index(axis=1)
        return wide

    def validate(self, matrix_df: pd.DataFrame) -> None:
        if isinstance(matrix_df.index, pd.MultiIndex):
            raise ValueError(
                "OTTV index 必须是单 DatetimeIndex (历史 MultiIndex(date, datetime) 已弃用, "
                "运行迁移脚本 scripts/migrate_ottv_to_datetime_index.py)"
            )
        if not isinstance(matrix_df.index, pd.DatetimeIndex):
            raise ValueError(
                f"OTTV index 必须是 DatetimeIndex, 收到 {type(matrix_df.index).__name__}"
            )
        if matrix_df.index.has_duplicates:
            raise ValueError("OTTV index (datetime) 不允许重复")
        if not matrix_df.index.is_monotonic_increasing:
            raise ValueError("OTTV index (datetime) 必须单调递增")

    def write(
        self, matrix_df: pd.DataFrame, name: str, root: str | Path = ".data/matrix"
    ) -> Path:
        from quant_core.matrix import store

        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        return store.write_full(store.matrix_dir(root, name), matrix_df)
