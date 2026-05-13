"""ir_score — Information Ratio (IC 序列年化稳定性)

IR = mean(IC) / std(IC) × sqrt(annualizer / horizon)。
"""

from __future__ import annotations

import math

import pandas as pd

from quant_core.scorer.ic_scorer import ic_score


def ir_score(
    factor_values: pd.DataFrame | None = None,
    returns: pd.DataFrame | None = None,
    period: int = 1,
    *,
    ic_series: pd.Series | None = None,
    annualizer: int = 252,
) -> float:
    """两种调用路径:

    1) 给 factor_values + returns + period: 内部跑 ic_score 取该 period 的 ir
    2) 给 ic_series: 直接基于已有 IC 序列算
    """
    if ic_series is None:
        if factor_values is None or returns is None:
            raise ValueError("ir_score 需要 (factor_values + returns) 或 ic_series")
        result = ic_score(factor_values, returns, periods=(period,), annualizer=annualizer)
        return float(result[period]["ic_ir"])
    mean = float(ic_series.mean(skipna=True))
    std = float(ic_series.std(ddof=1, skipna=True))
    if not std or math.isnan(std):
        return float("nan")
    return mean / std * math.sqrt(annualizer / max(period, 1))
