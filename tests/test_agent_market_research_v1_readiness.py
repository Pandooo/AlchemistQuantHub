from __future__ import annotations

import subprocess
from pathlib import Path

import pandas as pd

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.readiness import (
    ReadinessGate,
    _topic_columns_match,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class EmptyAdapter:
    def __init__(self, root: Path):
        self.matrix_root = root

    def get_matrix(self, name, **kwargs):
        raise FileNotFoundError(name)


def test_readiness_fails_closed_and_persists_blocker_report(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)

    def version(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, "1.1.9\n", "")

    gate = ReadinessGate(
        cfg,
        adapter=EmptyAdapter(tmp_path / "matrix"),
        staging_root=tmp_path / "staging",
        dataset_registry_root=tmp_path / "registry",
        qoder_version_command=version,
        output_root=tmp_path / "readiness",
    )
    report = gate.evaluate(cfg)

    assert not report.formal_ready
    assert any(check.check_id == "matrix.title" for check in report.blockers)
    assert not any(check.check_id == "matrix.news" for check in report.checks)
    assert any(check.check_id == "model.embedding" for check in report.blockers)
    assert (tmp_path / "readiness/readiness.json").is_file()


def test_topic_registry_order_does_not_override_matrix_column_axis() -> None:
    registry_codes = ("TOPIC_B", "TOPIC_A", "UNKNOWN")
    matrix_columns = ["TOPIC_A", "TOPIC_B", "UNKNOWN"]
    frames = {
        channel: pd.DataFrame(columns=matrix_columns)
        for channel in ("title", "body", "summary", "reference")
    }

    assert _topic_columns_match(
        registry_codes,
        frames,
        expected_matrix_count=4,
    )

    frames["reference"] = pd.DataFrame(
        columns=["TOPIC_A", "TOPIC_C", "UNKNOWN"]
    )
    assert not _topic_columns_match(
        registry_codes,
        frames,
        expected_matrix_count=4,
    )
