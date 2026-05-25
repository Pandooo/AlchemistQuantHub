"""quant_core.factor.forward_returns — 未来收益矩阵公共计算.

抽自 FactorRunner.run() 内部 forward_returns 计算, 供:
- FactorRunner (原使用方)
- ModelRunner (model 评估窗 returns 加载)
- model-train / model-evaluate scripts
共享同一份"PIT 安全" forward returns 算法.

★ 关键约定 (与 factor.runner / scorer.ic_score 对齐):
- `fill_method=None` — pct_change 不填充 NaN (避免污染 IC)
- `entry_lag=1` — 标准因子回测按 T 日因子、T+1 建仓、T+1→T+1+h 收益归属到 T
- 输入 close 必须是 T×N (date × symbol), index 为交易日
"""

from __future__ import annotations

from typing import Iterable

import pandas as pd


def compute_forward_returns(
    close: pd.DataFrame,
    horizons: Iterable[int],
    *,
    entry_lag: int = 1,
) -> dict[int, pd.DataFrame]:
    """close T×N → {h: forward_return[h] T×N}.

    forward_return[h][t] = close[t+entry_lag+h] / close[t+entry_lag] - 1.

    默认 `entry_lag=1` 对齐低频因子策略的实际执行: T 日收盘后得到因子,
    T+1 收盘建仓, 持有 h 个交易日, 以 T+1+h 收盘退出。对研报常见
    "T+1 收盘到 T+11 收盘" 口径, 使用 `horizons=(10,), entry_lag=1`。

    示例:
        >>> close = pd.DataFrame(...)  # 交易日 × 股票
        >>> ret = compute_forward_returns(close, horizons=(10,), entry_lag=1)
        >>> ret[10].loc['2024-01-01']  # T+1 close → T+11 close
    """
    lag = max(int(entry_lag), 0)
    return {
        int(h): close.shift(-(lag + int(h))).divide(close.shift(-lag)) - 1.0
        for h in horizons
    }


def compute_single_period_return(close: pd.DataFrame) -> pd.DataFrame:
    """单期 (1 日) 收益矩阵. 与 ic_score 内部对齐.

    分离出来便于 ic_score / model evaluator 共用 (不必每次重算).
    """
    return close.pct_change(fill_method=None)
