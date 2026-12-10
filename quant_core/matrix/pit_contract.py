"""复用独立原子引擎 ``agent.skills.data.matrix.scripts.pit`` 的 PIT 契约接口。"""

from __future__ import annotations

from agent.skills.data.matrix.scripts.pit import (
    PIT_INDEX,
    PITContractError,
    describe_pit,
    is_pit_index,
    to_pit,
    validate_pit_frame,
    wide_to_pit,
)

__all__ = [
    "PIT_INDEX",
    "PITContractError",
    "is_pit_index",
    "validate_pit_frame",
    "to_pit",
    "wide_to_pit",
    "describe_pit",
]
