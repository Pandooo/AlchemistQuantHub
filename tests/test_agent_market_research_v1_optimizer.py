from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from factor.panyue.agent_market_research_training.exploration.backward import (
    NodeGradientSummary,
)
from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.initializer import (
    PromptInitializer,
    PrototypeRecord,
)
from factor.panyue.agent_market_research_training.exploration.optimizer import (
    CheckpointAcceptanceGate,
    EvaluationRecord,
    PromptOptimizer,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class FakeSolRuntime:
    def invoke(self, cfg, request, *, system_prompt_path, output_schema_path):
        node_id = request["input"]["node_id"]
        payload = {
            "schema_version": "prompt_patch.v1",
            "node_id": node_id,
            "operation": "append_learned_rule",
            "rule": "先核对证据口径，再区分事实与作者判断。",
            "rationale": "减少无依据结论并提高可追溯性。",
            "gradient_ids": request["input"]["gradient_ids"],
        }
        return SimpleNamespace(payload=payload)


def _records(prefix):
    rows = []
    for index in range(16):
        vector = [0.0] * 8
        vector[index % 8] = 1.0
        vector[(index + 1) % 8] = 0.1
        rows.append(
            PrototypeRecord(
                document_id=f"{prefix}:{index}",
                representation_text=f"{prefix}:{index}",
                vector=tuple(vector),
            )
        )
    return rows


def _state(cfg):
    return PromptInitializer(cfg).initialize(
        cfg,
        dataset_hash="a" * 64,
        topic_registry_version="b" * 64,
        embedding_model="fixture_hash_embedding.v1",
        layer_1_records=_records("input"),
        layer_2_records=_records("target"),
        fixture_mode=True,
    )


def _summary():
    return NodeGradientSummary(
        node_id="layer2_node01",
        loss_types=("missing_evidence",),
        positive_examples=tuple(),
        negative_examples=tuple(),
        missing_patterns=("证据模式",),
        redundant_with_nodes=tuple(),
        desired_behavior_deltas=("提高证据召回。",),
        source_report_ids=("target:private",),
        confidence=1.0,
        gradient_ids=("gradient:abc",),
    )


def test_optimizer_proposes_one_generic_atomic_rule_and_applies_it() -> None:
    cfg = load_project_config(CONFIG)
    state = _state(cfg)
    optimizer = PromptOptimizer(cfg, runtime=FakeSolRuntime())
    patches = optimizer.step(cfg, state=state, gradients=[_summary()])
    updated = optimizer.apply(cfg, state=state, patch=patches[0])

    assert len(patches) == 1
    assert updated.require_node("layer2_node01").learned_rules == (
        "先核对证据口径，再区分事实与作者判断。",
    )
    assert state.require_node("layer2_node01").learned_rules == tuple()


def test_checkpoint_acceptance_uses_paired_bootstrap_and_component_gates() -> None:
    cfg = load_project_config(CONFIG)
    old = [
        EvaluationRecord(0.5, 0.5, 0.2, 1.2, False)
        for _ in range(6)
    ]
    new = [
        EvaluationRecord(0.4, 0.4, 0.1, 0.9, False)
        for _ in range(6)
    ]
    result = CheckpointAcceptanceGate(cfg).evaluate(
        cfg,
        old=old,
        new=new,
        bootstrap_seed=123,
        hard_gates={
            "schema": True,
            "pit": True,
            "citation": True,
            "memorization": True,
        },
    )

    assert result.verdict == "ACCEPTED"
    assert result.ci_upper < 0
    assert all(value < 0 for value in result.component_mean_delta.values())


def test_checkpoint_acceptance_treats_zero_delta_as_inconclusive() -> None:
    cfg = load_project_config(CONFIG)
    records = [
        EvaluationRecord(0.5, 0.5, 0.2, 1.2, False)
        for _ in range(6)
    ]
    result = CheckpointAcceptanceGate(cfg).evaluate(
        cfg,
        old=records,
        new=records,
        bootstrap_seed=123,
        hard_gates={
            "schema": True,
            "pit": True,
            "citation": True,
            "memorization": True,
        },
    )

    assert result.verdict == "INCONCLUSIVE"
    assert result.mean_delta_total == 0.0
