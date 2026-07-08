"""OV — 无时序快照 (例: 股票中文名)。

matrix 设计: index=[0], columns=[asset], value=field
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd


@dataclass
class OVHandler:
    form: ClassVar[str] = "OV"

    def fit(self, raw_df: pd.DataFrame, spec: dict[str, Any]) -> pd.DataFrame:
        """raw_df: 含 symbol + 1 个字段的 DataFrame; spec: {symbol_col, field}"""
        symbol_col = spec.get("symbol_col", "symbol")
        field = spec["field"]
        if symbol_col not in raw_df.columns or field not in raw_df.columns:
            raise ValueError(f"OV.fit: raw_df 必须含 {symbol_col} 和 {field}")
        # OV: 单行 index=[0], columns 是各资产
        wide = raw_df[[symbol_col, field]].drop_duplicates(symbol_col).set_index(symbol_col)[field]
        df = pd.DataFrame([wide.to_dict()], index=[0])
        df.index.name = "snapshot"
        return df

    def validate(self, matrix_df: pd.DataFrame) -> None:
        if len(matrix_df.index) != 1:
            raise ValueError(f"OV 应只有 1 行 index, 收到 {len(matrix_df.index)}")
        if len(matrix_df.columns) == 0:
            raise ValueError("OV 应至少含 1 列 (资产)")

    def write(
        self, matrix_df: pd.DataFrame, name: str, root: str | Path = ".data/matrix"
    ) -> Path:
        from quant_core.matrix import store

        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        return store.write_full(store.matrix_dir(root, name), matrix_df)
