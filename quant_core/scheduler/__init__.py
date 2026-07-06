"""quant_core.scheduler — 池侧企业级任务调度 (raw 多波次 → 拓扑增量 → 因子/回测更新)。

确定性守护进程 (P1): 时间窗 + 水位事件驱动, patience 去抖合批,
三个 wave (matrix 重建 → factor score 增量 → 增量回测) 复用既有 CLI 执行体。
状态记账走统一状态库 (P12): schedule_run / schedule_task / schedule_trigger 三表。

入口: python -m quant_core.scheduler {plan|run|daemon|status|trigger}
"""
from quant_core.scheduler.config import SchedulerConfig, load_config
from quant_core.scheduler.planner import Plan, build_plan

__all__ = ["SchedulerConfig", "load_config", "Plan", "build_plan"]
