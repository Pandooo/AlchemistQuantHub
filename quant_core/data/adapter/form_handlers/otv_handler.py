"""OTV — 标准时序 (例: 收盘价)。

matrix 设计: index=[date], columns=[symbol], value=field, dtype=float32
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd


@dataclass
class OTVHandler:
    form: ClassVar[str] = "OTV"

    def fit(self, raw_df: pd.DataFrame, spec: dict[str, Any]) -> pd.DataFrame:
        date_col = spec.get("date_col", "date")
        symbol_col = spec.get("symbol_col", "symbol")
        field = spec["field"]
        for col in (date_col, symbol_col, field):
            if col not in raw_df.columns:
                raise ValueError(f"OTV.fit: raw_df 必须含 {col}")
        # 去重 (date, symbol) 取最后值
        cleaned = raw_df[[date_col, symbol_col, field]].drop_duplicates(
            [date_col, symbol_col], keep="last"
        )
        wide = cleaned.pivot(index=date_col, columns=symbol_col, values=field)
        wide.index = pd.Index([str(v) for v in wide.index], name="date")
        wide.columns = pd.Index([str(v) for v in wide.columns], name="symbol")
        wide = wide.sort_index().sort_index(axis=1)
        return wide.astype("float32")

    def validate(self, matrix_df: pd.DataFrame) -> None:
        if matrix_df.index.is_monotonic_increasing is False:
            raise ValueError("OTV index 必须单调递增 (按日期排序)")
        if matrix_df.index.has_duplicates:
            raise ValueError("OTV index 不允许重复日期")

    def write(
        self, matrix_df: pd.DataFrame, name: str, root: str | Path = ".data/matrix"
    ) -> Path:
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        out_path = root / f"{name}.parquet"
        matrix_df.to_parquet(out_path)
        return out_path
