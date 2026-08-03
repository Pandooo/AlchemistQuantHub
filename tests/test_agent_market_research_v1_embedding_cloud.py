from __future__ import annotations

from pathlib import Path

import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.embedding_cloud import (
    GpuSnapshot,
    assign_candidates,
)
from factor.panyue.agent_market_research_training.exploration.embedding_selection import (
    EmbeddingSelectionError,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _snapshot(index: int, free_mb: int) -> GpuSnapshot:
    return GpuSnapshot(
        index=index,
        uuid=f"gpu-{index}",
        name="NVIDIA RTX PRO 5000 72GB Blackwell",
        memory_total_mb=73415,
        memory_used_mb=73415 - free_mb,
        memory_free_mb=free_mb,
        driver_version="580.126.09",
    )


def test_gpu_assignment_preserves_reserve_and_allows_isolated_process_packing() -> None:
    cfg = load_project_config(CONFIG)
    assignments = assign_candidates(
        cfg,
        candidates=cfg.get("models.embedding.selection.candidates"),
        snapshots=(_snapshot(0, 34091), _snapshot(1, 14437)),
    )

    assert len(assignments) == 2
    assert {item.candidate_index for item in assignments} == {0, 1}
    assert all(
        item.projected_free_after_allocation_mb
        >= item.required_reserve_mb
        for item in assignments
    )
    assert all(item.physical_gpu_index == 0 for item in assignments)


def test_gpu_assignment_fails_closed_before_oom() -> None:
    cfg = load_project_config(CONFIG)

    with pytest.raises(EmbeddingSelectionError, match="GPU 显存门失败"):
        assign_candidates(
            cfg,
            candidates=cfg.get("models.embedding.selection.candidates"),
            snapshots=(_snapshot(0, 12000), _snapshot(1, 12000)),
        )
