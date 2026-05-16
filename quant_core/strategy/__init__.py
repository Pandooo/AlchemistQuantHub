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

# 子模块依赖差异化: nav_frame / rqalpha_runner / backtest_constraints 需要 pandas + rqalpha,
# strategy_base / model_signal_loader 是纯 Python. 用 try/except 让 package 顶层 import 在
# 依赖部分缺失时仍可加载轻量子模块 (sandbox 友好).
from quant_core.strategy.strategy_base import StrategyBase
try:
    from quant_core.strategy.nav_frame import NavFrame
    from quant_core.strategy.backtest_runner import BacktestRunner
    from quant_core.strategy.rqalpha_runner import RQAlphaPlusRunner, BacktestResult
    from quant_core.data.rqalpha_bridge import BacktestConstraints
except ImportError:  # pandas / rqalpha / 数据层缺失
    pass

__all__ = [
    "StrategyBase",
    "NavFrame",
    "BacktestRunner",
    "RQAlphaPlusRunner",
    "BacktestResult",
    "BacktestConstraints",
]
