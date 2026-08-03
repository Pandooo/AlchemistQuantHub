from __future__ import annotations

from pathlib import Path

import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.resource_guard import (
    ResourceGuard,
    ResourceGuardError,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def test_resource_guard_accepts_capacity_and_persists_snapshot(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    guard = ResourceGuard(
        cfg,
        system_available_probe=lambda: 72.0,
        process_tree_rss_probe=lambda: 512.0,
        output_root=tmp_path / "guard",
    )

    snapshot = guard.require_capacity(
        cfg,
        stage="embedding_selection",
        estimated_stage_peak_rss_mb=6144.0,
    )

    assert snapshot.passed
    assert snapshot.projected_process_tree_rss_mb == 6656.0
    assert (
        tmp_path / "guard/resource_embedding_selection.json"
    ).is_file()


@pytest.mark.parametrize(
    ("available", "rss", "estimated", "blocker"),
    [
        (10.0, 512.0, 1024.0, "system_available_percent"),
        (72.0, 9000.0, 4096.0, "projected_process_tree_rss_mb"),
        (None, 512.0, 1024.0, "probe_unavailable"),
    ],
)
def test_resource_guard_fails_closed(
    tmp_path: Path,
    available: float | None,
    rss: float,
    estimated: float,
    blocker: str,
) -> None:
    cfg = load_project_config(CONFIG)
    guard = ResourceGuard(
        cfg,
        system_available_probe=lambda: available,
        process_tree_rss_probe=lambda: rss,
        output_root=tmp_path / "guard",
    )

    with pytest.raises(ResourceGuardError, match=blocker):
        guard.require_capacity(
            cfg,
            stage="heavy_stage",
            estimated_stage_peak_rss_mb=estimated,
        )

