"""向量化回测核心 (RQAlphaPlusRunner / QlibRunner 共用)

模型:
- 每日开盘前按 weights[t-1] 持仓 (默认 T+1 滞后, 实际开盘价交易, 简化为收盘价)
- 收益: r_p[t] = Σ w_i[t-1] * r_i[t], r_i[t] = (close[t] / close[t-1]) - 1
- 成本: turnover_cost = Σ |w_i[t] - w_i[t-1]| * (cost_rate)
- nav[t] = nav[t-1] * (1 + r_p[t] - turnover_cost[t])

不模拟订单簿 / 流动性 / 滑点 (M1 简化, M2 接 RQAlpha real engine 时引入)。
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.weight_frame import WeightFrame


@dataclass
class CostModel:
    stamp_tax: float = 0.001  # 印花税 (单边卖出)
    commission: float = 0.0003  # 双边
    min_commission: float = 5.0  # 单笔最低 (本简化引擎忽略)
    slippage: float = 0.0  # 滑点 bps

    @property
    def round_trip_cost(self) -> float:
        # 简化: 每单位换手 ≈ commission*2 (双边) + stamp_tax (单边卖出) + slippage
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
    """向量化回测; 返回 NavFrame。"""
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
