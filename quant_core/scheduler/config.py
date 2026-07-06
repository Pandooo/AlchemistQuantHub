"""config — config/schedule.yaml 加载 (example 兜底, 与 settings 同套覆盖语义)。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Line:
    """一条调度线: window="HH:MM-HH:MM" 窗口内水位轮询, 或 at="HH:MM" 定点触发。"""

    name: str
    window: str | None = None      # "16:00-18:30"
    at: str | None = None          # "08:00" (定点, 与 window 互斥)
    mode: str = "sweep"            # sweep=全图水位扫描 (v1 唯一模式; manifest 模式 M3 接入)
    factor: bool = True            # 本线是否跑 Wave2 (factor score 增量)
    backtest: bool = False         # 本线是否跑 Wave3 (每日增量回测, 一般只开兜底线)

    def window_tuple(self) -> tuple[str, str] | None:
        if not self.window:
            return None
        start, _, end = self.window.partition("-")
        return start.strip(), end.strip()


@dataclass
class SchedulerConfig:
    poll_seconds: int = 300
    patience_minutes: int = 20
    workers_matrix: int = 8
    workers_factor: int = 8
    task_timeout: int = 3600           # 单 matrix 任务超时 (秒)
    wave_timeout: int = 4 * 3600       # factor / backtest 整 wave 超时 (秒)
    lines: list[Line] = field(default_factory=list)
    python: str = ".venv/bin/python3"

    def line(self, name: str) -> Line | None:
        return next((ln for ln in self.lines if ln.name == name), None)


def load_config(root: Path | None = None) -> SchedulerConfig:
    root = root or PROJECT_ROOT
    merged: dict = {}
    for fname in ("schedule.example.yaml", "schedule.yaml"):
        p = root / "config" / fname
        if not p.exists():
            continue
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        section = data.get("scheduler") or {}
        for key, value in section.items():
            merged[key] = value  # 顶层键整体覆盖 (lines 不做深合并, 后者全量替换)
    lines = [Line(**item) for item in (merged.pop("lines", None) or [])]
    known = {k: v for k, v in merged.items() if k in SchedulerConfig.__dataclass_fields__}
    return SchedulerConfig(lines=lines, **known)
