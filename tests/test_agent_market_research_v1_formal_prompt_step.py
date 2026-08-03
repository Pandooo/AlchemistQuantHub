from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from factor.panyue.agent_market_research_training.exploration.backward import (
    GradientEvent,
)
from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.formal_corpus import (
    FormalSample,
)
from factor.panyue.agent_market_research_training.exploration.formal_prompt_step import (
    FormalAttributionOnlyStep,
    FormalPromptStep,
    FormalPromptStepRunner,
)
from factor.panyue.agent_market_research_training.exploration.formal_replay import (
    DeterministicReplaySelector,
)
from factor.panyue.agent_market_research_training.exploration.initializer import (
    PromptInitializer,
    PrototypeRecord,
)
from factor.panyue.agent_market_research_training.exploration.optimizer import (
    PromptPatch,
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


class FakeOptimizer:
    def __init__(self) -> None:
        self.step_calls = 0

    def step(self, cfg, *, state, gradients):
        del cfg, state
        self.step_calls += 1
        return tuple(
            PromptPatch(
                schema_version="prompt_patch.v1",
                node_id=summary.node_id,
                operation="append_learned_rule",
                rule="提高证据召回并检查条件边界。",
                rationale="修复可归因的缺失模式。",
                gradient_ids=summary.gradient_ids,
                invocation=SimpleNamespace(response_hash="a" * 64),
            )
            for summary in gradients
        )

    def apply(self, cfg, *, state, patch):
        del cfg
        return state.replace_node(state.require_node(patch.node_id).with_rule(patch.rule))


def _records(prefix: str) -> list[PrototypeRecord]:
    result = []
    for index in range(16):
        vector = [0.0] * 8
        vector[index % 8] = 1.0
        vector[(index + 1) % 8] = 0.1
        result.append(
            PrototypeRecord(
                document_id=f"{prefix}:{index:02d}",
                representation_text=f"{prefix} {index}",
                vector=tuple(vector),
            )
        )
    return result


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


def _gradient(index: int) -> GradientEvent:
    return GradientEvent(
        gradient_id=f"gradient:{index:020d}",
        node_id="layer2_node01",
        loss_type="missing_evidence",
        positive_examples=tuple(),
        negative_examples=tuple(),
        missing_patterns=(f"模式 {index}",),
        redundant_with_nodes=tuple(),
        desired_behavior_delta="提高证据召回。",
        source_report_ids=(f"doc:{index}",),
        confidence=1.0,
    )


def _batch(state, count: int):
    evaluations = tuple(
        SimpleNamespace(sample=_sample(index), gradients=(_gradient(index),))
        for index in range(count)
    )
    return SimpleNamespace(
        stage="train",
        batch_id="2020-01",
        state=state,
        evaluations=evaluations,
        batch_hash="d" * 64,
    )


def test_prompt_step_persists_patches_and_builds_individual_and_joint_states(
    tmp_path,
) -> None:
    cfg = load_project_config(CONFIG)
    state = PromptInitializer(cfg).initialize(
        cfg,
        dataset_hash="a" * 64,
        topic_registry_version="b" * 64,
        embedding_model="fixture_hash_embedding.v1",
        layer_1_records=_records("input"),
        layer_2_records=_records("target"),
        fixture_mode=True,
    )
    optimizer = FakeOptimizer()
    runner = FormalPromptStepRunner(
        cfg,
        replay_selector=DeterministicReplaySelector(
            cfg,
            embedder=HashEmbedder(),
        ),
        optimizer=optimizer,
        output_root=tmp_path,
    )

    first = runner.prepare(
        cfg,
        state=state,
        batch=_batch(state, 4),
        model_vintage_hash="e" * 64,
    )
    assert isinstance(first, FormalPromptStep)
    assert optimizer.step_calls == 1
    assert len(first.patches) == 1
    assert first.joint_candidate_state.context_hash != state.context_hash

    second = runner.prepare(
        cfg,
        state=state,
        batch=_batch(state, 4),
        model_vintage_hash="e" * 64,
    )
    assert isinstance(second, FormalPromptStep)
    assert second.step_hash == first.step_hash
    assert optimizer.step_calls == 1


def test_prompt_step_shortage_persists_attribution_without_optimizer(tmp_path) -> None:
    cfg = load_project_config(CONFIG)
    state = PromptInitializer(cfg).initialize(
        cfg,
        dataset_hash="a" * 64,
        topic_registry_version="b" * 64,
        embedding_model="fixture_hash_embedding.v1",
        layer_1_records=_records("input"),
        layer_2_records=_records("target"),
        fixture_mode=True,
    )
    optimizer = FakeOptimizer()
    result = FormalPromptStepRunner(
        cfg,
        replay_selector=DeterministicReplaySelector(
            cfg,
            embedder=HashEmbedder(),
        ),
        optimizer=optimizer,
        output_root=tmp_path,
    ).prepare(
        cfg,
        state=state,
        batch=_batch(state, 3),
        model_vintage_hash="e" * 64,
    )

    assert isinstance(result, FormalAttributionOnlyStep)
    assert result.available == 3
    assert result.policy_status == "ATTRIBUTION_ONLY_NO_STEP"
    assert result.context_hash == state.context_hash
    assert result.gradients
    assert len(result.attribution_hash) == 64
    assert optimizer.step_calls == 0
    manifests = list(tmp_path.rglob("attribution_only.json"))
    assert len(manifests) == 1
