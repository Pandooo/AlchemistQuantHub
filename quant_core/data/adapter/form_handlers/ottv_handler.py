"""OTTV — 一日多记录 (例: 涨跌停公告 / 异动)。

matrix 设计: index=MultiIndex(date, datetime), columns=[symbol], value=field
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
        date_col = spec.get("date_col", "date")
        time_col = spec.get("time_col", "time")
        symbol_col = spec.get("symbol_col", "symbol")
        field = spec["field"]
        for col in (date_col, time_col, symbol_col, field):
            if col not in raw_df.columns:
                raise ValueError(f"OTTV.fit: raw_df 必须含 {col}")
        # 去重 (date, time, symbol)
        cleaned = raw_df[[date_col, time_col, symbol_col, field]].drop_duplicates(
            [date_col, time_col, symbol_col], keep="last"
        )
        wide = cleaned.pivot(index=[date_col, time_col], columns=symbol_col, values=field)
        wide.index = pd.MultiIndex.from_tuples(
            [(str(d), str(t)) for d, t in wide.index], names=["date", "datetime"]
        )
        wide.columns = pd.Index([str(c) for c in wide.columns], name="symbol")
        wide = wide.sort_index().sort_index(axis=1)
        return wide

    def validate(self, matrix_df: pd.DataFrame) -> None:
        if not isinstance(matrix_df.index, pd.MultiIndex):
            raise ValueError("OTTV index 必须是 MultiIndex (date, datetime)")
        if matrix_df.index.nlevels != 2:
            raise ValueError(f"OTTV index 必须正好 2 levels, 收到 {matrix_df.index.nlevels}")

    def write(
        self, matrix_df: pd.DataFrame, name: str, root: str | Path = ".data/matrix"
    ) -> Path:
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        out_path = root / f"{name}.parquet"
        matrix_df.to_parquet(out_path)
        return out_path
