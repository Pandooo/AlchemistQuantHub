"""signal_to_weight — 信号 → 权重转换器

支持: equal / rank / score / proportional / quantile
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def signal_to_weight(
    signal: pd.DataFrame,
    *,
    method: str = "equal",
    top_n: int | None = None,
    ascending: bool = False,
) -> pd.DataFrame:
    """signal (date × symbol) → weights (行和=1)。

    method:
        - equal: top_n 等权 (top_n=None 时, signal>0 等权)
        - rank: 按 rank 加权 (高 rank 权重高), 归一
        - score: 直接按 signal 值加权 (强制非负后归一)
        - proportional: signal 减最小后归一
        - quantile: top_n 分位等权 (要求 top_n)
    """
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
