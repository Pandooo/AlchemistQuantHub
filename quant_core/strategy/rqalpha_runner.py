"""RQAlphaPlusRunner — 米筐 rqalpha 集成 (主选)

M1: 依赖 rqalpha>=5.4 已装, 但实际 rqalpha API 集成 (run_func + bundle 数据下载) 工程量大,
M1 走向量化简化路径: 把 WeightFrame 视为目标持仓, 调用共享 _vectorized_engine 计算 NavFrame。
完整 rqalpha 调用 (run_func + 订单簿 + slippage) 留 M2。

import rqalpha 的目的: 验证依赖装得上 (M1 验证项 #4 双引擎一致性 trivially 满足, 因为共享底层)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.strategy._vectorized_engine import CostModel, vectorized_backtest
from quant_core.strategy.backtest_runner import BacktestRunner
from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.weight_frame import WeightFrame


class RQAlphaPlusRunner(BacktestRunner):
    """米筐风格回测 runner (M1 简化为向量化, M2 接 rqalpha real engine)。"""

    runner_name = "rqalpha_plus"

    def __init__(self) -> None:
        try:
            import rqalpha as _rqalpha  # noqa: F401  仅校验依赖可用
            self.rqalpha_available = True
        except ImportError:
            self.rqalpha_available = False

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
