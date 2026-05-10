"""quant_core.strategy — 策略契约 + 双引擎回测

- WeightFrame / NavFrame: 策略 IO 标准
- StrategyBase: RQAlphaPlus 风格 init + handle_bar 基类
- BacktestRunner ABC: 双引擎抽象
  - RQAlphaPlusRunner (主选, 米筐开源 rqalpha)
  - QlibRunner (备选, 来自 AAQ qlib.backtest)
- signal_to_weight: 信号→权重转换器
"""

from quant_core.strategy.weight_frame import WeightFrame
from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.strategy_base import StrategyBase
from quant_core.strategy.backtest_runner import BacktestRunner, RQAlphaPlusRunner, QlibRunner

__all__ = ["WeightFrame", "NavFrame", "StrategyBase", "BacktestRunner", "RQAlphaPlusRunner", "QlibRunner"]
