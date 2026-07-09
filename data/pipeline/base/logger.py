"""Pipeline 执行日志。

提供两种日志对象：
  1. get_logger(name)  —— 普通应用日志，基于 loguru
  2. PipelineLogger    —— Pipeline 执行日志，记录每步的状态、耗时、错误，写入结构化文件
"""

from __future__ import annotations

import sys
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator

from loguru import logger as _loguru

from data.pipeline.base.config import get_config
from data.pipeline.base.constants import TaskStatus


def _setup_loguru() -> None:
    cfg = get_config()
    log_cfg = cfg.logging
    level = log_cfg.get("level", "INFO")
    log_file = cfg.project_root / log_cfg.get("file", "logs/mymcp.log")
    rotation = log_cfg.get("rotation", "10 MB")
    retention = log_cfg.get("retention", "30 days")

    log_file.parent.mkdir(parents=True, exist_ok=True)

    _loguru.remove()
    _loguru.add(sys.stderr, level=level, colorize=True,
                format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | "
                       "<cyan>{name}</cyan> - <level>{message}</level>")
    _loguru.add(str(log_file), level=level, rotation=rotation, retention=retention,
                encoding="utf-8",
                format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name} | {message}")


_setup_loguru()


def get_logger(name: str = "mymcp"):
    """获取带有模块名 binding 的 loguru logger。"""
    return _loguru.bind(name=name)


class PipelineLogger:
    """
    记录 Pipeline 每一步的执行情况，写入 JSON Lines 格式的日志文件。

    日志路径：logs/pipeline/<source_name>.jsonl
    """

    def __init__(self, source_name: str) -> None:
        self.source_name = source_name
        self._logger = get_logger(f"pipeline.{source_name}")
        log_dir = get_config().project_root / "logs" / "pipeline"
        log_dir.mkdir(parents=True, exist_ok=True)
        self._log_file = log_dir / f"{source_name}.jsonl"

    def _write(self, record: dict[str, Any]) -> None:
        import json
        with self._log_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    @contextmanager
    def step(
        self,
        step_name: str,
        task_id: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> Generator[None, None, None]:
        task_id = task_id or str(uuid.uuid4())[:8]
        started_at = datetime.now(timezone.utc)
        self._logger.info(f"[{task_id}] step={step_name} status=running")

        record_base: dict[str, Any] = {
            "task_id": task_id,
            "source": self.source_name,
            "step": step_name,
            "started_at": started_at.isoformat(),
            **(extra or {}),
        }

        try:
            yield
            duration = round(time.time() - started_at.timestamp(), 3)
            self._logger.success(
                f"[{task_id}] step={step_name} status={TaskStatus.SUCCESS} duration={duration}s"
            )
            self._write({**record_base, "status": TaskStatus.SUCCESS, "duration_s": duration,
                         "finished_at": datetime.now(timezone.utc).isoformat()})

        except Exception as exc:
            duration = round(time.time() - started_at.timestamp(), 3)
            self._logger.error(
                f"[{task_id}] step={step_name} status={TaskStatus.FAILED} "
                f"duration={duration}s error={exc}"
            )
            self._write({**record_base, "status": TaskStatus.FAILED, "duration_s": duration,
                         "finished_at": datetime.now(timezone.utc).isoformat(),
                         "error": str(exc)})
            raise

    def tail(self, n: int = 20) -> list[dict[str, Any]]:
        """读取最近 n 条执行日志记录。"""
        import json
        if not self._log_file.exists():
            return []
        lines = self._log_file.read_text(encoding="utf-8").strip().splitlines()
        return [json.loads(line) for line in lines[-n:]]