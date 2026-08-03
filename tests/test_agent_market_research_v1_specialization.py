from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.context_network import (
    ContextNetworkError,
    dense_beta_project,
)
from factor.panyue.agent_market_research_training.exploration.formal_specialization import (
    FormalSpecializationError,
    select_specialization_candidate,
)
from factor.panyue.agent_market_research_training.exploration.initializer import (
    PromptInitializer,
    PrototypeRecord,
)
from factor.panyue.agent_market_research_training.exploration.specialization import (
    BehaviorSpecializationGate,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _records(prefix: str) -> list[PrototypeRecord]:
    return [
        PrototypeRecord(
            document_id=f"{prefix}:{index:02d}",
            representation_text=f"{prefix} {index}",
            vector=tuple(
                1.0 if position == index % 8 else 0.0
                for position in range(8)
            ),
        )
        for index in range(16)
    ]


def _state(cfg):
    return PromptInitializer(cfg).initialize(
        cfg,
        dataset_hash="a" * 64,
        topic_registry_version="b" * 64,
        embedding_model="fixture_hash_embedding.v1",
        layer_1_records=_records("input"),
        layer_2_records=_records("target"),
        fixture_mode=True,
        candidate_index=0,
    )


def _gate_inputs(cfg, state):
    probe_count = 4
    probe_ids = tuple(f"probe_{index:02d}" for index in range(probe_count))
    repeats = cfg.get("initializer.specialization_probe.repeats")
    layer_1 = np.zeros((probe_count, repeats, 8, 8), dtype=np.float64)
    heads = np.zeros((probe_count, repeats, 4, 8), dtype=np.float64)
    nodes = np.zeros((probe_count, repeats, 8, 8), dtype=np.float64)
    for probe in range(probe_count):
        for repeat in range(repeats):
            for node in range(8):
                layer_1[probe, repeat, node, node] = 1.0
                nodes[probe, repeat, node, node] = 1.0
            heads[probe, repeat], _ = dense_beta_project(
                cfg,
                state,
                nodes[probe, repeat],
            )
    liveness = np.ones((probe_count, repeats, 16), dtype=bool)
    return probe_ids, layer_1, heads, nodes, liveness


def test_g0_proves_noncollapse_node_margins_and_prompt_trainability() -> None:
    cfg = load_project_config(CONFIG)
    state = _state(cfg)
    probe_ids, layer_1, heads, nodes, liveness = _gate_inputs(cfg, state)
    # Prompt 文本可高度相关；接受依据必须仍然只有行为输出。
    prompt_embeddings = np.ones((16, 4), dtype=np.float64)

    report = BehaviorSpecializationGate(cfg).evaluate(
        cfg,
        state=state,
        probe_ids=probe_ids,
        layer_1_embeddings=layer_1,
        alpha_head_embeddings=heads,
        layer_2_node_embeddings=nodes,
        node_liveness=liveness,
        deterministic_quality_contract_passed=True,
        master_seed=7,
        prompt_embeddings=prompt_embeddings,
    )

    assert report.passed
    assert report.layer_1_distance_gate.passed
    assert report.head_noncollapse_gate.passed
    assert all(item.passed for item in report.node_liveness_gates)
    assert all(item.passed for item in report.node_ablation_gates)
    assert report.prompt_patch_trainability_gate.passed
    assert not report.teacher_target_coverage_evaluated
    assert len(report.beta_behavior_centers) == 4
    assert report.prompt_embedding_diagnostic["max_off_diagonal_cosine"] == 1.0
    assert len(report.report_hash) == 64


def test_relative_affinity_beta_residual_projection_is_dense_and_noncollapsed() -> None:
    cfg = load_project_config(CONFIG)
    state = _state(cfg)
    nodes = np.eye(8, dtype=np.float64)

    heads, weights = dense_beta_project(cfg, state, nodes)

    assert heads.shape == (4, 8)
    assert weights.shape == (4, 8)
    assert np.all(weights > 0.0)
    assert np.allclose(weights.sum(axis=1), 1.0)
    assert not np.allclose(weights, np.full((4, 8), 1.0 / 8.0))
    normalized = heads / np.linalg.norm(heads, axis=1, keepdims=True)
    distances = 1.0 - normalized @ normalized.T
    off_diagonal = distances[~np.eye(4, dtype=bool)]
    assert np.all(
        off_diagonal
        > cfg.get(
            "initializer.specialization_probe.head_noncollapse_min_cosine_distance"
        )
    )


def test_g0_fails_when_a_layer_2_node_has_zero_semantic_ablation_margin() -> None:
    cfg = load_project_config(CONFIG)
    state = _state(cfg)
    probe_ids, layer_1, heads, nodes, liveness = _gate_inputs(cfg, state)
    nodes[:] = 0.0
    nodes[..., 0] = 1.0
    with pytest.raises(
        ContextNetworkError,
        match="相对亲和度标准化退化",
    ):
        dense_beta_project(cfg, state, nodes[0, 0])


def _canonical_hash(value) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _write_candidate_report(
    root: Path,
    *,
    cfg,
    dataset_hash: str,
    context_hash: str,
    candidate_index: int,
    status: str,
) -> None:
    value = {
        "schema_version": "formal_initialization_trainability_g0.v1.6.1",
        "config_hash": cfg.config_hash,
        "dataset_hash": dataset_hash,
        "context_hash_before": context_hash,
        "specialization_candidate_index": candidate_index,
        "status": status,
        "report": {"report_hash": chr(97 + candidate_index) * 64},
    }
    value["artifact_hash"] = _canonical_hash(value)
    path = root / cfg.config_hash / dataset_hash / "contexts" / context_hash / "specialization_report.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def test_specialization_candidate_is_single_universal_basis_and_fails_closed(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    dataset_hash = "d" * 64
    assert (
        select_specialization_candidate(
            cfg,
            dataset_hash=dataset_hash,
            output_root=tmp_path,
        ).candidate_index
        == 0
    )
    _write_candidate_report(
        tmp_path,
        cfg=cfg,
        dataset_hash=dataset_hash,
        context_hash="1" * 64,
        candidate_index=0,
        status="FAIL",
    )
    with pytest.raises(FormalSpecializationError, match="G0 已失败"):
        select_specialization_candidate(
            cfg,
            dataset_hash=dataset_hash,
            output_root=tmp_path,
        )
