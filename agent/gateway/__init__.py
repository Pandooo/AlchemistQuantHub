"""agent.gateway — 调度网关 (M2 实化).

核心组件:
- scheduler.py — GatewayScheduler (cron + hook + 心跳, 异步事件循环)
- tasks/factor_increment.py — 因子标准包增量跑批
- tasks/strategy_increment.py — 策略标准包增量跑批
- health.py / notifier.py / hooks.py — 健康监控 + 通知 + 事件钩子框架

启动方式 (python -m agent.gateway):
- daemon — 独立 daemon (推荐, 阻塞)
- run-now — 手动触发增量
- status — 状态查询

M3+ 路线: 升级为任务队列 (Redis-backed) + web API + literature 派发 hook.
"""

from agent.gateway.scheduler import GatewayScheduler, get_gateway

__all__ = ["GatewayScheduler", "get_gateway"]
