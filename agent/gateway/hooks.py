"""事件触发注册表。

Gateway 主循环每 60 秒检查 hook 条件, 满足时触发对应 action。
cooldown 机制避免重复触发。

已注册 hook: (当前均为占位, 待后续迭代落地)
  - (无)

设计中 hook (优先级从高到低):
  1. registry_change   — registry.yaml mtime 变化 → 自动 init_factor (新标准化因子立即初始化 cache)
  2. matrix_cascade    — matrix parquet 落地 → 级联触发依赖该 matrix 的所有 factor 增量
  3. cache_migrate     — settings.yaml paths.cache.factor 变更 → 自动迁移已有 cache 到新路径
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)


@dataclass
class HookDef:
    """Hook 定义。"""
    name: str
    check: Callable[[], bool]       # 条件检查函数 (同步)
    action: Callable[[], Any]       # 触发的动作 (async)
    cooldown: int = 300             # 冷却时间 (秒)
    description: str = ""
    _last_triggered: float = field(default=0, repr=False)


class HookRegistry:
    """事件触发注册表。"""

    def __init__(self):
        self._hooks: dict[str, HookDef] = {}
        self._paused_hooks: set[str] = set()  # 被暂停的 hook 名称

    def register(
        self,
        name: str,
        check: Callable[[], bool],
        action: Callable[[], Any],
        cooldown: int = 300,
        description: str = "",
    ) -> None:
        """注册一个 hook。"""
        self._hooks[name] = HookDef(
            name=name,
            check=check,
            action=action,
            cooldown=cooldown,
            description=description,
        )
        logger.info("注册 hook: %s (cooldown=%ds)", name, cooldown)

    async def check_and_trigger(self) -> list[str]:
        """检查所有 hook 条件, 触发满足条件的 action。返回触发的 hook 名称列表。"""
        now = time.time()
        triggered: list[str] = []

        for name, hook in self._hooks.items():
            # 暂停检查
            if name in self._paused_hooks:
                continue
            # cooldown 检查
            if now - hook._last_triggered < hook.cooldown:
                continue

            # 条件检查 (同步, 在 executor 中运行避免阻塞)
            try:
                loop = asyncio.get_event_loop()
                condition_met = await loop.run_in_executor(None, hook.check)
            except Exception as e:
                logger.error("Hook %s 条件检查失败: %s", name, e)
                continue

            if not condition_met:
                continue

            # 触发 action
            logger.info("Hook 触发: %s", name)
            hook._last_triggered = now
            try:
                result = hook.action()
                if asyncio.iscoroutine(result):
                    await result
                triggered.append(name)
            except Exception as e:
                logger.error("Hook %s action 执行失败: %s", name, e)

        return triggered

    def pause(self, name: str) -> None:
        self._paused_hooks.add(name)
        logger.info("Hook 已暂停: %s", name)

    def resume(self, name: str) -> None:
        self._paused_hooks.discard(name)
        logger.info("Hook 已恢复: %s", name)

    def pause_all(self) -> None:
        self._paused_hooks = set(self._hooks.keys())
        logger.info("所有 hook 已暂停")

    def resume_all(self) -> None:
        self._paused_hooks.clear()
        logger.info("所有 hook 已恢复")

    def list_hooks(self) -> list[dict]:
        """列出所有已注册的 hook。"""
        now = time.time()
        return [
            {
                "name": h.name,
                "description": h.description,
                "cooldown": h.cooldown,
                "last_triggered": h._last_triggered,
                "cooldown_remaining": max(0, int(h.cooldown - (now - h._last_triggered))),
            }
            for h in self._hooks.values()
        ]
