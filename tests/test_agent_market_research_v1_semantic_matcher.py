from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.loss import (
    ExplainableAtom,
)
from factor.panyue.agent_market_research_training.exploration.semantic_matcher import (
    SemanticAtomMatcher,
    SemanticMatcherError,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _atom(atom_id: str, atom_type: str, text: str) -> ExplainableAtom:
    return ExplainableAtom(
        atom_id=atom_id,
        atom_type=atom_type,
        text=text,
        source_document_ids=tuple(),
        contributing_node_ids=tuple(),
        parent_node_ids=tuple(),
    )


class FakeRuntime:
    def __init__(self, payload):
        self.payload = payload
        self.request = None

    def invoke(self, cfg, request, *, system_prompt_path, output_schema_path):
        del cfg, system_prompt_path, output_schema_path
        self.request = request
        return SimpleNamespace(
            payload=self.payload,
            response_hash="r" * 64,
        )


def test_semantic_matcher_returns_only_valid_one_to_one_pairs() -> None:
    cfg = load_project_config(CONFIG)
    runtime = FakeRuntime(
        {
            "schema_version": "semantic_atom_matches.v1",
            "matches": [
                {
                    "predicted_atom_id": "p1",
                    "target_atom_id": "t1",
                    "match_kind": "same_causal_relation",
                    "confidence": 0.91,
                    "reason": "因果方向、条件与失效机制一致",
                }
            ],
        }
    )
    matcher = SemanticAtomMatcher(cfg, runtime=runtime)

    matches = matcher.match(
        cfg,
        [_atom("p1", "causal_edge", "盈利上行推动估值修复")],
        [_atom("t1", "causal_edge", "利润改善带动估值上升")],
    )

    assert len(matches) == 1
    assert matches[0].score == 0.91
    assert runtime.request["runtime"]["model"] == "gpt-5.6-sol"
    assert matcher.last_audit[0]["reason"] == "因果方向、条件与失效机制一致"


def test_semantic_matcher_rejects_cross_type_and_duplicate_pairs() -> None:
    cfg = load_project_config(CONFIG)
    cross_type = FakeRuntime(
        {
            "schema_version": "semantic_atom_matches.v1",
            "matches": [
                {
                    "predicted_atom_id": "p1",
                    "target_atom_id": "t1",
                    "match_kind": "semantic_equivalent",
                    "confidence": 0.8,
                    "reason": "错误跨类型",
                }
            ],
        }
    )
    with pytest.raises(SemanticMatcherError, match="跨 atom_type"):
        SemanticAtomMatcher(cfg, runtime=cross_type).match(
            cfg,
            [_atom("p1", "evidence", "盈利增长")],
            [_atom("t1", "conclusion", "盈利增长")],
        )

    duplicate = FakeRuntime(
        {
            "schema_version": "semantic_atom_matches.v1",
            "matches": [
                {
                    "predicted_atom_id": "p1",
                    "target_atom_id": "t1",
                    "match_kind": "semantic_equivalent",
                    "confidence": 0.9,
                    "reason": "第一对",
                },
                {
                    "predicted_atom_id": "p1",
                    "target_atom_id": "t2",
                    "match_kind": "semantic_equivalent",
                    "confidence": 0.9,
                    "reason": "重复使用预测原子",
                },
            ],
        }
    )
    with pytest.raises(SemanticMatcherError, match="一对一"):
        SemanticAtomMatcher(cfg, runtime=duplicate).match(
            cfg,
            [_atom("p1", "evidence", "盈利增长")],
            [
                _atom("t1", "evidence", "利润增长"),
                _atom("t2", "evidence", "收益增长"),
            ],
        )


def test_semantic_matcher_skips_model_when_either_side_is_empty() -> None:
    cfg = load_project_config(CONFIG)
    runtime = FakeRuntime({})
    matcher = SemanticAtomMatcher(cfg, runtime=runtime)

    assert matcher.match(cfg, [], [_atom("t1", "evidence", "数据")]) == ()
    assert runtime.request is None
