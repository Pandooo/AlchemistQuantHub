"""训练前重型阶段的可审计内存硬门。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import platform
import re
import subprocess
from typing import Callable

from quant_core.data.adapter.cache_writer import CacheWriter

from .config import ConfigBound, ProjectConfig


RESOURCE_GUARD_SCHEMA = "resource_guard_snapshot.v1"
RESOURCE_GUARD_CACHE_NAME = "market_research_training_v1_3_resource_guard"


class ResourceGuardError(RuntimeError):
    """内存探针不可用或阶段预算不足。"""


@dataclass(frozen=True)
class ResourceGuardSnapshot:
    schema_version: str
    config_hash: str
    stage: str
    system_available_percent: float | None
    process_tree_rss_mb: float | None
    estimated_stage_peak_rss_mb: float
    projected_process_tree_rss_mb: float | None
    min_system_available_percent: float
    max_process_tree_rss_mb: float
    passed: bool
    blockers: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


MemoryProbe = Callable[[], float | None]


class ResourceGuard(ConfigBound):
    """在启动下一个重型阶段前检查系统余量与当前进程树 RSS。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        system_available_probe: MemoryProbe | None = None,
        process_tree_rss_probe: MemoryProbe | None = None,
        output_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.system_available_probe = (
            system_available_probe or _system_available_percent
        )
        self.process_tree_rss_probe = (
            process_tree_rss_probe or _process_tree_rss_mb
        )
        self.writer = CacheWriter(
            "panyue",
            "agent",
            RESOURCE_GUARD_CACHE_NAME,
            root=output_root,
        )

    def evaluate(
        self,
        cfg: ProjectConfig,
        *,
        stage: str,
        estimated_stage_peak_rss_mb: float,
    ) -> ResourceGuardSnapshot:
        self.require_config(cfg)
        if not stage.strip():
            raise ResourceGuardError("resource guard stage 不得为空")
        if estimated_stage_peak_rss_mb < 0:
            raise ResourceGuardError("estimated_stage_peak_rss_mb 不得为负")
        enabled = bool(cfg.get("runtime.resource_guard.enabled"))
        available = self.system_available_probe()
        tree_rss = self.process_tree_rss_probe()
        min_available = float(
            cfg.get("runtime.resource_guard.min_system_available_percent")
        )
        max_tree = float(
            cfg.get("runtime.resource_guard.max_process_tree_rss_mb")
        )
        projected = (
            tree_rss + float(estimated_stage_peak_rss_mb)
            if tree_rss is not None
            else None
        )
        blockers: list[str] = []
        if not enabled:
            blockers.append("resource_guard_disabled")
        if available is None:
            blockers.append("system_available_memory_probe_unavailable")
        elif available < min_available:
            blockers.append(
                f"system_available_percent={available:.2f}<{min_available:.2f}"
            )
        if tree_rss is None:
            blockers.append("process_tree_rss_probe_unavailable")
        elif projected is not None and projected > max_tree:
            blockers.append(
                f"projected_process_tree_rss_mb={projected:.2f}>{max_tree:.2f}"
            )
        return ResourceGuardSnapshot(
            schema_version=RESOURCE_GUARD_SCHEMA,
            config_hash=cfg.config_hash,
            stage=stage,
            system_available_percent=available,
            process_tree_rss_mb=tree_rss,
            estimated_stage_peak_rss_mb=float(
                estimated_stage_peak_rss_mb
            ),
            projected_process_tree_rss_mb=projected,
            min_system_available_percent=min_available,
            max_process_tree_rss_mb=max_tree,
            passed=not blockers,
            blockers=tuple(blockers),
        )

    def require_capacity(
        self,
        cfg: ProjectConfig,
        *,
        stage: str,
        estimated_stage_peak_rss_mb: float,
    ) -> ResourceGuardSnapshot:
        snapshot = self.evaluate(
            cfg,
            stage=stage,
            estimated_stage_peak_rss_mb=estimated_stage_peak_rss_mb,
        )
        self._persist(cfg, snapshot)
        if not snapshot.passed:
            raise ResourceGuardError(
                f"阶段 {stage} 内存门失败: {list(snapshot.blockers)}"
            )
        return snapshot

    def _persist(
        self,
        cfg: ProjectConfig,
        snapshot: ResourceGuardSnapshot,
    ) -> None:
        self.require_config(cfg)
        safe_stage = re.sub(r"[^A-Za-z0-9_.-]+", "_", snapshot.stage)
        path = self.writer.root / f"resource_{safe_stage}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(
                snapshot.to_dict(),
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        tmp.replace(path)


def _system_available_percent() -> float | None:
    system = platform.system().lower()
    if system == "linux":
        try:
            fields: dict[str, int] = {}
            for line in Path("/proc/meminfo").read_text(
                encoding="utf-8"
            ).splitlines():
                key, raw = line.split(":", 1)
                fields[key] = int(raw.strip().split()[0])
            return 100.0 * fields["MemAvailable"] / fields["MemTotal"]
        except (OSError, KeyError, ValueError, ZeroDivisionError):
            return None
    if system == "darwin":
        try:
            completed = subprocess.run(
                ["memory_pressure"],
                text=True,
                capture_output=True,
                check=False,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        match = re.search(
            r"System-wide memory free percentage:\s*([0-9.]+)%",
            completed.stdout or "",
        )
        if completed.returncode == 0 and match:
            return float(match.group(1))
    return None


def _process_tree_rss_mb() -> float | None:
    try:
        completed = subprocess.run(
            ["ps", "-axo", "pid=,ppid=,rss="],
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    rows: list[tuple[int, int, int]] = []
    try:
        for line in completed.stdout.splitlines():
            pid_raw, parent_raw, rss_raw = line.split()
            rows.append((int(pid_raw), int(parent_raw), int(rss_raw)))
    except ValueError:
        return None
    root = os.getpid()
    descendants = {root}
    changed = True
    while changed:
        changed = False
        for pid, parent, _ in rows:
            if parent in descendants and pid not in descendants:
                descendants.add(pid)
                changed = True
    rss_kib = sum(rss for pid, _, rss in rows if pid in descendants)
    return rss_kib / 1024.0

