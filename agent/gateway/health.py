"""健康检查 -- 监控 PTY 终端活跃度。

第二层监控 (兜底保障), 与 CC Hooks (第一层, 精确事件) 互补。
定期轮询所有活跃 PTY 终端, 检测暂停和异常。
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# CC Hooks 状态文件目录 (on_ask_user.py 写入)
_HOOKS_STATE_DIR = Path(__file__).resolve().parent / "cc_hooks" / ".state"


class HealthChecker:
    """PTY 终端健康检查器。"""

    def __init__(
        self,
        pause_threshold: int = 600,
        notifier: Any = None,
    ):
        self.pause_threshold = pause_threshold  # 秒
        self.notifier = notifier
        # terminal_id -> 最后活跃时间戳
        self._last_activity: dict[str, float] = {}
        # terminal_id -> 已发送的警告级别 (避免重复通知)
        self._alerted: dict[str, str] = {}

    def update_activity(self, terminal_id: str) -> None:
        """记录终端活跃 (有新输出)。"""
        self._last_activity[terminal_id] = time.time()
        # 恢复活跃后清除警告状态
        if terminal_id in self._alerted:
            del self._alerted[terminal_id]

    def remove_terminal(self, terminal_id: str) -> None:
        """终端关闭时清理。"""
        self._last_activity.pop(terminal_id, None)
        self._alerted.pop(terminal_id, None)

    async def check_all(self, pty_sessions: list[dict]) -> list[dict]:
        """检查所有活跃终端, 返回异常列表。

        Args:
            pty_sessions: PtyManager.list_sessions() 的返回值

        Returns:
            异常终端列表 [{terminal_id, state, idle_seconds, alert_level, message}]
        """
        now = time.time()
        alerts: list[dict] = []

        for session in pty_sessions:
            tid = session["terminal_id"]
            state = session["state"]

            if state == "exited":
                # 进程已退出
                if self._alerted.get(tid) != "exited":
                    self._alerted[tid] = "exited"
                    alert = {
                        "terminal_id": tid,
                        "state": state,
                        "idle_seconds": 0,
                        "alert_level": "error",
                        "message": f"终端进程已退出: {session.get('command', '')[:60]}",
                    }
                    alerts.append(alert)
                    if self.notifier:
                        ctx = self._get_hook_context(tid)
                        await self.notifier.send(alert["message"], "error", context=ctx)
                continue

            if state != "running":
                continue

            # 检查空闲时间
            last = self._last_activity.get(tid, now)
            idle = now - last

            if idle > self.pause_threshold:
                if self._alerted.get(tid) == "paused":
                    continue  # 已通知, 不重复

                self._alerted[tid] = "paused"
                ctx = self._get_hook_context(tid)
                is_ask = ctx.get("waiting_for_user", False)
                if is_ask:
                    msg = f"终端等待用户输入已 {int(idle // 60)} 分钟: {session.get('command', '')[:60]}"
                else:
                    msg = f"终端暂停已 {int(idle // 60)} 分钟 (无输出): {session.get('command', '')[:60]}"

                alert = {
                    "terminal_id": tid,
                    "state": "paused",
                    "idle_seconds": int(idle),
                    "alert_level": "warning",
                    "message": msg,
                    "waiting_for_user": is_ask,
                }
                alerts.append(alert)
                if self.notifier:
                    await self.notifier.send(msg, "warning", context={"terminal_id": tid, **ctx})

        return alerts

    def get_terminal_health(self, terminal_id: str) -> dict:
        """获取单个终端的健康状态。"""
        now = time.time()
        last = self._last_activity.get(terminal_id, now)
        idle = now - last
        if idle > self.pause_threshold:
            status = "paused"
        elif idle > self.pause_threshold * 0.5:
            status = "warning"
        else:
            status = "healthy"

        return {
            "terminal_id": terminal_id,
            "status": status,
            "idle_seconds": int(idle),
            "last_activity": last,
        }

    def get_all_health(self) -> dict[str, dict]:
        """获取所有已知终端的健康状态。"""
        return {tid: self.get_terminal_health(tid) for tid in self._last_activity}

    def check_cc_state(self) -> dict:
        """读取 cc_hooks/.state/ 获取 CC 会话状态汇总 (独立于 pty_manager)。"""
        if not _HOOKS_STATE_DIR.exists():
            return {"sessions": [], "waiting": 0, "stopped": 0}

        sessions: list[dict] = []
        waiting = 0
        stopped = 0

        for f in _HOOKS_STATE_DIR.glob("pid_*.json"):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                sessions.append(data)
                if data.get("waiting_for_user"):
                    waiting += 1
            except Exception:
                continue

        for _ in _HOOKS_STATE_DIR.glob("stopped_*.json"):
            stopped += 1

        return {"sessions": sessions, "waiting": waiting, "stopped": stopped}

    def _get_hook_context(self, terminal_id: str) -> dict:
        """读取 CC Hooks 状态文件, 判断是否在等待用户输入。"""
        if not _HOOKS_STATE_DIR.exists():
            return {}
        # 扫描所有 pid_*.json, 找最近的 waiting_for_user 上下文
        waiting_contexts: list[dict] = []
        for f in _HOOKS_STATE_DIR.glob("pid_*.json"):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                if data.get("waiting_for_user"):
                    waiting_contexts.append(data)
            except Exception:
                continue
        if waiting_contexts:
            return max(waiting_contexts, key=lambda c: c.get("updated_at", ""))
        return {}
