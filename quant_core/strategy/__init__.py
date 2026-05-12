"""quant_core.strategy — 策略契约 + rqalpha 回测集成

公共 API (M2):
- StrategyBase: class-based 策略基类, 方法签名对齐 rqalpha 约定函数
- RQAlphaPlusRunner: 用 rqalpha 跑回测, 数据走 .data/matrix
- BacktestResult: 回测产物 (nav / portfolio / summary / positions / trades / raw)
- BacktestRunner: ABC
- NavFrame: 净值序列 + 派生指标 (sharpe / maxdd / calmar)
- BacktestConstraints: 回测约束 (re-export from quant_core.data.rqalpha_bridge); 用户消费层便利 import

已废弃 (M3 移除):
- WeightFrame / signal_to_weight / _vectorized_engine.CostModel + vectorized_backtest
  (向量化对照路径; 不接 rqalpha real engine, 留着只会误导)
"""

from quant_core.strategy.strategy_base import StrategyBase
from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.backtest_runner import BacktestRunner
from quant_core.strategy.rqalpha_runner import RQAlphaPlusRunner, BacktestResult

# Convenience re-export — 用户写 run.py 时少敲一行 import.
# 核心模块 (strategy_base / rqalpha_runner / backtest_runner / nav_frame) 仍不依赖数据层,
# 数据耦合只发生在 __init__.py 的 facade 层 (晚于子模块加载, 不构成循环依赖).
from quant_core.data.rqalpha_bridge import BacktestConstraints

__all__ = [
    "StrategyBase",
    "NavFrame",
    "BacktestRunner",
    "RQAlphaPlusRunner",
    "BacktestResult",
    "BacktestConstraints",
]
