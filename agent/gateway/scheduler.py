"""统一调度器 — AQH M2 简化版 (独立 daemon 启动 + cron + 心跳).

管理三类任务:
1. cron 定时任务: factor 增量 / strategy 增量 / 文档审计 (auto-scaffold/audit)
2. hook 触发任务: M2 默认无 (literature 与研究阶段已解耦, M3+ 视需要扩展)
3. 心跳检查: PTY 终端活跃度监控 (M3+ web 模块就绪后启用)

启动方式:
    python -m agent.gateway daemon  # 独立 daemon (推荐)
    python -m agent.gateway run-now  # 手动触发一次全部 cron
    python -m agent.gateway status   # 状态查询
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from agent.gateway.health import HealthChecker
from agent.gateway.hooks import HookRegistry
from agent.gateway.notifier import Notifier

logger = logging.getLogger(__name__)

# 轮询间隔
_HOOK_CHECK_INTERVAL = 60       # hook 条件检查 (秒)
_HEALTH_CHECK_INTERVAL = 300    # 健康检查 (秒)
_CRON_CHECK_INTERVAL = 60       # cron 检查 (秒)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


# ── Cron 任务定义 ────────────────────────────────────────────────────────────


@dataclass
class CronTaskDef:
    """Cron 定时任务定义。仅支持 '分 时 * * *' 格式（每日定时）。"""
    name: str
    schedule: str               # cron 表达式 (如 "0 10 * * *")
    command: list[str]          # subprocess 命令
    description: str = ""
    notify_on_red: bool = True  # 返回码 2 时发通知
    _last_run_date: str = field(default="", repr=False)

    def should_run(self, now: datetime) -> bool:
        """判断当前时刻是否应运行（每天最多一次）。"""
        today = now.strftime("%Y-%m-%d")
        if self._last_run_date == today:
            return False
        try:
            parts = self.schedule.split()
            minute, hour = int(parts[0]), int(parts[1])
            return now.hour == hour and now.minute == minute
        except (IndexError, ValueError):
            return False

    def mark_ran(self) -> None:
        self._last_run_date = datetime.now().strftime("%Y-%m-%d")


class GatewayScheduler:
    """统一流水线调度器。

    嵌入 FastAPI lifespan, 启动后在后台运行 hook 检查和健康监控循环。
    """

    def __init__(self, config: dict | None = None):
        config = config or {}
        self.notifier = Notifier(config)
        self.health_checker = HealthChecker(
            pause_threshold=config.get("pause_threshold", 600),
            notifier=self.notifier,
        )
        self.hook_registry = HookRegistry()

        self._hook_interval = _HOOK_CHECK_INTERVAL
        self._health_interval = config.get("health_check_interval", _HEALTH_CHECK_INTERVAL)

        self._hook_task: asyncio.Task | None = None
        self._health_task: asyncio.Task | None = None
        self._cron_task: asyncio.Task | None = None
        self._cron_tasks: list[CronTaskDef] = []
        self._running = False
        self._cron_config = config.get("cron_tasks", {})

    def register_hooks(self) -> None:
        """注册默认的 hook (M2: 无 literature hook, M3+ 视需要补).

        AQH M2 阶段 hook 留空 — literature 已与研究阶段解耦, 不在 gateway 自动派发研究.
        若 M3+ 需要事件触发任务 (如 matrix 落 → factor 增量), 在此扩展.
        """
        logger.info("hook 注册: M2 阶段无默认 hook (literature 已解耦, 不自动派发研究)")

    def register_cron_tasks(self) -> None:
        """注册 cron 定时任务. M2 默认四类:

        1. factor_increment — 21:00 因子增量跑批 (扫 factor_standard/registry.yaml)
        2. strategy_increment — 21:30 策略增量跑批 (扫 strategy_standard/registry.yaml, 在 factor 之后)
        3. scaffold_audit — 10:00 文档审计 (auto-scaffold/audit)
        4. cache_refresh — 周日 00:30 Featurize 数据集刷新

        所有任务可由 config/settings.yaml gateway.cron_tasks.<name> 覆盖 schedule / enabled / notify_on_red.
        """
        venv_python = str(PROJECT_ROOT / ".venv" / "bin" / "python3")

        # 1. factor 增量跑批 (核心)
        fi_config = self._cron_config.get("factor_increment", {})
        if fi_config.get("enabled", True):
            self._cron_tasks.append(CronTaskDef(
                name="factor_increment",
                schedule=fi_config.get("schedule", "0 21 * * *"),
                command=[
                    venv_python, "-m", "agent.gateway.tasks.factor_increment",
                ],
                description="因子标准包增量跑批 (扫 factor_standard/registry.yaml)",
                notify_on_red=fi_config.get("notify_on_red", True),
            ))
            logger.info("已注册 cron 任务: factor_increment (%s)", fi_config.get("schedule", "0 21 * * *"))

        # 2. strategy 增量跑批 (在 factor 之后, 等因子 score 完整)
        si_config = self._cron_config.get("strategy_increment", {})
        if si_config.get("enabled", True):
            self._cron_tasks.append(CronTaskDef(
                name="strategy_increment",
                schedule=si_config.get("schedule", "30 21 * * *"),
                command=[
                    venv_python, "-m", "agent.gateway.tasks.strategy_increment",
                ],
                description="策略标准包增量跑批 (扫 strategy_standard/registry.yaml)",
                notify_on_red=si_config.get("notify_on_red", True),
            ))
            logger.info("已注册 cron 任务: strategy_increment (%s)", si_config.get("schedule", "30 21 * * *"))

        # 3. scaffold-audit: 文档审计 (auto-scaffold/audit)
        sa_config = self._cron_config.get("scaffold_audit", {})
        if sa_config.get("enabled", True):
            self._cron_tasks.append(CronTaskDef(
                name="scaffold_audit",
                schedule=sa_config.get("schedule", "0 10 * * *"),
                command=[
                    venv_python,
                    str(PROJECT_ROOT / "agent" / "skills" / "scaffold" / "audit" / "scripts" / "audit.py"),
                ],
                description="脚手架文档审计 (auto-scaffold/audit)",
                notify_on_red=sa_config.get("notify_on_red", True),
            ))
            logger.info("已注册 cron 任务: scaffold_audit (%s)", sa_config.get("schedule", "0 10 * * *"))

        # 4. cache_refresh: Featurize 数据集每周刷新 (脚本内部限定周日执行)
        cache_refresh_config = self._cron_config.get("cache_refresh", {})
        if cache_refresh_config.get("enabled", False):
            self._cron_tasks.append(CronTaskDef(
                name="cache_refresh",
                schedule=cache_refresh_config.get("schedule", "30 0 * * *"),
                command=[
                    venv_python,
                    str(PROJECT_ROOT / "agent" / "skills" / "compute" / "featurize" / "scripts" / "cache_refresh.py"),
                ],
                description="Featurize 数据集每周刷新",
                notify_on_red=cache_refresh_config.get("notify_on_red", True),
            ))
            logger.info("已注册 cron 任务: cache_refresh (%s)", cache_refresh_config.get("schedule", "30 0 * * *"))

    def start(self) -> None:
        """启动后台调度循环。"""
        if self._running:
            return
        self._running = True
        self.register_hooks()
        self.register_cron_tasks()
        self._hook_task = asyncio.create_task(self._hook_loop())
        self._health_task = asyncio.create_task(self._health_loop())
        if self._cron_tasks:
            self._cron_task = asyncio.create_task(self._cron_loop())
        logger.info(
            "Gateway 启动: hook 检查间隔=%ds, 健康检查间隔=%ds, cron 任务=%d个",
            self._hook_interval, self._health_interval, len(self._cron_tasks),
        )

    async def shutdown(self) -> None:
        """关闭调度器。"""
        self._running = False
        for task in (self._hook_task, self._health_task, self._cron_task):
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        logger.info("Gateway 已关闭")

    async def _hook_loop(self) -> None:
        """周期性检查 hook 条件 + 清理已退出上游终端。"""
        logger.info("Hook 检查循环已启动, 间隔=%ds", self._hook_interval)
        while self._running:
            try:
                triggered = await self.hook_registry.check_and_trigger()
                if triggered:
                    logger.info("本轮触发的 hooks: %s", triggered)
                # 读取 stop 标记, 精准清理上游终端
                self._cleanup_stopped_terminals()
            except Exception as e:
                logger.error("Hook 检查循环异常: %s", e, exc_info=True)
            await asyncio.sleep(self._hook_interval)

    def _cleanup_stopped_terminals(self) -> None:
        """[M3+ 待补] 读取 CC stop 标记文件清理 web 创建的上游终端.

        AAQ 该函数依赖 cc_hooks 状态文件 + web.backend.services.pty_manager,
        AQH 不走 cc_hooks 路线 + web 模块尚未实化, 本函数留 noop 占位.
        """
        return  # M2 noop

    async def _health_loop(self) -> None:
        """周期性健康检查。"""
        while self._running:
            try:
                await self._do_health_check()
            except Exception as e:
                logger.error("健康检查循环异常: %s", e)
            await asyncio.sleep(self._health_interval)

    async def _cron_loop(self) -> None:
        """每分钟检查是否有 cron 任务到期。"""
        logger.info("Cron 检查循环已启动, 任务数=%d", len(self._cron_tasks))
        while self._running:
            try:
                now = datetime.now()
                for task_def in self._cron_tasks:
                    if task_def.should_run(now):
                        await self._run_cron_task(task_def)
            except Exception as e:
                logger.error("Cron 检查循环异常: %s", e, exc_info=True)
            await asyncio.sleep(_CRON_CHECK_INTERVAL)

    async def _run_cron_task(self, task_def: CronTaskDef) -> None:
        """执行一个 cron 任务（subprocess）。"""
        task_def.mark_ran()
        logger.info("执行 cron 任务: %s (%s)", task_def.name, task_def.description)
        try:
            proc = await asyncio.create_subprocess_exec(
                *task_def.command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(PROJECT_ROOT),
            )
            stdout, stderr = await proc.communicate()
            logger.info(
                "Cron 任务 %s 完成: returncode=%s",
                task_def.name, proc.returncode,
            )
            if proc.returncode == 2 and task_def.notify_on_red:
                await self.notifier.send(
                    f"[cron] {task_def.description}发现 RED 级别问题，请查看 logs/scaffold-audit/latest.md",
                    level="warning",
                    context={"cron_task": task_def.name, "returncode": proc.returncode},
                )
            elif proc.returncode == 1:
                logger.info("Cron 任务 %s 有 YELLOW 告警", task_def.name)
        except Exception as e:
            logger.error("Cron 任务 %s 执行失败: %s", task_def.name, e, exc_info=True)

    async def _do_health_check(self) -> None:
        """执行一次健康检查。"""
        try:
            from web.backend.services.pty_manager import pty_manager
            sessions = pty_manager.list_sessions()

            for s in sessions:
                if s["state"] == "running" and s.get("subscriber_count", 0) > 0:
                    self.health_checker.update_activity(s["terminal_id"])

            alerts = await self.health_checker.check_all(sessions)
            if alerts:
                logger.info("健康检查发现 %d 个异常终端", len(alerts))
        except ImportError:
            pass

    # ── M2: literature 派发 / web pty_manager / worker_pool 全部 noop / 删 ──
    # AAQ 中的 _count_running_review / _start_review_agents / _auto_assign_workers /
    # start_auto_screening / start_auto_research 等方法依赖 web.backend + literature
    # 派发 hook, AQH M2 已废 (literature 与研究阶段解耦, web 仍是骨架). 全删.

    # -- 状态查询 --

    def get_status(self) -> dict[str, Any]:
        """获取 gateway 状态摘要。"""
        return {
            "running": self._running,
            "hooks": self.hook_registry.list_hooks(),
            "health": self.health_checker.get_all_health(),
            "cron_tasks": [
                {
                    "name": t.name,
                    "schedule": t.schedule,
                    "description": t.description,
                    "last_run_date": t._last_run_date or None,
                }
                for t in self._cron_tasks
            ],
            "recent_notifications": self.notifier.get_recent_logs(limit=20),
        }


# 全局单例 (在 lifespan 中初始化)
gateway_scheduler: GatewayScheduler | None = None


def get_gateway() -> GatewayScheduler | None:
    return gateway_scheduler
