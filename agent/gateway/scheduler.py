"""统一调度器 -- 嵌入 Web backend FastAPI lifespan 运行。

管理三类任务:
1. cron 定时任务: 数据更新、清单筛选、脚手架审计
2. hook 触发任务: 初检池非空->粗读、研究池新增->分配worker
3. 心跳检查: PTY 终端活跃度监控
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from gateway.health import HealthChecker
from gateway.hooks import HookRegistry
from gateway.notifier import Notifier

logger = logging.getLogger(__name__)

# 轮询间隔
_HOOK_CHECK_INTERVAL = 60       # hook 条件检查 (秒)
_HEALTH_CHECK_INTERVAL = 300    # 健康检查 (秒)
_CRON_CHECK_INTERVAL = 60       # cron 检查 (秒)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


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

        self._max_review_agents: int = 1  # 前端可通过 API 动态调整
        self._review_provider: str | None = None  # 粗读 agent 使用的 provider
        self._research_provider: str | None = None  # 研究 worker 使用的 provider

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

    def set_max_review_agents(self, n: int) -> None:
        """设置粗读 agent 最大并发数（前端运行时调用）。"""
        self._max_review_agents = max(1, n)
        logger.info("粗读 agent 最大并发数已更新为 %d", self._max_review_agents)

    def register_hooks(self) -> None:
        """注册默认的 hook。在 start() 前调用。"""
        try:
            from literature.pool_manager import PoolManager
            pm = PoolManager()

            # Hook 1: triage 非空且运行中 review agent 数量未达上限时, 自动补足
            self.hook_registry.register(
                name="triage_non_empty",
                check=lambda: len(pm.get_triage_queue()) > 0 and self._count_running_review() < self._max_review_agents,
                action=self._start_review_agents,
                cooldown=30,  # 30秒冷却（需要能快速补足多个 agent）
                description="初检池非空时自动补足粗读 agent 至目标并发数",
            )

            # Hook 2: 研究池有未分配的文献 -> 自动分配 Worker
            self.hook_registry.register(
                name="research_pool_auto_assign",
                check=lambda: len(pm.get_research_unassigned()) > 0,
                action=self._auto_assign_workers,
                cooldown=120,  # 2分钟冷却
                description="研究池有未分配文献时自动分配 Worker",
            )
            # 默认暂停, 等用户点击"自动研究"时恢复
            self.hook_registry.pause("triage_non_empty")
            self.hook_registry.pause("research_pool_auto_assign")
            logger.info("文献/研究 hook 已注册 (默认暂停, 等待用户启动自动研究)")
        except ImportError:
            logger.warning("literature 模块未找到, 跳过 hook 注册")

    def register_cron_tasks(self) -> None:
        """注册 cron 定时任务。在 start() 时调用。"""
        # scaffold-audit: 脚手架文档审计
        sa_config = self._cron_config.get("scaffold_audit", {})
        if sa_config.get("enabled", True):
            self._cron_tasks.append(CronTaskDef(
                name="scaffold_audit",
                schedule=sa_config.get("schedule", "0 10 * * *"),
                command=[
                    str(PROJECT_ROOT / ".venv" / "bin" / "python3"),
                    str(PROJECT_ROOT / "skills" / "scaffold-audit" / "scripts" / "scan.py"),
                ],
                description="脚手架文档审计",
                notify_on_red=sa_config.get("notify_on_red", True),
            ))
            logger.info("已注册 cron 任务: scaffold_audit (%s)", sa_config.get("schedule", "0 10 * * *"))

        # scaffold-align: 脚手架文档对齐
        align_config = self._cron_config.get("scaffold_align", {})
        if align_config.get("enabled", True):
            self._cron_tasks.append(CronTaskDef(
                name="scaffold_align",
                schedule=align_config.get("schedule", "30 10 * * *"),
                command=[
                    str(PROJECT_ROOT / ".venv" / "bin" / "python3"),
                    str(PROJECT_ROOT / "skills" / "scaffold-align" / "scripts" / "align_check.py"),
                ],
                description="脚手架文档对齐",
                notify_on_red=align_config.get("notify_on_red", True),
            ))
            logger.info("已注册 cron 任务: scaffold_align (%s)", align_config.get("schedule", "30 10 * * *"))

        # export_audit: 导出脚本文档一致性审计（每日检查 ghost references）
        export_audit_config = self._cron_config.get("export_audit", {})
        if export_audit_config.get("enabled", False):
            self._cron_tasks.append(CronTaskDef(
                name="export_audit",
                schedule=export_audit_config.get("schedule", "0 9 * * *"),
                command=[
                    str(PROJECT_ROOT / ".venv" / "bin" / "python3"),
                    str(PROJECT_ROOT / "skills" / "shennan-mkt" / "scripts" / "audit_export_scripts.py"),
                    "--fail-on-ghost",
                ],
                description="导出脚本文档一致性审计",
                notify_on_red=export_audit_config.get("notify_on_red", True),
            ))
            logger.info("已注册 cron 任务: export_audit (%s)", export_audit_config.get("schedule", "0 9 * * *"))

        # cache_refresh: Featurize 数据集每周刷新（脚本内部限定周日执行）
        cache_refresh_config = self._cron_config.get("cache_refresh", {})
        if cache_refresh_config.get("enabled", False):
            self._cron_tasks.append(CronTaskDef(
                name="cache_refresh",
                schedule=cache_refresh_config.get("schedule", "30 0 * * *"),
                command=[
                    str(PROJECT_ROOT / ".venv" / "bin" / "python3"),
                    str(PROJECT_ROOT / "skills" / "compute-featurize" / "scripts" / "cache_refresh.py"),
                ],
                description="Featurize 数据集每周刷新",
                notify_on_red=cache_refresh_config.get("notify_on_red", True),
            ))
            logger.info("已注册 cron 任务: cache_refresh (%s)", cache_refresh_config.get("schedule", "30 0 * * *"))

        strat_cache_config = self._cron_config.get("strat_cache_extend", {})
        if strat_cache_config.get("enabled", True):
            self._cron_tasks.append(CronTaskDef(
                name="strat_cache_extend",
                schedule=strat_cache_config.get("schedule", "30 22 * * *"),
                command=[
                    str(PROJECT_ROOT / ".venv" / "bin" / "python3"),
                    "-m", "data_pipeline.sources.strat.cli",
                    "run-all", "--mode", "incremental",
                ],
                description="策略分析缓存增量延展 (data_pipeline)",
                notify_on_red=strat_cache_config.get("notify_on_red", True),
            ))
            logger.info("已注册 cron 任务: strat_cache_extend (%s)", strat_cache_config.get("schedule", "30 22 * * *"))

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
        """读取 CC stop 标记文件, 精准匹配并销毁 web 创建的上游终端。

        流程:
        1. 读取 gateway/cc_hooks/.state/stopped_*.json 标记文件
        2. 用 shell_pid 匹配 pty_manager 中的终端 (session.pid)
        3. 仅销毁上游终端 (文献/数据), 不动研究终端和外部终端
        4. 删除已处理的标记文件
        """
        import json as _json
        from pathlib import Path

        state_dir = Path(__file__).resolve().parent / "cc_hooks" / ".state"
        if not state_dir.exists():
            return

        markers = list(state_dir.glob("stopped_*.json"))
        if not markers:
            return

        try:
            from web.backend.services.pty_manager import pty_manager
            sessions = pty_manager.list_sessions()
        except Exception:
            return

        # 构建 shell_pid -> terminal 映射 (只包含上游终端)
        pid_to_terminal: dict[int, dict] = {}
        for s in sessions:
            cmd = s.get("command", "")
            is_upstream = (
                ("'/literature" in cmd or "auto-literature" in cmd
                 or "'/data" in cmd or "auto-data" in cmd)
                and "auto-quant" not in cmd
            )
            if not is_upstream:
                continue
            # pty_manager 的 session 对象有 pid 属性
            session_obj = pty_manager.get(s["terminal_id"])
            if session_obj:
                pid_to_terminal[session_obj.pid] = s

        for marker in markers:
            try:
                data = _json.loads(marker.read_text(encoding="utf-8"))
                shell_pid = data.get("shell_pid", 0)
                cc_pid = data.get("cc_pid", 0)

                # 尝试用 shell_pid 匹配
                matched = pid_to_terminal.get(shell_pid)

                # 如果没匹配到, 遍历检查进程树 (shell_pid 可能不精准)
                if not matched:
                    import os
                    for spid, s in pid_to_terminal.items():
                        try:
                            # 检查 cc_pid 是否是 spid 的子孙进程
                            # 简单方法: 检查 cc_pid 的 ppid 链上是否有 spid
                            cur = cc_pid
                            for _ in range(10):  # 最多向上走 10 层
                                if cur == spid:
                                    matched = s
                                    break
                                cur = int(os.popen(f"ps -o ppid= -p {cur}").read().strip() or "0")
                                if cur <= 1:
                                    break
                        except Exception:
                            continue
                        if matched:
                            break

                if matched:
                    tid = matched["terminal_id"]
                    # kill PTY shell 进程
                    session_obj = pty_manager.get(tid)
                    if session_obj:
                        session_obj.close()
                    pty_manager.destroy(tid)
                    logger.info("已清理上游终端: %s (cc_pid=%s)", tid, cc_pid)

                # 无论是否匹配, 删除标记文件 (避免堆积)
                marker.unlink(missing_ok=True)
            except Exception as e:
                logger.warning("处理 stop 标记失败: %s: %s", marker.name, e)
                marker.unlink(missing_ok=True)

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

    def _count_running_review(self) -> int:
        """返回当前正在运行的粗读 agent 数量。"""
        try:
            from web.backend.services.pty_manager import pty_manager
            return sum(
                1 for s in pty_manager.list_sessions()
                if s["state"] == "running" and "review" in (s.get("command") or "")
            )
        except Exception:
            return 0

    async def _start_review_agents(self) -> None:
        """补足粗读 agent 至目标并发数。"""
        try:
            from web.backend.services.pty_manager import pty_manager
            from web.backend.config import build_agent_terminal_command

            current = self._count_running_review()
            need = self._max_review_agents - current
            if need <= 0:
                return

            command = build_agent_terminal_command("/literature review", provider=self._review_provider)
            started = []
            for _ in range(need):
                session = pty_manager.create(command=command)
                started.append(session.terminal_id)
                logger.info("已创建粗读 agent 终端: %s", session.terminal_id)

            msg = (
                f"初检池有待评估文献, 已启动 {len(started)} 个粗读 agent"
                f" (目标并发={self._max_review_agents}, 原有={current})"
            )
            await self.notifier.send(msg, level="info", context={"hook": "triage_non_empty"})
            logger.info(msg)
        except Exception as e:
            logger.error("启动粗读 agent 失败: %s", e, exc_info=True)

    async def _auto_assign_workers(self) -> None:
        """自动将研究池未分配文献分配给空闲 Worker。"""
        try:
            from web.backend.services.worker_pool import worker_pool
            assigned = worker_pool.try_auto_assign(provider=self._research_provider)
            if assigned:
                msg = f"自动分配 {len(assigned)} 个研究任务给 Worker: {', '.join(assigned[:3])}"
                await self.notifier.send(msg, level="info", context={"hook": "auto_assign", "doc_ids": assigned})
                logger.info(msg)
        except Exception as e:
            logger.error("Worker 自动分配失败: %s", e)

    # -- 自动筛选控制 (清单筛选 + 粗读评估 hook) --

    def start_auto_screening(self, provider: str | None = None) -> None:
        """启动自动筛选: 恢复粗读评估 hook。"""
        if provider:
            self._review_provider = provider
        self.hook_registry.resume("triage_non_empty")
        logger.info("自动筛选已启动: triage_non_empty hook 已恢复 (provider=%s)", self._review_provider)

    def stop_auto_screening(self) -> None:
        """停止自动筛选: 暂停粗读评估 hook。"""
        self.hook_registry.pause("triage_non_empty")
        logger.info("自动筛选已停止: triage_non_empty hook 已暂停")

    @property
    def auto_screening_active(self) -> bool:
        return "triage_non_empty" not in self.hook_registry._paused_hooks

    # -- 自动研究控制 (研究池分配 hook → /auto-quant) --

    def start_auto_research(self, provider: str | None = None) -> None:
        """启动自动研究: 恢复研究池自动分配 hook。"""
        if provider:
            self._research_provider = provider
        self.hook_registry.resume("research_pool_auto_assign")
        logger.info("自动研究已启动: research_pool_auto_assign hook 已恢复 (provider=%s)", self._research_provider)

    def stop_auto_research(self) -> None:
        """停止自动研究: 暂停研究池自动分配 hook。"""
        self.hook_registry.pause("research_pool_auto_assign")
        logger.info("自动研究已停止: research_pool_auto_assign hook 已暂停")

    @property
    def auto_research_active(self) -> bool:
        return "research_pool_auto_assign" not in self.hook_registry._paused_hooks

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
