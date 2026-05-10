"""RunRecord — 跨模块标准化运行记录 (P1)

任何 runner 调用必须产出一条 RunRecord, 落 .platform/run_records/<yyyy-mm>/<run_id>.json。

字段:
- run_id: 唯一 (UUID)
- runner: 调用者 (factor_pack / strategy_archive / portfolio_optimize / ...)
- version: runner 自身版本
- core_version: 当前 quant_core 版本
- inputs_hash: 输入 (数据 + 参数) 的 SHA256
- outputs_path: 产物落点 (相对事实源根)
- lineage: 上游依赖 — schema 强制 {data_sources, parent_factors, parent_strategies}
- duration_ms / status / error_message?
- caller: 触发者 (skill / cron / web / cli)
- timestamp: ISO 8601
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from quant_core.runtime.task_state import TaskState

LINEAGE_REQUIRED_KEYS = ("data_sources", "parent_factors", "parent_strategies")


def _empty_lineage() -> dict[str, list[str]]:
    return {key: [] for key in LINEAGE_REQUIRED_KEYS}


@dataclass
class RunRecord:
    runner: str
    version: str
    core_version: str
    inputs_hash: str
    outputs_path: str
    lineage: dict[str, Any] = field(default_factory=_empty_lineage)
    duration_ms: int = 0
    status: TaskState = TaskState.PENDING
    error_message: str | None = None
    caller: str = "unknown"
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat() + "Z")
    run_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self) -> None:
        # lineage 三个 key 必须存在 (可以为空 list), 缺则补
        for key in LINEAGE_REQUIRED_KEYS:
            if key not in self.lineage:
                self.lineage[key] = []

    def validate_lineage(self) -> None:
        """落地前校验: lineage 必须是 dict 且含三个 list 字段。"""
        if not isinstance(self.lineage, dict):
            raise ValueError(f"lineage 必须为 dict, 收到 {type(self.lineage).__name__}")
        for key in LINEAGE_REQUIRED_KEYS:
            if key not in self.lineage:
                raise ValueError(f"lineage 缺失 key: {key}")
            value = self.lineage[key]
            if not isinstance(value, list):
                raise ValueError(f"lineage[{key!r}] 必须为 list, 收到 {type(value).__name__}")

    def to_json(self) -> str:
        payload = asdict(self)
        payload["status"] = self.status.value
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def write(self, root: Path | str = ".platform") -> Path:
        """落地到 .platform/run_records/<yyyy-mm>/<run_id>.json"""
        self.validate_lineage()
        root = Path(root)
        sub = self.timestamp[:7]  # yyyy-mm
        out_dir = root / "run_records" / sub
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{self.run_id}.json"
        out_path.write_text(self.to_json(), encoding="utf-8")
        return out_path
