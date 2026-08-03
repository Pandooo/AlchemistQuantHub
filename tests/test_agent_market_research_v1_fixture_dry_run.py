from __future__ import annotations

from pathlib import Path

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.fixture_dry_run import (
    FixtureDryRun,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def test_fixture_dry_run_wires_full_pre_news_training_chain(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    manifest = FixtureDryRun(
        cfg,
        root=tmp_path / "fixture",
    ).run(cfg)

    assert manifest["passed"]
    assert not manifest["formal_data_consumed"]
    assert not manifest["external_model_invoked"]
    assert manifest["target_and_same_time_hidden"]
    assert manifest["network"]["layer_1_count"] == 8
    assert manifest["network"]["layer_2_count"] == 8
    assert manifest["network"]["alpha_head_count"] == 4
    assert manifest["optimizer"]["acceptance"]["verdict"] == "INCONCLUSIVE"
    assert manifest["optimizer"]["selected_old_checkpoint"]
    assert manifest["checkpoint"]["resume_deleted"]
    assert (tmp_path / "fixture/fixture_manifest.json").is_file()
