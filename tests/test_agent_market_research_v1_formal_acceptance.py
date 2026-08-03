from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.context_bundle import (
    ContextBundle,
)
from factor.panyue.agent_market_research_training.exploration.context_network import (
    ContextNetwork,
    NodeResult,
)
from factor.panyue.agent_market_research_training.exploration.formal_acceptance import (
    FormalAcceptanceResult,
    FormalAcceptanceRunner,
    FormalStateComparisonResult,
)
from factor.panyue.agent_market_research_training.exploration.formal_corpus import (
    FormalSample,
)
from factor.panyue.agent_market_research_training.exploration.formal_prompt_step import (
    FormalPromptStep,
)
from factor.panyue.agent_market_research_training.exploration.formal_replay import (
    ReplaySelection,
)
from factor.panyue.agent_market_research_training.exploration.formal_trace import (
    FormalNodeTrace,
)
from factor.panyue.agent_market_research_training.exploration.initializer import (
    PromptInitializer,
    PrototypeRecord,
)
from factor.panyue.agent_market_research_training.exploration.loss import (
    StrictExactAtomMatcher,
)
from factor.panyue.agent_market_research_training.exploration.optimizer import (
    CheckpointAcceptance,
    PromptPatch,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class HashStore:
    model_id = "fixture"

    def create_job(self, cfg, *, job_label, texts):
        del cfg, job_label, texts
        return SimpleNamespace(input_count=0)

    def encode(self, cfg, texts):
        del cfg
        rows = []
        for text in texts:
            raw = sha256(str(text).encode()).digest()[:8]
            vector = np.asarray([value + 1.0 for value in raw], dtype=np.float64)
            rows.append(vector / np.linalg.norm(vector))
        return np.asarray(rows)


class FakeCorpus:
    def __init__(self, dataset_hash: str) -> None:
        self.dataset_hash = dataset_hash


class FakeOptimizer:
    def apply(self, cfg, *, state, patch):
        del cfg
        return state.replace_node(state.require_node(patch.node_id).with_rule(patch.rule))


class AlwaysAcceptGate:
    def evaluate(self, cfg, *, old, new, bootstrap_seed, hard_gates):
        del cfg, bootstrap_seed, hard_gates
        assert len(old) == len(new) == 12
        return CheckpointAcceptance(
            verdict="ACCEPTED",
            mean_delta_total=-0.1,
            ci_lower=-0.2,
            ci_upper=-0.01,
            component_mean_delta={"fit": -0.1, "residual": 0.0, "orth": 0.0},
            severe_failure_rate_delta=0.0,
            hard_gates_passed=True,
            observation_count=len(old),
        )


class FakeTraceRunner:
    def __init__(self, bundle_by_id) -> None:
        self.bundle_by_id = bundle_by_id
        self.calls = 0

    def run(self, cfg, *, state, sample, stage, batch_id, candidate_id, repeat, **kwargs):
        del cfg, kwargs
        self.calls += 1
        parent_ids = [f"layer1_node{index:02d}" for index in range(1, 9)]
        layer_1 = tuple(
            _result(f"layer1_node{index:02d}", 1, [], sample.document_id)
            for index in range(1, 9)
        )
        layer_2 = tuple(
            _result(f"layer2_node{index:02d}", 2, parent_ids, sample.document_id)
            for index in range(1, 9)
        )
        return FormalNodeTrace(
            stage=stage,
            batch_id=batch_id,
            candidate_id=candidate_id,
            repeat=repeat,
            sample=sample,
            bundle=self.bundle_by_id[sample.document_id],
            context_hash=state.context_hash,
            layer_1=layer_1,
            layer_2=layer_2,
            trace_hash=sha256(
                f"{stage}|{candidate_id}|{sample.document_id}|{repeat}|{state.context_hash}".encode()
            ).hexdigest(),
        )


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
            "conclusions_and_market_mapping": {
                "conclusions": [
                    {
                        "conclusion_id": f"c-{label}",
                        "claim": f"目标 {label}",
                        "horizon": "中期",
                    }
                ]
            },
            "current_state_provenance_and_handoff": {
                "current_dominant_view": f"目标 {label}"
            },
        }
    }


def _sample(index: int) -> FormalSample:
    return FormalSample(
        document_id=f"doc:{index}",
        publish_ts=f"2020-01-{index + 1:02d} 12:00:00",
        primary_topic_code=f"TOPIC_{index}",
        secondary_topic_code=None,
        split="train",
        feature_pack=_pack(str(index)),
    )


def _result(node_id: str, layer: int, parents: list[str], source_id: str) -> NodeResult:
    suffix = node_id[-2:]
    payload = {
        "schema_version": "node_output.v1",
        "node_id": node_id,
        "layer_id": layer,
        "parent_node_ids": parents,
        "evidence": [
            {
                "atom_id": f"e-{suffix}",
                "claim": f"证据视角 {suffix}",
                "source_document_ids": [source_id],
                "confidence": 0.8,
            }
        ],
        "conflicts": [],
        "causal_edges": [],
        "causal_chains": [],
        "conclusions": [
            {
                "atom_id": f"c-{suffix}",
                "claim": f"结论视角 {suffix}",
                "horizon": "中期",
                "source_document_ids": [source_id],
                "confidence": 0.8,
            }
        ],
        "unresolved_conflicts": [],
    }
    return NodeResult(
        node_id=node_id,
        layer_id=layer,
        parent_node_ids=tuple(parents),
        payload=payload,
        payload_hash=sha256(str(payload).encode()).hexdigest(),
        invocation=SimpleNamespace(),
    )


