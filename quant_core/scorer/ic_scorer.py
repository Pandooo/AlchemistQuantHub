"""ic_score — Information Coefficient 评分

每个 horizon 计算因子值 t 与未来 horizon 日累计收益的横截面 spearman 相关。
"""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np
import pandas as pd
from scipy import stats


def _spearman_row(factor_row: np.ndarray, return_row: np.ndarray) -> float:
    """单日横截面 spearmanr; 容忍部分 NaN, 全 NaN 返回 NaN。"""
    mask = ~(np.isnan(factor_row) | np.isnan(return_row))
    if mask.sum() < 3:
        return float("nan")
    rho, _ = stats.spearmanr(factor_row[mask], return_row[mask])
    return float(rho)


def ic_score(
    factor_values: pd.DataFrame,
    returns: pd.DataFrame,
    periods: Iterable[int] = (1, 5, 20),
    *,
    annualizer: int = 252,
) -> dict[int, dict]:
    """因子值 vs 未来 horizon 日累计收益 的横截面 spearman IC。

    Args:
        factor_values: date × symbol DataFrame
        returns: date × symbol 单期收益 DataFrame
        periods: 评估的未来期数
        annualizer: 年化因子 (日频 252)
    Returns:
        {period: {ic_series, ic_mean, ic_std, ic_ir, ic_t, ic_n}}
        ★ 2026-05-12 统一 key 名: 所有 IC payload 字段加 `ic_` 前缀消除歧义.
    """
    f, r = factor_values.align(returns, join="inner", axis=None)
    result: dict[int, dict] = {}
    for h in periods:
        future_ret = r.rolling(window=h, min_periods=h).sum().shift(-h)
        ic_list: list[float] = []
        idx_list: list = []
        for date in f.index:
            if date not in future_ret.index:
                continue
            ic_list.append(
                _spearman_row(
                    f.loc[date].to_numpy(dtype=float),
                    future_ret.loc[date].to_numpy(dtype=float),
                )
            )
            idx_list.append(date)
        ic_series = pd.Series(ic_list, index=pd.Index(idx_list, name="date"), name=f"ic_{h}d")
        mean = float(ic_series.mean(skipna=True))
        std = float(ic_series.std(ddof=1, skipna=True))
        n_valid = int(ic_series.notna().sum())
        ir = (
            mean / std * math.sqrt(annualizer / max(h, 1))
            if std and not math.isnan(std)
            else float("nan")
        )
        t_stat = mean / (std / math.sqrt(n_valid)) if std and n_valid > 1 else float("nan")
        result[h] = {
            "ic_series": ic_series,
            "ic_mean": mean,
            "ic_std": std,
            "ic_ir": ir,
            "ic_t": t_stat,
            "ic_n": n_valid,
        }
    return result
