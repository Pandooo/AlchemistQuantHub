"""quant_core.strategy — 策略契约 + rqalpha 回测集成

公共 API:
- StrategyBase: class-based 策略基类, 方法签名对齐 rqalpha 约定函数
- StrategyMetadata: 策略元数据快照
- StrategyRunner: 策略回测调度器 (编排层, 对标 FactorRunner)
- StrategyResult: 策略回测产物 (包装 BacktestResult + 扩展指标)
- StrategyRegistry: 策略注册器 (发现 + 加载, 对标 FactorClassRegistry)
- StrategyEntry: 策略索引条目
- RQAlphaPlusRunner: 低级 rqalpha 回测引擎 (直接调用, 不经编排)
- BacktestResult: rqalpha 原始回测产物 (nav / portfolio / summary / positions / trades)
- HoldingPlan / HoldingEvent: 与业务无关的目标持仓事件流
- HoldingPlanBacktestRunner: 支持日终检查点、回滚和完整历史拼接的增量回测器
- BacktestHistory: 可复用的历史净值、持仓、成交与检查点
- NavFrame: 净值序列 + 派生指标 (sharpe / maxdd / calmar)
- render_strategy_backtest_charts: 策略回测标准 PNG 图表渲染
- render_strategy_backtest_charts_from_files: 从已落盘策略目录重建标准图表
- BacktestConstraints: 回测约束 (re-export from quant_core.data.rqalpha_bridge)

已废弃 (M3 移除):
- WeightFrame / signal_to_weight / _vectorized_engine.CostModel + vectorized_backtest
"""

from quant_core.strategy.strategy_base import StrategyBase, StrategyMetadata

try:
    from quant_core.data.rqalpha_bridge import BacktestConstraints
    from quant_core.strategy.backtest_runner import BacktestRunner
    from quant_core.strategy.charts import (
        render_strategy_backtest_charts,
        render_strategy_backtest_charts_from_files,
    )
    from quant_core.strategy.holding_plan import (
        EqualWeightSizer,
        HoldingEvent,
        HoldingPlan,
        PositionSizer,
        TargetType,
    )
    from quant_core.strategy.nav_frame import NavFrame
    from quant_core.strategy.registry import (
        StrategyEntry,
        StrategyRegistry,
        load_strategy_class,
        load_strategy_classes,
        load_strategy_module,
    )
    from quant_core.strategy.relay import (
        BacktestCheckpoint,
        BacktestHistory,
        BacktestUpdateResult,
        HoldingPlanBacktestRunner,
        RelayAction,
        RelayDecision,
    )
    from quant_core.strategy.rqalpha_runner import BacktestResult, RQAlphaPlusRunner
    from quant_core.strategy.runner import StrategyResult, StrategyRunner
except ImportError:
    pass

__all__ = [
    "StrategyBase",
    "StrategyMetadata",
    "StrategyRunner",
    "StrategyResult",
    "StrategyRegistry",
    "StrategyEntry",
    "load_strategy_class",
    "load_strategy_classes",
    "load_strategy_module",
    "NavFrame",
    "BacktestRunner",
    "RQAlphaPlusRunner",
    "BacktestResult",
    "HoldingEvent",
    "HoldingPlan",
    "TargetType",
    "PositionSizer",
    "EqualWeightSizer",
    "HoldingPlanBacktestRunner",
    "BacktestHistory",
    "BacktestCheckpoint",
    "BacktestUpdateResult",
    "RelayAction",
    "RelayDecision",
    "render_strategy_backtest_charts",
    "render_strategy_backtest_charts_from_files",
    "BacktestConstraints",
]
