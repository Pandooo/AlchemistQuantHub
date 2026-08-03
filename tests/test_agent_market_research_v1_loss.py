from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.context_network import (
    ReportPlan,
)
from factor.panyue.agent_market_research_training.exploration.loss import (
    LossEngine,
    StrictExactAtomMatcher,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class TinyEmbedder:
    model_id = "fixture"

    def encode(self, cfg, texts):
        rows = []
        for text in texts:
            rows.append([1.0, float("风险偏好" in text)])
        return np.asarray(rows)


def _plan(cfg):
    evidence = {
        "stable_atom_id": "evidence:1",
        "claim": "流动性改善",
        "source_document_ids": ["history:1"],
        "contributing_node_ids": ["layer2_node01"],
        "parent_node_ids": ["layer1_node01"],
    }
    conclusion = {
        "stable_atom_id": "conclusion:1",
        "claim": "风险偏好修复",
        "horizon": "短期",
        "source_document_ids": ["history:1"],
        "contributing_node_ids": ["layer2_node01"],
        "parent_node_ids": ["layer1_node01"],
    }
    return ReportPlan(
        schema_version="report_plan.v1",
        config_hash=cfg.config_hash,
        checkpoint_context_hash="a" * 64,
        bundle_hash="b" * 64,
        target_asof="2021-06-30",
        primary_topic_code="TOPIC_A",
        secondary_topic_code=None,
        evidence=(evidence,),
        conflicts=tuple(),
        causal_edges=tuple(),
        causal_chains=tuple(),
        conclusions=(conclusion,),
        unresolved_conflicts=tuple(),
        alpha_heads=tuple(),
        aggregate_embedding=(1.0, 0.0),
        beta_head_node_ids=tuple(
            f"layer2_node{index:02d}" for index in range(1, 9)
        ),
        plan_hash="c" * 64,
    )


def _target():
    return {
        "sections": {
            "reference_data_and_evidence": {
                "evidence_items": [
                    {
                        "evidence_id": "E1",
                        "surface_text": "流动性改善",
                    }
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
                        "conclusion_id": "C1",
                        "claim": "风险偏好修复",
                        "horizon": "短期",
                    }
                ]
            },
            "current_state_provenance_and_handoff": {
                "current_dominant_view": "风险偏好修复"
            },
        }
    }


def test_loss_is_equal_weight_sum_and_exact_atoms_match_one_to_one() -> None:
    cfg = load_project_config(CONFIG)
    beta = np.eye(4)
    card = LossEngine(
        cfg,
        embedder=TinyEmbedder(),
        matcher=StrictExactAtomMatcher(),
    ).evaluate(
        cfg,
        plan=_plan(cfg),
        target_feature_pack=_target(),
        beta_vectors=beta,
    )

    assert card.residual == 0.0
    # 四头先减公共分量后构成正四面体，理论非对角 cosine² 下界为 1/9。
    assert card.orth == pytest.approx(1.0 / 9.0)
    assert card.total == card.fit + card.residual + card.orth
    assert len(card.matches) == 2


def test_loss_penalizes_unsupported_extra_atom_symmetrically() -> None:
    cfg = load_project_config(CONFIG)
    plan = _plan(cfg)
    extra = {
        **plan.evidence[0],
        "stable_atom_id": "evidence:extra",
        "claim": "无依据证据",
    }
    plan = replace(plan, evidence=(*plan.evidence, extra))
    card = LossEngine(
        cfg,
        embedder=TinyEmbedder(),
        matcher=StrictExactAtomMatcher(),
    ).evaluate(
        cfg,
        plan=plan,
        target_feature_pack=_target(),
        beta_vectors=np.eye(4),
    )

    assert card.precision < 1.0
    assert card.recall == 1.0
    assert card.residual > 0.0
