"""统一调度器 — AQH M3 (独立 daemon + cron + hook 事件触发 + CC 状态感知).

管理三类任务:
1. cron 定时任务: factor 增量 / strategy 增量 / 文档审计 (auto-scaffold/audit)
2. hook 触发任务: state_index_change (新因子初始化) + matrix_cascade (数据级联)
3. 心跳检查: CC 会话状态监控 + PTY 终端活跃度 (web 就绪后)

启动方式:
    python -m agent.gateway daemon  # 独立 daemon (推荐)
    python -m agent.gateway run-now  # 手动触发一次全部 cron
    python -m agent.gateway status   # 状态查询
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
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
    """Cron 定时任务定义。支持 '分 时 * * *' (每日) 或 '分 时 * * 周' (每周) 格式。
    第 5 字段为周几 (cron 约定: 0=周日, 1=周一, ..., 6=周六, 7=周日)。"""
    name: str
    schedule: str               # cron 表达式 (如 "0 10 * * *" 或 "0 20 * * 0")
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
            if now.hour != hour or now.minute != minute:
                return False
            # 支持第 5 字段 (周几): 0/7=周日, 1=周一, ..., 6=周六
            if len(parts) >= 5 and parts[4] != "*":
                cron_dow = int(parts[4])
                # Python weekday(): 0=周一, ..., 6=周日
                # cron: 0=周日 → python 6, 1=周一 → python 0, ...
                python_dow = (cron_dow - 1) % 7
                if now.weekday() != python_dow:
                    return False
            return True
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
        self._config = config
        self._cron_config = config.get("cron_tasks", {})

    def register_hooks(self) -> None:
        """注册 M3 事件触发 hook。"""
        hooks_config = self._config.get("hooks") or {}

        # 初始化 mtime 基线
        self._init_registry_mtime()
        self._init_matrix_mtimes()

        # Hook 1: registry_change
        rc_cfg = hooks_config.get("registry_change", {})
        if rc_cfg.get("enabled", True):
            self.hook_registry.register(
                name="registry_change",
                check=self._check_registry_change,
                action=self._action_registry_change,
                cooldown=rc_cfg.get("cooldown", 120),
                description="StateIndex mtime 变化 → 自动初始化新因子 cache",
            )

        # Hook 2: matrix_cascade
        mc_cfg = hooks_config.get("matrix_cascade", {})
        if mc_cfg.get("enabled", True):
            self.hook_registry.register(
                name="matrix_cascade",
                check=self._check_matrix_cascade,
                action=self._action_matrix_cascade,
                cooldown=mc_cfg.get("cooldown", 600),
                description="matrix parquet 更新 → 级联触发依赖因子增量",
            )

        logger.info(
            "hook 注册完成: %d 个已激活",
            len(self.hook_registry.list_hooks()),
        )

    # ── Hook: registry_change ────────────────────────────────────────────

    def _init_registry_mtime(self) -> None:
        self._factor_registry_mtime: float = 0
        db_path = PROJECT_ROOT / ".data" / "state_index.sqlite"
        if db_path.exists():
            self._factor_registry_mtime = db_path.stat().st_mtime

    def _check_registry_change(self) -> bool:
        db_path = PROJECT_ROOT / ".data" / "state_index.sqlite"
        if not db_path.exists():
            return False
        current_mtime = db_path.stat().st_mtime
        if current_mtime > self._factor_registry_mtime:
            self._factor_registry_mtime = current_mtime
            return True
        return False

    async def _action_registry_change(self) -> None:
        """找到新注册但无 cache 的因子, 触发初始化。"""
        try:
            from agent.gateway.tasks._increment_base import load_registry, run_incremental
            reg = load_registry("factor")
            items = reg.get("factors", []) or []
            inited = []
            for entry in items:
                if not entry.get("incremental_ready"):
                    continue
                cache_dir = PROJECT_ROOT / entry.get("cache_dir", "").lstrip("./")
                nav = cache_dir / "nav.parquet"
                if not nav.exists():
                    logger.info("registry_change: 新因子无 cache, 跑初始化: %s", entry.get("name"))
                    run_incremental("factor", entry)
                    inited.append(entry.get("name"))
            if inited:
                await self.notifier.send(
                    f"registry_change: 初始化 {len(inited)} 个新因子 ({', '.join(inited[:5])})",
                    level="info",
                    context={"hook": "registry_change", "factors": inited},
                )
        except Exception as e:
            logger.error("registry_change action 失败: %s", e, exc_info=True)

    # ── Hook: matrix_cascade ─────────────────────────────────────────────

    def _init_matrix_mtimes(self) -> None:
        self._matrix_mtimes: dict[str, float] = {}
        matrix_dir = PROJECT_ROOT / ".data" / "matrix"
        if matrix_dir.exists():
            for f in matrix_dir.glob("*.parquet"):
                self._matrix_mtimes[f.name] = f.stat().st_mtime

    def _check_matrix_cascade(self) -> bool:
        matrix_dir = PROJECT_ROOT / ".data" / "matrix"
        if not matrix_dir.exists():
            return False
        changed = False
        for f in matrix_dir.glob("*.parquet"):
            mtime = f.stat().st_mtime
            prev = self._matrix_mtimes.get(f.name, 0)
            if mtime > prev:
                if prev > 0:
                    changed = True
                self._matrix_mtimes[f.name] = mtime
        return changed

    async def _action_matrix_cascade(self) -> None:
        """找出依赖变更 matrix 的因子, 触发增量。"""
        try:
            from agent.gateway.tasks._increment_base import load_registry, run_incremental
            reg = load_registry("factor")
            items = reg.get("factors", []) or []

            # 哪些 matrix 最近变更 (2 倍检查间隔内)
            matrix_dir = PROJECT_ROOT / ".data" / "matrix"
            now = time.time()
            changed_matrices: set[str] = set()
            for f in matrix_dir.glob("*.parquet"):
                if now - f.stat().st_mtime < self._hook_interval * 2:
                    changed_matrices.add(f.stem)

            if not changed_matrices:
                return

            to_run: list[dict] = []
            for entry in items:
                if not entry.get("incremental_ready"):
                    continue
                deps = entry.get("matrix_inputs", []) or []
                for dep in deps:
                    field = dep.get("field", "")
                    if field in changed_matrices:
                        to_run.append(entry)
                        break

            if to_run:
                names = [e.get("name") for e in to_run]
                logger.info("matrix_cascade: %d 个因子需增量 (matrices: %s)", len(to_run), changed_matrices)
                for entry in to_run:
                    run_incremental("factor", entry)
                await self.notifier.send(
                    f"matrix 更新级联: 触发 {len(to_run)} 个因子增量 ({', '.join(names[:5])})",
                    level="info",
                    context={"hook": "matrix_cascade", "factors": names},
                )
        except Exception as e:
            logger.error("matrix_cascade action 失败: %s", e, exc_info=True)

    def register_cron_tasks(self) -> None:
        """注册 cron 定时任务. M2 默认四类:

        1. factor_increment — 21:00 因子增量跑批 (扫 StateIndex)
        2. strategy_increment — 21:30 策略增量跑批 (扫 StateIndex, 在 factor 之后)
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
                description="因子标准包增量跑批 (扫 StateIndex)",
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
                description="策略标准包增量跑批 (扫 StateIndex)",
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

        # 5. ai_factor_ic_track: AI因子IC跟踪报告自动更新 (周日 20:00)
        aic_config = self._cron_config.get("ai_factor_ic_track", {})
        if aic_config.get("enabled", True):
            self._cron_tasks.append(CronTaskDef(
                name="ai_factor_ic_track",
                schedule=aic_config.get("schedule", "0 20 * * 0"),
                command=[
                    venv_python, "-m", "agent.gateway.tasks.ai_factor_ic_track",
                ],
                description="AI因子IC跟踪报告自动更新 (gangtise-kb + gangtise-file → HTML)",
                notify_on_red=aic_config.get("notify_on_red", True),
            ))
            logger.info("已注册 cron 任务: ai_factor_ic_track (%s)", aic_config.get("schedule", "0 20 * * 0"))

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
        """读取 CC stop 标记文件, 清理对应状态。"""
        state_dir = Path(__file__).resolve().parent / "cc_hooks" / ".state"
        if not state_dir.exists():
            return

        # 处理 stopped_*.json 标记
        for marker in list(state_dir.glob("stopped_*.json")):
            try:
                data = json.loads(marker.read_text(encoding="utf-8"))
                pid_state = state_dir / f"pid_{data.get('cc_pid', 0)}.json"
                pid_state.unlink(missing_ok=True)
                marker.unlink(missing_ok=True)
                logger.debug("已清理 stop 标记: cc_pid=%s", data.get("cc_pid"))
            except Exception as e:
                logger.warning("处理 stop 标记失败: %s: %s", marker.name, e)
                marker.unlink(missing_ok=True)

        # 清理无主 pid_*.json (进程已不存在 + 超 1 小时)
        self._cleanup_stale_state(state_dir)

    @staticmethod
    def _cleanup_stale_state(state_dir: Path, max_age_hours: int = 1) -> None:
        """移除进程已不存在的旧状态文件。"""
        now = time.time()
        for f in state_dir.glob("pid_*.json"):
            try:
                pid = int(f.stem.split("_")[1])
                os.kill(pid, 0)
            except (ValueError, ProcessLookupError, PermissionError):
                age_hours = (now - f.stat().st_mtime) / 3600
                if age_hours > max_age_hours:
                    f.unlink(missing_ok=True)
                    logger.debug("已清理过期状态文件: %s", f.name)
            except OSError:
                pass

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
        """执行一次健康检查 — 优先 cc_hooks 状态, 可选 pty_manager。"""
        # M3: 从 cc_hooks 状态文件获取 CC 会话信息
        cc_state = self.health_checker.check_cc_state()
        if cc_state["waiting"] > 0:
            logger.debug("健康检查: %d 个 CC 会话等待用户输入", cc_state["waiting"])

        # M3+: pty_manager 就绪后也检查终端活跃度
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
