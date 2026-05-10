"""WeightFrame — date × symbol → weight (策略 IO 标准)。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date as date_type, datetime
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class WeightFrame:
    """日权重矩阵; 行和默认应 = 1, long-only 时全部非负。"""

    weights: pd.DataFrame  # date × symbol
    sum_tol: float = 1e-4
    allow_short: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.weights, pd.DataFrame):
            raise TypeError("weights 必须是 pd.DataFrame (date × symbol)")
        self.weights = self.weights.fillna(0.0).astype(float)

    @property
    def dates(self) -> pd.Index:
        return self.weights.index

    @property
    def symbols(self) -> pd.Index:
        return self.weights.columns

    def normalize(self, *, target_sum: float = 1.0) -> "WeightFrame":
        total = self.weights.sum(axis=1)
        norm = self.weights.div(total.replace(0, np.nan), axis=0).fillna(0.0) * target_sum
        return WeightFrame(weights=norm, sum_tol=self.sum_tol, allow_short=self.allow_short)

    def lag(self, n: int = 1) -> "WeightFrame":
        return WeightFrame(
            weights=self.weights.shift(n).fillna(0.0),
            sum_tol=self.sum_tol,
            allow_short=self.allow_short,
        )

    def align(self, universe: list[str]) -> "WeightFrame":
        aligned = self.weights.reindex(columns=universe).fillna(0.0)
        return WeightFrame(weights=aligned, sum_tol=self.sum_tol, allow_short=self.allow_short)

    def to_signal(self) -> pd.DataFrame:
        return (self.weights > 0).astype(int)

    def assert_valid(self) -> None:
        if not self.allow_short and (self.weights < -self.sum_tol).any().any():
            raise ValueError("WeightFrame 含负权重但 allow_short=False")
        row_sums = self.weights.sum(axis=1)
        bad_rows = row_sums[(row_sums - 1.0).abs() > self.sum_tol]
        if len(bad_rows):
            raise ValueError(
                f"WeightFrame 有 {len(bad_rows)} 行行和 ≠ 1 (容差 {self.sum_tol}); 调用 normalize() 修正"
            )

    @classmethod
    def from_weights(
        cls,
        weights: pd.Series | dict[str, float],
        *,
        date: str | datetime | date_type | Any | None = None,
    ) -> "WeightFrame":
        if isinstance(weights, dict):
            weights = pd.Series(weights)
        if date is None:
            date = pd.Timestamp.today().normalize()
        elif not isinstance(date, str):
            date = pd.Timestamp(date)
        df = pd.DataFrame([weights.to_dict()], index=[date])
        return cls(weights=df)

    @classmethod
    def from_signal(
        cls,
        signal: pd.DataFrame,
        *,
        method: str = "equal",
        top_n: int | None = None,
    ) -> "WeightFrame":
        from quant_core.strategy.signal_to_weight import signal_to_weight

        return cls(weights=signal_to_weight(signal, method=method, top_n=top_n))
