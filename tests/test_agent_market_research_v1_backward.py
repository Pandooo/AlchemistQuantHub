from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np

from factor.panyue.agent_market_research_training.exploration.backward import (
    BackwardEngine,
    GradientBuffer,
)
from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.initializer import (
    PromptInitializer,
    PrototypeRecord,
)
from factor.panyue.agent_market_research_training.exploration.loss import (
    ExplainableAtom,
    LossCard,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class FixtureEmbedder:
    model_id = "fixture"

    def encode(self, cfg, texts):
        result = np.zeros((len(texts), 8))
        result[:, 0] = 1.0
        return result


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


def test_backward_assigns_missing_to_beta_and_propagates_to_layer1() -> None:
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
    target_atom = ExplainableAtom(
        atom_id="target:evidence:E1",
        atom_type="evidence",
        text="缺失证据模式",
        source_document_ids=tuple(),
        contributing_node_ids=tuple(),
        parent_node_ids=tuple(),
    )
    loss = LossCard(
        schema_version="context_loss.v1",
        fit=1.0,
        residual=1.0,
        orth=0.0,
        total=2.0,
        precision=0.0,
        recall=0.0,
        f1_symmetric=0.0,
        matches=tuple(),
        unmatched_predicted_atom_ids=tuple(),
        unmatched_target_atom_ids=(target_atom.atom_id,),
        predicted_atoms=tuple(),
        target_atoms=(target_atom,),
        innovation_residual_atom_ids=tuple(),
    )
    layer1_ids = tuple(f"layer1_node{i:02d}" for i in range(1, 9))
    trace = SimpleNamespace(
        layer_2=tuple(
            SimpleNamespace(
                node_id=f"layer2_node{i:02d}",
                parent_node_ids=layer1_ids,
            )
            for i in range(1, 9)
        )
    )
    events = BackwardEngine(
        cfg,
        embedder=FixtureEmbedder(),
    ).backward(
        cfg,
        loss=loss,
        trace=trace,
        state=state,
        source_report_id="target:1",
    )
    buffer = GradientBuffer(cfg)
    buffer.zero_grad(cfg, batch_id="2021-06")
    buffer.add(cfg, events)
    summaries = buffer.summaries(cfg)

    assert any(event.loss_type == "missing_evidence" for event in events)
    assert sum(
        event.loss_type == "propagated_missing_evidence" for event in events
    ) == 1
    assert len(summaries) == 2


def test_innovation_residual_does_not_backpropagate() -> None:
    cfg = load_project_config(CONFIG)
    target = ExplainableAtom(
        atom_id="target:evidence:innovation",
        atom_type="evidence",
        text="时点前无法支持",
        source_document_ids=tuple(),
        contributing_node_ids=tuple(),
        parent_node_ids=tuple(),
    )
    loss = LossCard(
        schema_version="context_loss.v1",
        fit=0.0,
        residual=1.0,
        orth=0.0,
        total=1.0,
        precision=0.0,
        recall=0.0,
        f1_symmetric=0.0,
        matches=tuple(),
        unmatched_predicted_atom_ids=tuple(),
        unmatched_target_atom_ids=(target.atom_id,),
        predicted_atoms=tuple(),
        target_atoms=(target,),
        innovation_residual_atom_ids=(target.atom_id,),
    )
    state = PromptInitializer(cfg).initialize(
        cfg,
        dataset_hash="a" * 64,
        topic_registry_version="b" * 64,
        embedding_model="fixture_hash_embedding.v1",
        layer_1_records=_records("input"),
        layer_2_records=_records("target"),
        fixture_mode=True,
    )
    trace = SimpleNamespace(layer_2=tuple())

    assert BackwardEngine(
        cfg,
        embedder=FixtureEmbedder(),
    ).backward(
        cfg,
        loss=loss,
        trace=trace,
        state=state,
        source_report_id="target:1",
    ) == tuple()
