"""[DEPRECATED] signal_to_weight — 信号 → WeightFrame 转换器.

废弃原因:
- WeightFrame / _vectorized_engine 整体在 M2 弃用 (见对应文件头注释)
- 策略要把信号转目标持仓, 在 handle_bar 内用 rqalpha order_target_portfolio /
  order_target_percent 表达即可, 无需中间矩阵

清除计划: M3 删除本文件 + weight_frame.py + _vectorized_engine.py.
"""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

warnings.warn(
    "quant_core.strategy.signal_to_weight 已废弃 (M2), M3 将删除.",
    DeprecationWarning,
    stacklevel=2,
)


def signal_to_weight(
    signal: pd.DataFrame,
    *,
    method: str = "equal",
    top_n: int | None = None,
    ascending: bool = False,
) -> pd.DataFrame:
    """[DEPRECATED] signal (date × symbol) → weights (行和=1)."""
    s = signal.fillna(0.0).astype(float)
    if method == "equal":
        if top_n is None:
            mask = s > 0
        else:
            ranks = s.rank(axis=1, ascending=not ascending, method="first")
            mask = ranks <= top_n
        return _normalize_rows(mask.astype(float))
    if method == "rank":
        ranks = s.rank(axis=1, ascending=not ascending, method="average")
        if top_n is not None:
            ranks = ranks.where(ranks <= top_n, 0.0)
        return _normalize_rows(ranks)
    if method == "score":
        adjusted = s.sub(s.min(axis=1), axis=0) + 1e-9
        if top_n is not None:
            ranks = s.rank(axis=1, ascending=not ascending, method="first")
            adjusted = adjusted.where(ranks <= top_n, 0.0)
        return _normalize_rows(adjusted)
    if method == "proportional":
        adjusted = s.sub(s.min(axis=1), axis=0)
        return _normalize_rows(adjusted)
    if method == "quantile":
        if top_n is None:
            raise ValueError("method=quantile 必须指定 top_n")
        ranks = s.rank(axis=1, ascending=not ascending, method="first")
        return _normalize_rows((ranks <= top_n).astype(float))
    raise ValueError(f"未知 method: {method!r}")


def _normalize_rows(df: pd.DataFrame) -> pd.DataFrame:
    total = df.sum(axis=1)
    return df.div(total.replace(0, np.nan), axis=0).fillna(0.0)
