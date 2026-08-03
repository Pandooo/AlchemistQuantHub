from __future__ import annotations

from copy import deepcopy
import importlib.util
from pathlib import Path
import sys

import pytest


MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "factor/panyue/agent_market_research_training/exploration/data_annotation.py"
)
MODULE_SPEC = importlib.util.spec_from_file_location("agent_market_research_v1_annotation", MODULE_PATH)
assert MODULE_SPEC is not None and MODULE_SPEC.loader is not None
annotation = importlib.util.module_from_spec(MODULE_SPEC)
sys.modules[MODULE_SPEC.name] = annotation
MODULE_SPEC.loader.exec_module(annotation)


@pytest.fixture
def cfg() -> dict:
    return {
        "project": {"project_id": "agent_market_research_training", "spec_version": "1.2.0"},
        "data": {
            "registry": {"max_topics_per_document": 2},
            "semantic_cleaning_and_labeling": {
                "executor": "codex",
                "model": "gpt-5.6-terra",
                "reasoning_effort": "xhigh",
                "input_unit": "deterministic_source_span",
                "output_schema": "document_annotation.v1",
                "cleaned_text_mode": "extractive_keep_spans",
                "freeform_text_rewrite_allowed": False,
                "raw_write_allowed": False,
                "require_complete_span_coverage": True,
            },
        },
    }


@pytest.fixture
def source_spans() -> list[dict[str, str]]:
    return [
        {"source_span_id": "span-001", "text": "市场流动性改善。\n"},
        {"source_span_id": "span-002", "text": "页脚免责声明。\n"},
        {"source_span_id": "span-003", "text": "风险偏好仍受政策预期约束。"},
    ]


@pytest.fixture
def valid_response() -> dict:
    return {
        "schema_version": "document_annotation.v1",
        "document_id": "mac:article:example",
        "source_span_decisions": [
            {"source_span_id": "span-003", "action": "keep", "reason": "研究判断"},
            {"source_span_id": "span-001", "action": "keep", "reason": "市场事实"},
            {"source_span_id": "span-002", "action": "drop", "reason": "非研究正文"},
        ],
        "topic_suggestions": [
            {"role": "primary", "topic_code": "CN_LIQUIDITY"},
            {"role": "secondary", "topic_code": "CN_POLICY"},
        ],
        "quality_status": "usable",
    }


def test_annotation_rebuilds_clean_text_in_source_order(
    cfg: dict,
    source_spans: list[dict[str, str]],
    valid_response: dict,
) -> None:
    captured: list[dict] = []

    def invoke(request: dict) -> dict:
        captured.append(request)
        return valid_response

    annotator = annotation.CodexTerraAnnotator(cfg, invoke)
    result = annotator.annotate(cfg, "mac:article:example", source_spans)

    assert result.clean_text == "市场流动性改善。\n风险偏好仍受政策预期约束。"
    assert result.primary_topic_code == "CN_LIQUIDITY"
    assert result.secondary_topic_code == "CN_POLICY"
    assert captured[0]["runtime"] == {
        "executor": "codex",
        "model": "gpt-5.6-terra",
        "reasoning_effort": "xhigh",
        "config_hash": annotation.compute_config_hash(cfg),
    }
    assert captured[0]["input"]["source_spans"] == source_spans


@pytest.mark.parametrize(
    ("mutate", "match"),
    [
        (
            lambda response: response["source_span_decisions"].append(
                {"source_span_id": "span-404", "action": "drop", "reason": "unknown"}
            ),
            "unknown source_span_id",
        ),
        (
            lambda response: response["source_span_decisions"].append(
                {"source_span_id": "span-001", "action": "keep", "reason": "duplicate"}
            ),
            "duplicate source_span_id",
        ),
        (
            lambda response: response["source_span_decisions"].pop(),
            "must cover every source_span_id exactly once",
        ),
    ],
)
def test_annotation_rejects_unknown_duplicate_and_missing_spans(
    cfg: dict,
    source_spans: list[dict[str, str]],
    valid_response: dict,
    mutate,
    match: str,
) -> None:
    response = deepcopy(valid_response)
    mutate(response)

    with pytest.raises(annotation.AnnotationContractError, match=match):
        annotation.validate_document_annotation(cfg, "mac:article:example", source_spans, response)


def test_annotation_rejects_generated_rewrite_fields(
    cfg: dict,
    source_spans: list[dict[str, str]],
    valid_response: dict,
) -> None:
    response = deepcopy(valid_response)
    response["clean_text"] = "模型重写后的正文"

    with pytest.raises(annotation.AnnotationContractError, match="forbidden generated fields"):
        annotation.validate_document_annotation(cfg, "mac:article:example", source_spans, response)


def test_annotation_rejects_more_than_primary_and_secondary_topics(
    cfg: dict,
    source_spans: list[dict[str, str]],
    valid_response: dict,
) -> None:
    response = deepcopy(valid_response)
    response["topic_suggestions"].append({"role": "tertiary", "topic_code": "CN_OTHER"})

    with pytest.raises(annotation.AnnotationContractError, match="exceeds the configured maximum"):
        annotation.validate_document_annotation(cfg, "mac:article:example", source_spans, response)


def test_annotator_rejects_cfg_hash_mismatch(
    cfg: dict,
    source_spans: list[dict[str, str]],
    valid_response: dict,
) -> None:
    annotator = annotation.CodexTerraAnnotator(cfg, lambda _request: valid_response)
    changed_cfg = deepcopy(cfg)
    changed_cfg["project"]["spec_version"] = "1.2.0-mutated"

    with pytest.raises(annotation.ConfigurationMismatchError, match="cfg hash mismatch"):
        annotator.annotate(changed_cfg, "mac:article:example", source_spans)
