from __future__ import annotations

from pathlib import Path

import pytest

from factor.panyue.agent_market_research_training.exploration.checkpoint import (
    CheckpointError,
    ContextCheckpointStore,
)
from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.initializer import (
    PromptInitializer,
    PrototypeRecord,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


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


def _state(cfg, *, candidate_index=0):
    return PromptInitializer(cfg).initialize(
        cfg,
        dataset_hash="a" * 64,
        topic_registry_version="b" * 64,
        embedding_model="fixture_hash_embedding.v1",
        layer_1_records=_records("input"),
        layer_2_records=_records("target"),
        fixture_mode=True,
        candidate_index=candidate_index,
    )


def test_checkpoint_round_trip_and_formal_save_deletes_resume(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    state = _state(cfg)
    store = ContextCheckpointStore(cfg, root=tmp_path / "checkpoints")
    store.save_resume(
        cfg,
        state=state,
        checkpoint_hash="c" * 64,
        model_vintage_hash="d" * 64,
        cursor={"sample": 3, "month": "2021-06"},
        gradients=[],
    )
    loaded = store.load_resume(
        cfg,
        dataset_hash=state.dataset_hash,
        checkpoint_hash="c" * 64,
        model_vintage_hash="d" * 64,
    )
    assert loaded is not None
    assert loaded[0].context_hash == state.context_hash

    path, checkpoint_hash = store.save_checkpoint(
        cfg,
        state=state,
        matrix_versions={"title": "m1"},
        model_vintage={"model": "DeepSeek-V4-Flash", "canary": "ok"},
        loss_and_evaluator={"loss": "L_fit+L_residual+L_orth"},
        optimizer_audit=[],
        optimizer_step=0,
        train_asof="2021-06-30",
        label_cutoff="2021-06-30",
        serving_start="2021-07-01",
        serving_end="2021-07-31",
    )
    restored, manifest = store.load_checkpoint(cfg, path.name)

    assert len(checkpoint_hash) == 64
    assert restored.context_hash == state.context_hash
    assert [node.allowed_output_fields for node in restored.nodes] == [
        node.allowed_output_fields for node in state.nodes
    ]
    assert manifest["checkpoint_hash"] == checkpoint_hash
    assert not store.resume_path.exists()

    store.save_resume(
        cfg,
        state=state,
        checkpoint_hash=checkpoint_hash,
        model_vintage_hash="d" * 64,
        cursor={"sample": 4},
        gradients=[],
    )
    repeated_path, repeated_hash = store.save_checkpoint(
        cfg,
        state=state,
        matrix_versions={"title": "m1"},
        model_vintage={"model": "DeepSeek-V4-Flash", "canary": "ok"},
        loss_and_evaluator={"loss": "L_fit+L_residual+L_orth"},
        optimizer_audit=[],
        optimizer_step=0,
        train_asof="2021-06-30",
        label_cutoff="2021-06-30",
        serving_start="2021-07-01",
        serving_end="2021-07-31",
    )
    assert repeated_path == path
    assert repeated_hash == checkpoint_hash
    assert not store.resume_path.exists()


def test_resume_identity_mismatch_fails_closed(tmp_path: Path) -> None:
    cfg = load_project_config(CONFIG)
    state = _state(cfg)
    store = ContextCheckpointStore(cfg, root=tmp_path / "checkpoints")
    store.save_resume(
        cfg,
        state=state,
        checkpoint_hash="c" * 64,
        model_vintage_hash="d" * 64,
        cursor={"sample": 1},
        gradients=[],
    )

    with pytest.raises(CheckpointError, match="身份"):
        store.load_resume(
            cfg,
            dataset_hash=state.dataset_hash,
            checkpoint_hash="x" * 64,
            model_vintage_hash="d" * 64,
        )


def test_checkpoint_round_trip_preserves_universal_prompt_structure(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    state = _state(cfg)
    store = ContextCheckpointStore(cfg, root=tmp_path / "checkpoints")
    path, _ = store.save_checkpoint(
        cfg,
        state=state,
        matrix_versions={"title": "m1"},
        model_vintage={"model": "DeepSeek-V4-Flash", "canary": "ok"},
        loss_and_evaluator={"loss": "L_fit+L_residual+L_orth"},
        optimizer_audit=[],
        optimizer_step=0,
        train_asof="2021-06-30",
        label_cutoff="2021-06-30",
        serving_start="2021-07-01",
        serving_end="2021-07-31",
    )
    restored, _ = store.load_checkpoint(cfg, path.name)

    assert restored.context_hash == state.context_hash
    assert [node.prompt_template_version for node in restored.nodes] == ["node_prompt_template.v3"] * 16
    assert [node.operator_id for node in restored.nodes] == [
        node.operator_id for node in state.nodes
    ]
    assert [node.output_item_limits for node in restored.nodes] == [node.output_item_limits for node in state.nodes]
