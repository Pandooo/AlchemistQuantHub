from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.data_annotation import (
    SourceSpan,
)
from factor.panyue.agent_market_research_training.exploration.target_extraction import (
    FeaturePackError,
    TerraTargetExtractor,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _sections() -> dict:
    return {
        "primary_request_and_intent": {
            "report_objective": "判断流动性改善能否驱动风险偏好",
            "decision_context": "A股周度配置",
            "scope": "A股",
            "as_of_boundary": "2021-06-30",
            "horizons": ["1周"],
            "explicit_questions": [],
            "implicit_questions": [],
        },
        "key_market_concepts_and_regime": {
            "concepts": ["流动性", "风险偏好"],
            "market_regime": "修复",
            "regime_evidence_refs": ["ev1"],
            "historical_comparisons": [],
            "assumptions": [],
        },
        "reference_data_and_evidence": {
            "evidence_items": [
                {
                    "evidence_id": "ev1",
                    "surface_text": "流动性改善",
                    "standardized_concept": "市场流动性",
                    "entity_scope": "A股",
                    "indicator": None,
                    "source": None,
                    "time_range": None,
                    "frequency": None,
                    "unit": None,
                    "value_or_direction": "改善",
                    "comparison_basis": None,
                    "evidence_role": "regime",
                    "source_span_ids": ["s1"],
                    "confidence": 0.8,
                }
            ],
            "data_coverage_map": ["流动性"],
            "evidence_conflicts": [],
            "missing_data": [],
        },
        "core_conflicts": {
            "conflict_cards": [
                {
                    "conflict_id": "cf1",
                    "force_a": "流动性改善",
                    "force_b": "政策预期约束",
                    "binding_constraint": "政策预期",
                    "dominant_force": "政策预期",
                    "transmission_path": "政策预期→风险偏好",
                    "time_horizon": "短期",
                    "resolution": "未决",
                    "reversal_signals": [],
                    "evidence_refs": ["ev1"],
                    "source_span_ids": ["s1", "s2"],
                }
            ],
            "primary_conflict_id": "cf1",
            "conflict_hierarchy": ["cf1"],
            "unresolved_conflicts": [],
        },
        "causal_logic_and_problem_solving": {
            "causal_nodes": ["政策预期", "风险偏好"],
            "causal_edges": [
                {
                    "edge_id": "edge1",
                    "source_node": "政策预期",
                    "relation": "约束",
                    "target_node": "风险偏好",
                    "sign": "负",
                    "lag": None,
                    "conditions": [],
                    "failure_conditions": [],
                    "evidence_refs": ["ev1"],
                    "source_span_ids": ["s2"],
                }
            ],
            "complete_chains": ["政策预期→风险偏好"],
            "alternatives_considered": [],
            "problem_solving_process": [],
            "logic_gaps": [],
        },
        "conclusions_and_market_mapping": {
            "conclusions": [
                {
                    "conclusion_id": "c1",
                    "claim": "流动性改善仍受政策预期约束",
                    "horizon": "短期",
                    "confidence": 0.7,
                    "evidence_refs": ["ev1"],
                    "causal_chain_refs": [],
                    "conflict_refs": ["cf1"],
                    "source_span_ids": ["s1", "s2"],
                }
            ],
            "asset_mapping": ["A股"],
            "direction_and_magnitude": [],
            "priority_order": ["c1"],
            "actionability": [],
            "non_conclusions": [],
        },
        "errors_revisions_invalidations_and_pending_questions": {
            "corrections": [],
            "disputed_claims": [],
            "invalidation_conditions": [],
            "reversal_signals": [],
            "pending_questions": [],
            "all_material_claims": ["c1"],
        },
        "current_state_provenance_and_handoff": {
            "current_dominant_view": "政策约束占主导",
            "current_working_model": "流动性→风险偏好，受政策约束",
            "provenance": ["s1", "s2"],
            "source_span_index": ["s1", "s2"],
            "compression_coverage": 1.0,
            "uncertainty_register": [],
            "next_step": "跟踪政策信号",
        },
    }


def test_target_extractor_validates_spans_and_serializes_views() -> None:
    cfg = load_project_config(CONFIG)
    extractor = TerraTargetExtractor(cfg)
    spans = [SourceSpan("s1", "流动性改善。"), SourceSpan("s2", "政策约束风险偏好。")]
    response = {
        "schema_version": "report_feature_pack.v1",
        "document_id": "mac:article:1",
        "sections": _sections(),
    }

    result = extractor.validate(
        cfg,
        document_id="mac:article:1",
        source_spans=spans,
        response=response,
    )

    assert '"evidence_id":"ev1"' in result.reference_text
    assert '"primary_request_and_intent"' in result.summary_text
    assert len(result.payload_hash) == 64


def test_target_extractor_rejects_unknown_span_and_dangling_reference() -> None:
    cfg = load_project_config(CONFIG)
    extractor = TerraTargetExtractor(cfg)
    spans = [SourceSpan("s1", "流动性改善。"), SourceSpan("s2", "政策约束风险偏好。")]
    response = {
        "schema_version": "report_feature_pack.v1",
        "document_id": "mac:article:1",
        "sections": _sections(),
    }
    response_unknown = deepcopy(response)
    response_unknown["sections"]["core_conflicts"]["conflict_cards"][0][
        "source_span_ids"
    ] = ["s404"]
    with pytest.raises(FeaturePackError, match="未知 source_span_id"):
        extractor.validate(
            cfg,
            document_id="mac:article:1",
            source_spans=spans,
            response=response_unknown,
        )

    response_dangling = deepcopy(response)
    response_dangling["sections"]["conclusions_and_market_mapping"]["conclusions"][0][
        "evidence_refs"
    ] = ["missing"]
    with pytest.raises(FeaturePackError, match="悬空引用"):
        extractor.validate(
            cfg,
            document_id="mac:article:1",
            source_spans=spans,
            response=response_dangling,
        )
