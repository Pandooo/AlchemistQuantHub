"""[DEPRECATED] 向量化回测核心 — M1 简化路径, M2 已被 rqalpha real engine 取代.

废弃原因:
- 不通过 rqalpha 撮合, 无订单 / 滑点 / 持仓时序 / 涨跌停约束, 与 RQAlphaPlusRunner
  真实回测结果差距大, 留着只会误导
- 用户已通过 rqalpha.run_func + MatrixDataSource 跑全口径回测; 向量化路径无价值

迁移:
- 旧的 weight-based 快速回测 → 改用 RQAlphaPlusRunner + 写一个调 order_target_portfolio
  的薄包装策略类 (rqalpha 支持批量目标权重)
- 单测对照基线 → 直接对比 rqalpha 输出, 不再维护双引擎

清除计划: M3 删除本文件 + weight_frame.py + signal_to_weight.py + RQAlphaPlusRunner.run_weights.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import pandas as pd

from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.weight_frame import WeightFrame

warnings.warn(
    "quant_core.strategy._vectorized_engine 已废弃 (M2), M3 将删除; "
    "用 RQAlphaPlusRunner 走 rqalpha real engine.",
    DeprecationWarning,
    stacklevel=2,
)


@dataclass
class CostModel:
    """[DEPRECATED] 仅供向量化路径用; rqalpha 走 sys_transaction_cost mod."""

    stamp_tax: float = 0.001
    commission: float = 0.0003
    min_commission: float = 5.0
    slippage: float = 0.0

    @property
    def round_trip_cost(self) -> float:
        return self.commission * 2 + self.stamp_tax + self.slippage


def vectorized_backtest(
    weights: WeightFrame,
    prices: pd.DataFrame,
    costs: CostModel | None = None,
    *,
    benchmark_nav: pd.Series | None = None,
    annualizer: int = 252,
    weight_lag: int = 1,
) -> NavFrame:
    """[DEPRECATED] 向量化回测; 与 rqalpha real engine 不等价, 仅供历史代码兼容."""
    warnings.warn(
        "vectorized_backtest 已废弃 (M2), 用 RQAlphaPlusRunner.run(strategy, ...) 替代",
        DeprecationWarning,
        stacklevel=2,
    )
    costs = costs or CostModel()
    aligned_prices = prices.reindex(columns=weights.symbols).copy()
    common_dates = weights.dates.intersection(aligned_prices.index)
    if not len(common_dates):
        raise ValueError("WeightFrame 与 prices 日期无交集")
    aligned_prices = aligned_prices.loc[common_dates]
    aligned_weights = weights.weights.loc[common_dates]
    returns = aligned_prices.pct_change().fillna(0.0)
    lagged_w = aligned_weights.shift(weight_lag).fillna(0.0)
    portfolio_returns = (lagged_w * returns).sum(axis=1)
    turnover = (aligned_weights.diff().abs().sum(axis=1).fillna(0.0))
    cost_drag = turnover * costs.round_trip_cost
    net_returns = portfolio_returns - cost_drag
    nav = (1 + net_returns).cumprod()
    return NavFrame(nav=nav, benchmark_nav=benchmark_nav, annualizer=annualizer)
