from __future__ import annotations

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
from factor.panyue.agent_market_research_training.exploration.formal_batch import (
    FormalBatchResult,
    FormalBatchRunner,
)
from factor.panyue.agent_market_research_training.exploration.formal_corpus import (
    FormalSample,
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

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class HashStore:
    model_id = "fixture_hash"

    def create_job(self, cfg, *, job_label, texts):
        del cfg, job_label, texts
        return SimpleNamespace(input_count=0)

    def encode(self, cfg, texts):
        del cfg
        rows = []
        for text in texts:
            raw = sha256(str(text).encode("utf-8")).digest()[:8]
            vector = np.asarray([value + 1.0 for value in raw], dtype=np.float32)
            rows.append(vector / np.linalg.norm(vector))
        return np.asarray(rows, dtype=np.float32)


class CountingMatcher(StrictExactAtomMatcher):
    def __init__(self) -> None:
        self.calls = 0
        self.last_audit = tuple()

    def match(self, cfg, predicted, target):
        self.calls += 1
        return super().match(cfg, predicted, target)


class FakeCorpus:
    def __init__(self, dataset_hash: str) -> None:
        self.dataset_hash = dataset_hash


class FakeTraceRunner:
    def __init__(self, trace: FormalNodeTrace) -> None:
        self.trace = trace
        self.calls = 0

    def run(self, cfg, **kwargs):
        del cfg, kwargs
        self.calls += 1
        return self.trace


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


def _payload(node_id: str, layer_id: int, parent_ids: list[str]) -> dict:
    suffix = node_id[-2:]
    source_id = "history:source"
    return {
        "schema_version": "node_output.v1",
        "node_id": node_id,
        "layer_id": layer_id,
        "parent_node_ids": parent_ids,
        "evidence": [
            {
                "atom_id": f"e-{suffix}",
                "claim": f"证据视角 {suffix}",
                "source_document_ids": [source_id],
                "confidence": 0.8,
            }
        ],
        "conflicts": [
            {
                "atom_id": f"c-{suffix}",
                "force_a": f"力量甲 {suffix}",
                "force_b": f"力量乙 {suffix}",
                "binding_constraint": f"约束 {suffix}",
                "dominant_force": f"主导 {suffix}",
                "transmission_path": f"传导 {suffix}",
                "horizon": "中期",
                "reversal_signals": ["出现反向证据"],
                "source_document_ids": [source_id],
                "confidence": 0.8,
            }
        ],
        "causal_edges": [],
        "causal_chains": [],
        "conclusions": [
            {
                "atom_id": f"k-{suffix}",
                "claim": f"研究结论 {suffix}",
                "horizon": "中期",
                "source_document_ids": [source_id],
                "confidence": 0.8,
            }
        ],
        "unresolved_conflicts": [],
    }


def _target() -> dict:
    return {
        "sections": {
            "reference_data_and_evidence": {
                "evidence_items": [
                    {
                        "evidence_id": "target-e",
                        "surface_text": "目标证据",
                        "standardized_concept": "目标概念",
                    }
                ]
            },
            "core_conflicts": {
                "conflict_cards": [
                    {
                        "conflict_id": "target-c",
                        "force_a": "需求",
                        "force_b": "供给",
                        "binding_constraint": "库存",
                    }
                ]
            },
            "causal_logic_and_problem_solving": {
                "causal_edges": [],
                "complete_chains": [],
            },
            "conclusions_and_market_mapping": {
                "conclusions": [
                    {
                        "conclusion_id": "target-k",
                        "claim": "目标主旨",
                        "horizon": "中期",
                    }
                ]
            },
            "current_state_provenance_and_handoff": {
                "current_dominant_view": "目标主旨"
            },
        }
    }


def test_formal_batch_reuses_semantic_matches_and_keeps_prompt_hash(tmp_path) -> None:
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
    sample = FormalSample(
        document_id="mac:article:batch-fixture",
        publish_ts="2020-01-15 12:00:00",
        primary_topic_code="TOPIC_A",
        secondary_topic_code=None,
        split="train",
        feature_pack=_target(),
    )
    bundle = ContextBundle(
        schema_version="context_bundle.v1",
        config_hash=cfg.config_hash,
        target_document_id=sample.document_id,
        target_asof=sample.publish_ts,
        primary_topic_code=sample.primary_topic_code,
        secondary_topic_code=None,
        generic_task="分析。",
        records=tuple(),
        bundle_hash="c" * 64,
        compiler_audit={},
    )
    parent_ids = [node.node_id for node in state.layer_1]
    layer_1 = tuple(
        NodeResult(
            node_id=node.node_id,
            layer_id=1,
            parent_node_ids=tuple(),
            payload=_payload(node.node_id, 1, []),
            payload_hash=f"l1-{node.node_id}",
            invocation=SimpleNamespace(),
        )
        for node in state.layer_1
    )
    layer_2 = tuple(
        NodeResult(
            node_id=node.node_id,
            layer_id=2,
            parent_node_ids=tuple(parent_ids),
            payload=_payload(node.node_id, 2, parent_ids),
            payload_hash=f"l2-{node.node_id}",
            invocation=SimpleNamespace(),
        )
        for node in state.layer_2
    )
    trace = FormalNodeTrace(
        stage="train",
        batch_id="2020-01",
        candidate_id="current",
        repeat=0,
        sample=sample,
        bundle=bundle,
        context_hash=state.context_hash,
        layer_1=layer_1,
        layer_2=layer_2,
        trace_hash="d" * 64,
    )
    store = HashStore()
    matcher = CountingMatcher()
    network = ContextNetwork(cfg, runtime=SimpleNamespace(), embedder=store)
    trace_runner = FakeTraceRunner(trace)
    runner = FormalBatchRunner(
        cfg,
        network=network,
        corpus=FakeCorpus(dataset_hash),
        embedding_store=store,
        trace_runner=trace_runner,
        semantic_matcher=matcher,
        output_root=tmp_path,
    )

    first = runner.run_or_prepare_embedding(
        cfg,
        state=state,
        samples=[sample],
        stage="train",
        batch_id="2020-01",
        model_vintage_hash="e" * 64,
        allow_backward=True,
    )
    assert isinstance(first, FormalBatchResult)
    assert first.state.context_hash == state.context_hash
    assert len(first.beta_behavior_centers) == 4
    assert first.evaluations[0].gradients
    assert matcher.calls == 1

    second = runner.run_or_prepare_embedding(
        cfg,
        state=state,
        samples=[sample],
        stage="train",
        batch_id="2020-01",
        model_vintage_hash="e" * 64,
        allow_backward=True,
    )
    assert isinstance(second, FormalBatchResult)
    assert second.batch_hash == first.batch_hash
    assert matcher.calls == 1

