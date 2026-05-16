"""quant_core.scorer.transform — 截面归一化 (zscore / rank / raw).

为 model 域 _normalize stage 提供统一入口, 也供任何需要截面归一化的场景复用.

contract:
    transform(df, mode) -> df
    - df: T×N pd.DataFrame (date × symbol)
    - mode: "zscore" / "rank" / "raw"
    - 返回与输入同 shape, 截面归一化后的 DataFrame
    - NaN 保留 NaN (不强制 fill); std=0 行返 NaN 避免除零
"""

from __future__ import annotations

import pandas as pd


def zscore_transform(df: pd.DataFrame) -> pd.DataFrame:
    """截面 zscore: (x - row_mean) / row_std (ddof=0).

    std=0 的行 → 整行 NaN. 这是显式 fail-fast: 该日因子值无截面区分度.
    """
    mean = df.mean(axis=1, skipna=True)
    std = df.std(axis=1, ddof=0, skipna=True)
    return df.sub(mean, axis=0).div(std.replace(0, float("nan")), axis=0)


def rank_transform(df: pd.DataFrame, *, pct: bool = True) -> pd.DataFrame:
    """截面排名 (默认百分位 pct=True, 输出 [0, 1])."""
    return df.rank(axis=1, pct=pct)


def transform(df: pd.DataFrame, mode: str) -> pd.DataFrame:
    """统一入口."""
    if mode == "raw":
        return df
    if mode == "rank":
        return rank_transform(df)
    if mode == "zscore":
        return zscore_transform(df)
    raise ValueError(
        f"transform: 未知 mode={mode!r}, 支持 zscore / rank / raw"
    )
