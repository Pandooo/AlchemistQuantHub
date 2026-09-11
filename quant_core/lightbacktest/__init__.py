"""quant_core.lightbacktest — 轻量向量化回测引擎 (RQAlpha 逐单撮合之外的第二条执行路径)。

模块分工:

- `engine.py`       核心: 多组合目标权重执行器 `run_lightbacktest` + `MarketPanels` /
                    `PortfolioSchedule` / `LightBacktestConfig` / `LightBacktestResult`
- `panels.py`       行情面板装配 (MatrixAdapter / data_loader → MarketPanels, 进程内缓存)
- `schedule.py`     因子分组回测的调仓日程 / 成员计划 / 产物组装 (与 RQAlpha 路径共用)
- `factor_groups.py` 因子分组回测向量化实现 `run_factor_group_backtests_light`
                    (`run_score_backtest(engine="vector")` 的落点)
- `plan_engine.py`  策略侧: `LightBacktestPlanEngine` 执行 `HoldingPlan` 目标持仓事件流, 返回
                    `BacktestResult`; 可作为 `HoldingPlanBacktestRunner(engine=...)` 的引擎

约束 (涨跌停 / 停牌 / 成交量 / 滑点) 统一由 `quant_core.data.rqalpha_bridge.BacktestConstraints`
声明, 两条执行路径同一份配置。
"""

from quant_core.lightbacktest.engine import (
    MarketPanels,
    PortfolioSchedule,
    LightBacktestConfig,
    LightBacktestResult,
    run_lightbacktest,
)
from quant_core.lightbacktest.factor_groups import run_factor_group_backtests_light
from quant_core.lightbacktest.panels import DEFAULT_MARKET_FIELDS, clear_panel_cache, load_market_panels
from quant_core.lightbacktest.plan_engine import LightBacktestPlanEngine
from quant_core.lightbacktest.schedule import (
    GroupRunPlan,
    assemble_group_backtest_outputs,
    build_group_run_plan,
    fixed_interval_schedule,
    month_end_schedule,
    week_end_schedule,
)

__all__ = [
    "DEFAULT_MARKET_FIELDS",
    "GroupRunPlan",
    "MarketPanels",
    "PortfolioSchedule",
    "LightBacktestConfig",
    "LightBacktestResult",
    "LightBacktestPlanEngine",
    "assemble_group_backtest_outputs",
    "build_group_run_plan",
    "clear_panel_cache",
    "fixed_interval_schedule",
    "load_market_panels",
    "month_end_schedule",
    "run_factor_group_backtests_light",
    "run_lightbacktest",
    "week_end_schedule",
]
