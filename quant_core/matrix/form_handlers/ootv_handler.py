"""OOTV — 多非日期主键 (例: 指数权重 (index, member))。

matrix 设计: index=[date], multiindex columns=[(level0, level1)], value=field
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd


@dataclass
class OOTVHandler:
    form: ClassVar[str] = "OOTV"

    def fit(self, raw_df: pd.DataFrame, spec: dict[str, Any]) -> pd.DataFrame:
        date_col = spec.get("date_col", "date")
        level0 = spec["level0"]  # 例: index_code
        level1 = spec["level1"]  # 例: member_code
        field = spec["field"]
        for col in (date_col, level0, level1, field):
            if col not in raw_df.columns:
                raise ValueError(f"OOTV.fit: raw_df 必须含 {col}")
        cleaned = raw_df[[date_col, level0, level1, field]].drop_duplicates(
            [date_col, level0, level1], keep="last"
        )
        wide = cleaned.pivot(index=date_col, columns=[level0, level1], values=field)
        wide.index = pd.DatetimeIndex(pd.to_datetime(wide.index), name="date")
        wide = wide.sort_index().sort_index(axis=1)
        return wide.astype("float32")

    def validate(self, matrix_df: pd.DataFrame) -> None:
        if not isinstance(matrix_df.columns, pd.MultiIndex):
            raise ValueError("OOTV columns 必须是 MultiIndex (双 level)")
        if matrix_df.columns.nlevels != 2:
            raise ValueError(f"OOTV columns 必须正好 2 levels, 收到 {matrix_df.columns.nlevels}")
        if matrix_df.index.has_duplicates:
            raise ValueError("OOTV 日期 index 不允许重复")

    def write(
        self, matrix_df: pd.DataFrame, name: str, root: str | Path = ".data/matrix"
    ) -> Path:
        from quant_core.matrix import store

        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        return store.write_full(store.matrix_dir(root, name), matrix_df)
