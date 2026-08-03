from __future__ import annotations

from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.formal_corpus import (
    FormalSample,
)
from factor.panyue.agent_market_research_training.exploration.formal_replay import (
    DeterministicReplaySelector,
    ReplayShortageError,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class HashEmbedder:
    model_id = "fixture"

    def encode(self, cfg, texts):
        del cfg
        rows = []
        for text in texts:
            raw = sha256(str(text).encode()).digest()[:8]
            vector = np.asarray([value + 1.0 for value in raw], dtype=np.float64)
            rows.append(vector / np.linalg.norm(vector))
        return np.asarray(rows)


def _pack(label: str) -> dict:
    return {
        "sections": {
            "reference_data_and_evidence": {
                "evidence_items": [
                    {"evidence_id": f"e-{label}", "surface_text": f"证据 {label}"}
                ]
            },
            "core_conflicts": {"conflict_cards": []},
            "causal_logic_and_problem_solving": {
                "causal_edges": [],
                "complete_chains": [],
            },
            "conclusions_and_market_mapping": {"conclusions": []},
            "current_state_provenance_and_handoff": {
                "current_dominant_view": label
            },
        }
    }


def _sample(index: int) -> FormalSample:
    return FormalSample(
        document_id=f"doc:{index}",
        publish_ts=f"2020-01-{index + 1:02d} 12:00:00",
        primary_topic_code=f"TOPIC_{index % 3}",
        secondary_topic_code=None,
        split="train",
        feature_pack=_pack(str(index)),
    )


def test_replay_selection_is_deterministic_and_uses_exactly_four() -> None:
    cfg = load_project_config(CONFIG)
    selector = DeterministicReplaySelector(cfg, embedder=HashEmbedder())
    samples = [_sample(index) for index in range(8)]

    first = selector.select(
        cfg,
        samples=samples,
        batch_id="2020-01",
        master_seed=42,
    )
    second = selector.select(
        cfg,
        samples=list(reversed(samples)),
        batch_id="2020-01",
        master_seed=42,
    )

    assert len(first.selected) == 4
    assert first.selection_hash == second.selection_hash
    assert [item.document_id for item in first.selected] == [
        item.document_id for item in second.selected
    ]


def test_replay_selection_reports_shortage_without_sampling_with_replacement() -> None:
    cfg = load_project_config(CONFIG)
    selector = DeterministicReplaySelector(cfg, embedder=HashEmbedder())

    with pytest.raises(ReplayShortageError) as error:
        selector.select(
            cfg,
            samples=[_sample(index) for index in range(3)],
            batch_id="2020-01",
            master_seed=42,
        )

    assert error.value.required == 4
    assert error.value.available == 3
