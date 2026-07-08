"""OTIV — 指标也是主键 (例: 多指标快照, indicators 抽到 matrix 名)。

每个 indicator 拆成一个独立的 OTV matrix 文件; fit 返回 dict[indicator -> OTV df]。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd


@dataclass
class OTIVHandler:
    form: ClassVar[str] = "OTIV"

    def fit(self, raw_df: pd.DataFrame, spec: dict[str, Any]) -> dict[str, pd.DataFrame]:
        date_col = spec.get("date_col", "date")
        symbol_col = spec.get("symbol_col", "symbol")
        indicators = spec["indicators"]  # list[str]
        for col in (date_col, symbol_col, *indicators):
            if col not in raw_df.columns:
                raise ValueError(f"OTIV.fit: raw_df 必须含 {col}")
        out: dict[str, pd.DataFrame] = {}
        for ind in indicators:
            cleaned = raw_df[[date_col, symbol_col, ind]].drop_duplicates(
                [date_col, symbol_col], keep="last"
            )
            wide = cleaned.pivot(index=date_col, columns=symbol_col, values=ind)
            wide.index = pd.DatetimeIndex(pd.to_datetime(wide.index), name="date")
            wide.columns = pd.Index([str(v) for v in wide.columns], name="symbol")
            wide = wide.sort_index().sort_index(axis=1)
            out[ind] = wide.astype("float32")
        return out

    def validate(self, matrix_df: pd.DataFrame | dict[str, pd.DataFrame]) -> None:
        if isinstance(matrix_df, dict):
            if not matrix_df:
                raise ValueError("OTIV 至少 1 个 indicator")
            for ind, df in matrix_df.items():
                if df.index.has_duplicates:
                    raise ValueError(f"OTIV indicator={ind} index 重复")
        else:
            # 单 OTV df 也能过校验 (拆分后落地)
            if matrix_df.index.has_duplicates:
                raise ValueError("OTIV (单 indicator OTV) index 重复")

    def write(
        self,
        matrix_df: pd.DataFrame | dict[str, pd.DataFrame],
        name: str,
        root: str | Path = ".data/matrix",
    ) -> list[Path]:
        """OTIV 把 indicators 拆成多个 OTV 目录落地。name 应含 <indicator> 占位符。"""
        from quant_core.matrix import store

        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        if isinstance(matrix_df, dict):
            paths: list[Path] = []
            for ind, df in matrix_df.items():
                fname = name.replace("<indicator>", ind) if "<indicator>" in name else f"{name}_{ind}"
                paths.append(store.write_full(store.matrix_dir(root, fname), df))
            return paths
        # 单 df 直接落
        return [store.write_full(store.matrix_dir(root, name), matrix_df)]
