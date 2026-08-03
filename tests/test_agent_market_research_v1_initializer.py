from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.initializer import (
    PromptInitializer,
    PrototypeRecord,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _records(prefix: str) -> list[PrototypeRecord]:
    records = []
    for index in range(16):
        vector = [0.0] * 8
        vector[index % 8] = 1.0
        vector[(index + 1) % 8] = 0.1 + index / 100
        records.append(
            PrototypeRecord(
                document_id=f"{prefix}:{index:02d}",
                representation_text=f"{prefix} 原型 {index}",
                vector=tuple(vector),
            )
        )
    return records


def test_initializer_rebuilds_identical_2x8_context_from_seed() -> None:
    cfg = load_project_config(CONFIG)
    initializer = PromptInitializer(cfg)
    kwargs = {
        "dataset_hash": "a" * 64,
        "topic_registry_version": "b" * 64,
        "embedding_model": "fixture_hash_embedding.v1",
        "layer_1_records": _records("input"),
        "layer_2_records": _records("target"),
        "fixture_mode": True,
    }
    first = initializer.initialize(cfg, **kwargs)
    second = initializer.initialize(cfg, **kwargs)

    assert len(first.layer_1) == 8
    assert len(first.layer_2) == 8
    assert first.initialization_manifest == second.initialization_manifest
    assert first.context_hash == second.context_hash
    assert len({node.node_seed for node in first.nodes}) == 16
    assert [node.node_id for node in first.layer_2] == [f"layer2_node{index:02d}" for index in range(1, 9)]
    assert all(
        f"node_seed={node.node_seed}" in node.render_prompt(initializer_version=first.initializer_version)
        for node in first.nodes
    )
    expected_operator_ids = tuple(
        item["operator_id"]
        for item in cfg.get("initializer.universal_operator_basis.operators")
    )
    assert tuple(node.operator_id for node in first.layer_1) == expected_operator_ids
    assert tuple(node.operator_id for node in first.layer_2) == expected_operator_ids
    assert all(
        left.prototype_context == right.prototype_context
        and left.allowed_output_fields == right.allowed_output_fields
        for left, right in zip(first.layer_1, first.layer_2, strict=True)
    )
    forbidden = cfg.get(
        "initializer.universal_operator_basis.forbidden_prompt_terms"
    )
    assert all(
        not any(term in node.prototype_context for term in forbidden)
        for node in first.nodes
    )
    assert all(
        "allowed_output_fields=" in node.render_prompt(initializer_version=first.initializer_version)
        for node in first.layer_2
    )

    seed_changed = first.replace_node(replace(first.layer_1[0], node_seed=first.layer_1[0].node_seed + 1))
    assert seed_changed.context_hash != first.context_hash


def test_universal_basis_covers_all_target_atom_types_with_hard_limits() -> None:
    cfg = load_project_config(CONFIG)
    initializer = PromptInitializer(cfg)
    kwargs = {
        "dataset_hash": "a" * 64,
        "topic_registry_version": "b" * 64,
        "embedding_model": "fixture_hash_embedding.v1",
        "layer_1_records": _records("input"),
        "layer_2_records": _records("target"),
        "fixture_mode": True,
    }
    first = initializer.initialize(cfg, **kwargs)
    second = initializer.initialize(cfg, **kwargs)

    assert first.context_hash == second.context_hash
    assert first.initialization_manifest["specialization_candidate_index"] == 0
    assert first.initialization_manifest["capability_projection_version"] == (
        "universal_operator_relative_affinity_beta_residual_projection.v2"
    )
    assert set().union(*(set(node.allowed_output_fields) for node in first.layer_2)) >= {
        "evidence",
        "conflicts",
        "causal_edges",
        "causal_chains",
        "conclusions",
    }
    assert all(node.output_item_limits for node in first.nodes)
    assert all(set(dict(node.output_item_limits)).issubset(node.allowed_output_fields) for node in first.nodes)
    assert all(
        "[Universal Operator]" in node.render_prompt(initializer_version=first.initializer_version)
        and "output_item_limits=" in node.render_prompt(initializer_version=first.initializer_version)
        for node in first.nodes
    )
    assert all(
        node_ids == tuple(node.node_id for node in first.layer_2)
        for node_ids in first.head_membership.values()
    )
    assert len(first.beta_prototypes) == 4
    with pytest.raises(Exception, match="candidate_index"):
        initializer.initialize(cfg, **kwargs, candidate_index=1)


def test_node_patch_changes_only_trainable_context() -> None:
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
    original = state.layer_1[0]
    patched = original.with_rule("区分事实与作者判断。")

    assert patched.immutable_contract == original.immutable_contract
    assert patched.prototype_context == original.prototype_context
    assert patched.allowed_output_fields == original.allowed_output_fields
    assert patched.learned_rules == ("区分事实与作者判断。",)
    assert patched.trainable_context != original.trainable_context


def test_beta_behavior_center_update_does_not_change_prompt_checkpoint_hash() -> None:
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
    before = state.context_hash
    updated = state.with_beta_behavior_centers(
        [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ]
    )

    assert updated.context_hash == before
    assert updated.layer_1 == state.layer_1
    assert updated.layer_2 == state.layer_2
    assert updated.current_beta_vectors != state.current_beta_vectors
