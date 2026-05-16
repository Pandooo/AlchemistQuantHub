"""quant_core.factor.forward_returns — 未来收益矩阵公共计算.

抽自 FactorRunner.run() 内部 forward_returns 计算, 供:
- FactorRunner (原使用方)
- ModelRunner (model 评估窗 returns 加载)
- model-train / model-evaluate scripts
共享同一份"PIT 安全" forward returns 算法.

★ 关键约定 (与 factor.runner / scorer.ic_score 对齐):
- `fill_method=None` — pct_change 不填充 NaN (避免污染 IC)
- `.shift(-h)` — 把 t+h 收益归属到 t (factor_t 时点已知 forward return)
- 输入 close 必须是 T×N (date × symbol), index 为交易日
"""

from __future__ import annotations

from typing import Iterable

import pandas as pd


def compute_forward_returns(
    close: pd.DataFrame,
    horizons: Iterable[int],
) -> dict[int, pd.DataFrame]:
    """close T×N → {h: forward_return[h] T×N}.

    forward_return[h][t] = (close[t+h] / close[t] - 1) (累乘近似 pct_change(h))

    示例:
        >>> close = pd.DataFrame(...)  # 交易日 × 股票
        >>> ret = compute_forward_returns(close, horizons=(1, 5, 20))
        >>> ret[5].loc['2024-01-01']  # 2024-01-01 起 5 个交易日累计收益
    """
    return {
        int(h): close.pct_change(periods=int(h), fill_method=None).shift(-int(h))
        for h in horizons
    }


def compute_single_period_return(close: pd.DataFrame) -> pd.DataFrame:
    """单期 (1 日) 收益矩阵. 与 ic_score 内部对齐.

    分离出来便于 ic_score / model evaluator 共用 (不必每次重算).
    """
    return close.pct_change(fill_method=None)
