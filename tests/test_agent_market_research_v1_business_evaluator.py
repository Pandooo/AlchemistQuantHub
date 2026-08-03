from __future__ import annotations

from pathlib import Path

import pytest

from factor.panyue.agent_market_research_training.exploration.business_evaluator import (
    BusinessEvaluator,
)
from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.loss import (
    AtomMatch,
    ExplainableAtom,
    LossCard,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _atom(atom_id: str, atom_type: str, *, conditioned: bool = False) -> ExplainableAtom:
    return ExplainableAtom(
        atom_id=atom_id,
        atom_type=atom_type,
        text=atom_id,
        source_document_ids=(),
        contributing_node_ids=(),
        parent_node_ids=(),
        has_condition_or_failure=conditioned,
    )


def test_business_score_uses_fixed_20_30_50_and_logic_50_30_20() -> None:
    cfg = load_project_config(CONFIG)
    target = (
        _atom("e1", "evidence"),
        _atom("e2", "evidence"),
        _atom("edge1", "causal_edge", conditioned=True),
        _atom("edge2", "causal_edge"),
        _atom("chain1", "causal_chain"),
        _atom("conflict1", "conflict"),
        _atom("conflict2", "conflict"),
    )
    predicted = tuple(
        _atom(f"pred_{atom_id}", atom_type)
        for atom_id, atom_type in (
            ("e1", "evidence"),
            ("edge1", "causal_edge"),
            ("chain1", "causal_chain"),
            ("conflict1", "conflict"),
        )
    )
    matches = tuple(
        AtomMatch(
            predicted_atom_id=pred.atom_id,
            target_atom_id=target_id,
            match_kind="semantic_one_to_one",
            score=0.9,
        )
        for pred, target_id in zip(
            predicted,
            ("e1", "edge1", "chain1", "conflict1"),
            strict=True,
        )
    )
    loss = LossCard(
        schema_version="context_loss.v1",
        fit=0.0,
        residual=0.0,
        orth=0.0,
        total=0.0,
        precision=1.0,
        recall=4 / 7,
        f1_symmetric=0.0,
        matches=matches,
        unmatched_predicted_atom_ids=(),
        unmatched_target_atom_ids=("e2", "edge2", "conflict2"),
        predicted_atoms=predicted,
        target_atoms=target,
        innovation_residual_atom_ids=(),
    )

    score = BusinessEvaluator(cfg).evaluate(cfg, loss=loss)

    assert score.data_coverage == 0.5
    assert score.causal_edge == 0.5
    assert score.complete_chain == 1.0
    assert score.condition_and_failure == 1.0
    assert score.logic_reconstruction == pytest.approx(0.75)
    assert score.core_conflict == 0.5
    assert score.total == pytest.approx(0.575)
    assert len(score.score_hash) == 64

