from __future__ import annotations

import json
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.context_bundle import (
    ContextBundle,
    ContextRecord,
)
from factor.panyue.agent_market_research_training.exploration.context_network import (
    ContextNetwork,
    ContextNetworkError,
    validate_node_output,
)
from factor.panyue.agent_market_research_training.exploration.initializer import (
    PromptInitializer,
    PrototypeRecord,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class FixtureEmbedder:
    model_id = "fixture_hash_embedding.v1"

    def encode(self, cfg, texts):
        rows = []
        for position, text in enumerate(texts):
            vector = np.zeros(8, dtype=float)
            vector[position % 8] = 1.0
            vector[(position + len(text)) % 8] += 0.1
            rows.append(vector)
        return np.asarray(rows)


class FixtureRuntime:
    def invoke(self, cfg, request, *, system_prompt, role="workspace"):
        node_id = request["node_id"]
        layer_id = request["layer_id"]
        if layer_id == 1:
            source_id = "market_news:inherited_parent_source"
            returned_source_ids = (source_id,)
        else:
            source_id = request["parent_outputs"][0]["evidence"][0]["source_document_ids"][0]
            returned_source_ids = tuple()
        allowed = set(request["allowed_output_fields"])
        payload = {
            "schema_version": "node_output.v1",
            "node_id": node_id,
            "layer_id": layer_id,
            "parent_node_ids": request["parent_node_ids"],
            "evidence": [
                {
                    "atom_id": f"{node_id}:E1",
                    "claim": "流动性边际改善",
                    "source_document_ids": [source_id],
                    "confidence": 0.8,
                }
            ]
            if "evidence" in allowed
            else [],
            "conflicts": [
                {
                    "atom_id": f"{node_id}:K1",
                    "force_a": "流动性改善",
                    "force_b": "风险约束",
                    "binding_constraint": "融资条件",
                    "dominant_force": "流动性改善",
                    "transmission_path": "资金面到风险偏好",
                    "horizon": "短期",
                    "reversal_signals": ["融资收紧"],
                    "source_document_ids": [source_id],
                    "confidence": 0.7,
                }
            ]
            if "conflicts" in allowed
            else [],
            "causal_edges": [
                {
                    "atom_id": f"{node_id}:CE1",
                    "source_node": "流动性",
                    "relation": "改善",
                    "target_node": "风险偏好",
                    "conditions": ["融资稳定"],
                    "failure_conditions": ["融资收紧"],
                    "source_document_ids": [source_id],
                    "confidence": 0.7,
                }
            ]
            if "causal_edges" in allowed
            else [],
            "causal_chains": [
                {
                    "atom_id": f"{node_id}:CC1",
                    "chain": "流动性 → 风险偏好 → 估值",
                    "conditions": ["融资稳定"],
                    "failure_conditions": ["融资收紧"],
                    "source_document_ids": [source_id],
                    "confidence": 0.7,
                }
            ]
            if "causal_chains" in allowed
            else [],
            "conclusions": [
                {
                    "atom_id": f"{node_id}:C1",
                    "claim": "风险偏好可能修复",
                    "horizon": "短期",
                    "source_document_ids": [source_id],
                    "confidence": 0.7,
                }
            ]
            if "conclusions" in allowed
            else [],
            "unresolved_conflicts": [],
        }
        return SimpleNamespace(
            payload=payload,
            envelope={"result": json.dumps(payload)},
            model="DeepSeek-V4-Flash",
            returned_source_document_ids=returned_source_ids,
        )


class FailIfInvokedRuntime:
    def invoke(self, *_args, **_kwargs):
        raise AssertionError("完整 node resume 不得再次调用 runtime")


class OneNodeFailureRuntime(FixtureRuntime):
    def invoke(self, cfg, request, *, system_prompt, role="workspace"):
        if request["node_id"] == "layer1_node08":
            raise RuntimeError("fixture provider failure")
        return super().invoke(
            cfg,
            request,
            system_prompt=system_prompt,
            role=role,
        )


class EightWayBarrierRuntime(FixtureRuntime):
    def __init__(self) -> None:
        self._barriers = {
            1: threading.Barrier(8),
            2: threading.Barrier(8),
        }
        self._lock = threading.Lock()
        self.calls_by_layer: dict[int, list[str]] = {1: [], 2: []}
        self.parent_counts_by_layer: dict[int, list[int]] = {1: [], 2: []}

    def invoke(self, cfg, request, *, system_prompt, role="workspace"):
        layer_id = int(request["layer_id"])
        with self._lock:
            self.calls_by_layer[layer_id].append(str(request["node_id"]))
            self.parent_counts_by_layer[layer_id].append(
                len(request["parent_node_ids"])
            )
        self._barriers[layer_id].wait(timeout=5)
        return super().invoke(
            cfg,
            request,
            system_prompt=system_prompt,
            role=role,
        )


class RecordingBatchEmbedder(FixtureEmbedder):
    def __init__(self) -> None:
        self.batch_sizes: list[int] = []

    def encode(self, cfg, texts):
        self.batch_sizes.append(len(texts))
        return super().encode(cfg, texts)


def _records(prefix: str):
    rows = []
    for index in range(16):
        vector = [0.0] * 8
        vector[index % 8] = 1.0
        vector[(index + 1) % 8] = 0.2
        rows.append(
            PrototypeRecord(
                document_id=f"{prefix}:{index}",
                representation_text=f"{prefix} {index}",
                vector=tuple(vector),
            )
        )
    return rows


def test_fixed_2x8_forward_maps_layer2_nodes_to_alpha_beta_heads() -> None:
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
    record = ContextRecord(
        channel="body",
        ann_date="2021-06-29T09:00:00",
        biz_date="2021-06-29T09:00:00",
        document_id="history:1",
        topic_code="TOPIC_A",
        text="流动性边际改善。",
        content_hash="c" * 64,
    )
    bundle = ContextBundle(
        schema_version="context_bundle.v1",
        config_hash=cfg.config_hash,
        target_document_id="target:1",
        target_asof="2021-06-30T09:00:00",
        primary_topic_code="TOPIC_A",
        secondary_topic_code=None,
        generic_task="分析市场。",
        records=(record,),
        bundle_hash="d" * 64,
    )
    trace = ContextNetwork(
        cfg,
        runtime=FixtureRuntime(),
        embedder=FixtureEmbedder(),
    ).forward(cfg, bundle=bundle, state=state)

    assert len(trace.layer_1) == 8
    assert len(trace.layer_2) == 8
    assert len(trace.report_plan.alpha_heads) == 4
    assert trace.report_plan.beta_head_ids == ("H01", "H02", "H03", "H04")
    dense_nodes = tuple(f"layer2_node{index:02d}" for index in range(1, 9))
    assert trace.report_plan.head_membership == tuple(
        (f"H{index:02d}", dense_nodes) for index in range(1, 5)
    )
    assert all(
        set(head["node_weights"]) == set(dense_nodes)
        and sum(head["node_weights"].values()) == pytest.approx(1.0)
        for head in trace.report_plan.alpha_heads
    )
    assert trace.report_plan.beta_head_node_ids == tuple(f"layer2_node{index:02d}" for index in range(1, 9))
    assert len(trace.report_plan.aggregate_embedding) == 8
    assert len(trace.report_plan.evidence) == 1
    assert trace.report_plan.evidence[0]["contributing_node_ids"] == [
        node.node_id for node in state.layer_2 if "evidence" in node.allowed_output_fields
    ]

    resumed_layer_1, resumed_layer_2 = ContextNetwork(
        cfg,
        runtime=FailIfInvokedRuntime(),
        embedder=FixtureEmbedder(),
    ).run_nodes(
        cfg,
        bundle=bundle,
        state=state,
        precomputed_layer_1=trace.layer_1,
        precomputed_layer_2=trace.layer_2,
    )
    assert tuple(item.payload_hash for item in resumed_layer_1) == tuple(item.payload_hash for item in trace.layer_1)
    assert tuple(item.payload_hash for item in resumed_layer_2) == tuple(item.payload_hash for item in trace.layer_2)

    persisted: list[str] = []
    with pytest.raises(ContextNetworkError, match="layer1_node08"):
        ContextNetwork(
            cfg,
            runtime=OneNodeFailureRuntime(),
            embedder=FixtureEmbedder(),
        ).run_nodes(
            cfg,
            bundle=bundle,
            state=state,
            on_node_result=lambda result, _parent_hash: persisted.append(result.node_id),
        )
    assert sorted(persisted) == [f"layer1_node{index:02d}" for index in range(1, 8)]


def test_layers_run_eight_way_barrier_parallel_and_heads_use_one_batch() -> None:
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
    bundle = ContextBundle(
        schema_version="context_bundle.v1",
        config_hash=cfg.config_hash,
        target_document_id="target:parallel",
        target_asof="2021-06-30T09:00:00",
        primary_topic_code="TOPIC_A",
        secondary_topic_code=None,
        generic_task="分析市场。",
        records=(
            ContextRecord(
                channel="body",
                ann_date="2021-06-29T09:00:00",
                biz_date="2021-06-29T09:00:00",
                document_id="history:parallel",
                topic_code="TOPIC_A",
                text="流动性边际改善。",
                content_hash="c" * 64,
            ),
        ),
        bundle_hash="d" * 64,
    )
    runtime = EightWayBarrierRuntime()
    embedder = RecordingBatchEmbedder()

    trace = ContextNetwork(
        cfg,
        runtime=runtime,
        embedder=embedder,
    ).forward(cfg, bundle=bundle, state=state)

    assert sorted(runtime.calls_by_layer[1]) == [
        f"layer1_node{index:02d}" for index in range(1, 9)
    ]
    assert sorted(runtime.calls_by_layer[2]) == [
        f"layer2_node{index:02d}" for index in range(1, 9)
    ]
    assert runtime.parent_counts_by_layer[1] == [0] * 8
    assert runtime.parent_counts_by_layer[2] == [8] * 8
    assert embedder.batch_sizes == [8]
    assert len(trace.report_plan.alpha_heads) == 4


def test_behavior_embeddings_exclude_runtime_identity_citations_and_confidence() -> None:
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
    record = ContextRecord(
        channel="body",
        ann_date="2021-06-29T09:00:00",
        biz_date="2021-06-29T09:00:00",
        document_id="history:1",
        topic_code="TOPIC_A",
        text="流动性边际改善。",
        content_hash="c" * 64,
    )
    bundle = ContextBundle(
        schema_version="context_bundle.v1",
        config_hash=cfg.config_hash,
        target_document_id="target:1",
        target_asof="2021-06-30T09:00:00",
        primary_topic_code="TOPIC_A",
        secondary_topic_code=None,
        generic_task="分析市场。",
        records=(record,),
        bundle_hash="d" * 64,
    )
    network = ContextNetwork(
        cfg,
        runtime=FixtureRuntime(),
        embedder=FixtureEmbedder(),
    )
    layer_1, layer_2 = network.run_nodes(
        cfg,
        bundle=bundle,
        state=state,
    )
    baseline = network.behavior_texts(
        cfg,
        state=state,
        layer_1=layer_1,
        layer_2=layer_2,
    )

    def rewrite(result):
        payload = json.loads(json.dumps(result.payload))
        payload["node_id"] = "ignored_runtime_identity"
        for field in (
            "evidence",
            "conflicts",
            "causal_edges",
            "causal_chains",
            "conclusions",
        ):
            for atom in payload[field]:
                atom["atom_id"] = "ignored_atom_identity"
                atom["confidence"] = 0.01
                atom["source_document_ids"] = [f"ignored:citation:{result.node_id}"]
        return result.__class__(
            node_id=result.node_id,
            layer_id=result.layer_id,
            parent_node_ids=result.parent_node_ids,
            payload=payload,
            payload_hash=result.payload_hash,
            invocation=result.invocation,
        )

    rewritten = network.behavior_texts(
        cfg,
        state=state,
        layer_1=tuple(rewrite(result) for result in layer_1),
        layer_2=tuple(rewrite(result) for result in layer_2),
    )
    assert rewritten == baseline


def test_node_output_rejects_nonempty_array_outside_sparse_mask() -> None:
    payload = {
        "schema_version": "node_output.v1",
        "node_id": "layer2_node01",
        "layer_id": 2,
        "parent_node_ids": [],
        "evidence": [
            {
                "atom_id": "E1",
                "claim": "流动性改善",
                "source_document_ids": ["history:1"],
                "confidence": 0.8,
            }
        ],
        "conflicts": [],
        "causal_edges": [],
        "causal_chains": [],
        "conclusions": [],
        "unresolved_conflicts": [],
    }

    with pytest.raises(ContextNetworkError, match="allowed_output_fields"):
        validate_node_output(
            payload,
            expected_node_id="layer2_node01",
            expected_layer_id=2,
            expected_parent_ids=(),
            allowed_source_ids={"history:1"},
            allowed_output_fields=("causal_edges",),
        )


def test_node_output_rejects_array_above_candidate_capacity() -> None:
    payload = {
        "schema_version": "node_output.v1",
        "node_id": "layer2_node01",
        "layer_id": 2,
        "parent_node_ids": [],
        "evidence": [
            {
                "atom_id": f"E{position}",
                "claim": f"事实 {position}",
                "source_document_ids": ["history:1"],
                "confidence": 0.8,
            }
            for position in range(2)
        ],
        "conflicts": [],
        "causal_edges": [],
        "causal_chains": [],
        "conclusions": [],
        "unresolved_conflicts": [],
    }

    with pytest.raises(ContextNetworkError, match="output_item_limits"):
        validate_node_output(
            payload,
            expected_node_id="layer2_node01",
            expected_layer_id=2,
            expected_parent_ids=(),
            allowed_source_ids={"history:1"},
            allowed_output_fields=("evidence",),
            output_item_limits={"evidence": 1},
        )