def test_single_accepted_patch_becomes_month_checkpoint_state(tmp_path) -> None:
    cfg = load_project_config(CONFIG)
    dataset_hash = "a" * 64
    state = PromptInitializer(cfg).initialize(
        cfg,
        dataset_hash=dataset_hash,
        topic_registry_version="b" * 64,
        embedding_model="fixture_hash_embedding.v1",
        layer_1_records=_records("input"),
        layer_2_records=_records("target"),
        fixture_mode=True,
    )
    patch = PromptPatch(
        schema_version="prompt_patch.v1",
        node_id="layer2_node01",
        operation="append_learned_rule",
        rule="提高证据覆盖并检查边界。",
        rationale="fixture",
        gradient_ids=("gradient:fixture",),
        invocation=SimpleNamespace(),
    )
    optimizer = FakeOptimizer()
    candidate = optimizer.apply(None, state=state, patch=patch)
    samples = tuple(_sample(index) for index in range(4))
    replay = ReplaySelection(
        schema_version="deterministic_replay_selection.v1.4",
        batch_id="2020-01",
        selected=samples,
        audit=tuple(),
        selection_hash="c" * 64,
    )
    step = FormalPromptStep(
        schema_version="formal_prompt_step.v1.4",
        batch_id="2020-01",
        context_hash_before=state.context_hash,
        gradients=tuple(),
        replay=replay,
        patches=(patch,),
        individual_candidate_states=((patch.node_id, candidate),),
        joint_candidate_state=candidate,
        step_hash="d" * 64,
    )
    bundles = {
        sample.document_id: ContextBundle(
            schema_version="context_bundle.v1",
            config_hash=cfg.config_hash,
            target_document_id=sample.document_id,
            target_asof=sample.publish_ts,
            primary_topic_code=sample.primary_topic_code,
            secondary_topic_code=None,
            generic_task="分析。",
            records=tuple(),
            bundle_hash=sha256(sample.document_id.encode()).hexdigest(),
            compiler_audit={},
        )
        for sample in samples
    }
    store = HashStore()
    runner = FormalAcceptanceRunner(
        cfg,
        network=ContextNetwork(cfg, runtime=SimpleNamespace(), embedder=store),
        corpus=FakeCorpus(dataset_hash),
        embedding_store=store,
        trace_runner=FakeTraceRunner(bundles),
        semantic_matcher=StrictExactAtomMatcher(),
        optimizer=optimizer,
        output_root=tmp_path,
    )
    runner.gate = AlwaysAcceptGate()

    result = runner.run_or_prepare_embedding(
        cfg,
        state=state,
        step=step,
        model_vintage_hash="e" * 64,
    )

    assert isinstance(result, FormalAcceptanceResult)
    assert result.verdict == "ACCEPTED"
    assert result.selected_patch_node_ids == ("layer2_node01",)
    assert result.state_after.context_hash == candidate.context_hash
    assert len(result.state_after.beta_behavior_centers) == 4


def test_historical_holdout_compares_initial_and_trained_states_without_patch(
    tmp_path,
) -> None:
    cfg = load_project_config(CONFIG)
    dataset_hash = "a" * 64
    baseline = PromptInitializer(cfg).initialize(
        cfg,
        dataset_hash=dataset_hash,
        topic_registry_version="b" * 64,
        embedding_model="fixture_hash_embedding.v1",
        layer_1_records=_records("input"),
        layer_2_records=_records("target"),
        fixture_mode=True,
    )
    trained = baseline.replace_node(
        baseline.require_node("layer2_node01").with_rule("提高证据覆盖并检查边界。")
    )
    samples = tuple(
        replace(_sample(index), split="historical_test") for index in range(4)
    )
    bundles = {
        sample.document_id: ContextBundle(
            schema_version="context_bundle.v1",
            config_hash=cfg.config_hash,
            target_document_id=sample.document_id,
            target_asof=sample.publish_ts,
            primary_topic_code=sample.primary_topic_code,
            secondary_topic_code=None,
            generic_task="分析。",
            records=tuple(),
            bundle_hash=sha256(sample.document_id.encode()).hexdigest(),
            compiler_audit={},
        )
        for sample in samples
    }
    store = HashStore()
    traces = FakeTraceRunner(bundles)
    runner = FormalAcceptanceRunner(
        cfg,
        network=ContextNetwork(cfg, runtime=SimpleNamespace(), embedder=store),
        corpus=FakeCorpus(dataset_hash),
        embedding_store=store,
        trace_runner=traces,
        semantic_matcher=StrictExactAtomMatcher(),
        optimizer=FakeOptimizer(),
        output_root=tmp_path,
    )
    runner.gate = AlwaysAcceptGate()

    result = runner.compare_states_or_prepare_embedding(
        cfg,
        baseline_state=baseline,
        candidate_state=trained,
        samples=samples,
        batch_id="annual_2021_h2",
        model_vintage_hash="e" * 64,
    )

    assert isinstance(result, FormalStateComparisonResult)
    assert result.acceptance.verdict == "ACCEPTED"
    assert result.sample_count == 4
    assert result.repeats == 3
    assert result.candidate_state.context_hash == trained.context_hash
    assert len(result.candidate_state.beta_behavior_centers) == 4
    assert traces.calls == 24
