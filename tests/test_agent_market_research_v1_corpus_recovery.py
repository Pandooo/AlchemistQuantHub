from __future__ import annotations

from factor.panyue.agent_market_research_training.exploration.corpus_recovery import (
    recovery_contract_hash,
    repair_annotation_span_ids,
    validate_quality_recovery,
)


def test_repair_annotation_span_ids_uses_unique_ordinal_only() -> None:
    payload = {
        "source_span_decisions": [
            {
                "source_span_id": "span_00000_aaaaaaaaaaaa",
                "action": "keep",
                "reason": "正文",
            },
            {
                "source_span_id": "span_00280_wrongchecksum",
                "action": "drop",
                "reason": "噪音",
            },
            {
                "source_span_id": "not_a_span",
                "action": "keep",
                "reason": "仍应由正式校验拒绝",
            },
        ]
    }

    normalized, repairs = repair_annotation_span_ids(
        payload,
        ["span_00000_aaaaaaaaaaaa", "span_00280_babef94e1757"],
    )

    assert normalized["source_span_decisions"][1]["source_span_id"] == (
        "span_00280_babef94e1757"
    )
    assert normalized["source_span_decisions"][2]["source_span_id"] == (
        "not_a_span"
    )
    assert repairs == (
        {
            "original": "span_00280_wrongchecksum",
            "repaired": "span_00280_babef94e1757",
        },
    )


def test_quality_recovery_accepts_only_bound_document() -> None:
    payload = {
        "schema_version": "document_quality_recovery.v1",
        "document_id": "doc-a",
        "quality_status": "insufficient",
        "reason_code": "work_list_only",
        "reason": "原文只有工作事项，没有研究判断。",
    }

    validated = validate_quality_recovery("doc-a", payload)

    assert validated["quality_status"] == "insufficient"
    assert len(recovery_contract_hash()) == 64

