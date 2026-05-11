"""quant_core.strategy — 策略契约 + rqalpha 回测集成

公共 API (M2):
- StrategyBase: class-based 策略基类, 方法签名对齐 rqalpha 约定函数
- RQAlphaPlusRunner: 用 rqalpha 跑回测, 数据走 .data/matrix
- BacktestResult: 回测产物 (nav / portfolio / summary / positions / trades / raw)
- BacktestRunner: ABC
- NavFrame: 净值序列 + 派生指标 (sharpe / maxdd / calmar)

已废弃 (M3 移除):
- WeightFrame / signal_to_weight / _vectorized_engine.CostModel + vectorized_backtest
  (向量化对照路径; 不接 rqalpha real engine, 留着只会误导)
"""

from quant_core.strategy.strategy_base import StrategyBase
from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.backtest_runner import BacktestRunner
from quant_core.strategy.rqalpha_runner import RQAlphaPlusRunner, BacktestResult

__all__ = [
    "StrategyBase",
    "NavFrame",
    "BacktestRunner",
    "RQAlphaPlusRunner",
    "BacktestResult",
]
