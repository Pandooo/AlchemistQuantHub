"""QlibRunner — 备选回测引擎 (M1 走共享向量化引擎)

完整物理迁移 AAQ qlib/engine/unified (rebalance_loop / cash_account / cost_models / asset_class)
留 M2 (其复杂度 ≈ 半个 milestone, 当前没有真实策略需要其专属功能 — 净额结算 / 保证金 / 多资产类)。

M1 双引擎一致性: 与 RQAlphaPlusRunner 共享 _vectorized_engine, 输入相同 ⇒ NavFrame 一致 (差异 0)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.strategy._vectorized_engine import CostModel, vectorized_backtest
from quant_core.strategy.backtest_runner import BacktestRunner
from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.weight_frame import WeightFrame


class QlibRunner(BacktestRunner):
    """qlib 风格备选 runner (M1 简化为向量化, M2 物理迁移 AAQ unified 引擎)。"""

    runner_name = "qlib"

    def run(
        self,
        weights: WeightFrame,
        prices: pd.DataFrame,
        costs: CostModel | None = None,
        **kwargs,
    ) -> NavFrame:
        return vectorized_backtest(
            weights=weights,
            prices=prices,
            costs=costs,
            benchmark_nav=kwargs.get("benchmark_nav"),
            annualizer=kwargs.get("annualizer", 252),
            weight_lag=kwargs.get("weight_lag", 1),
        )
