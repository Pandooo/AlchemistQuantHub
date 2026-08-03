from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.backend.routers import data as data_router
from web.backend.storage import training_features


def _write_feature_fixture(root: Path) -> None:
    document_id = "mac:article:1"
    pd.DataFrame(
        [
            {
                "document_id": document_id,
                "title": "流动性与盈利的核心矛盾",
                "publish_ts": "2024-06-30T10:00:00+00:00",
                "publish_year": 2024,
                "document_type": "word",
                "report_types_json": '["research_topic"]',
                "quality_status": "ready",
                "quality_flags_json": "[]",
                "token_count": 420,
                "char_count": 800,
                "exact_cluster_id": "exact-1",
                "near_cluster_id": "near-1",
                "canonical_document_id": document_id,
                "eligible": True,
                "exclusion_reason": "",
                "selected": True,
                "sample_rank": 1,
                "primary_report_type": "research_topic",
                "density_profile": "balanced_dense",
                "data_density": 8.0,
                "logic_density": 7.0,
                "stratum": "2024|research_topic|word|balanced_dense|ready",
                "selector_version": "stratified_label_sample.v1",
                "corpus_snapshot": "snapshot",
                "status": "valid",
                "attempts": 1,
                "qoder_model": "default",
                "labeled_at": "2026-07-25T10:00:00+00:00",
                "label_error": "",
                "topics_json": '["流动性", "盈利"]',
                "summary": "流动性改善但盈利仍是约束",
                "regime_tags_json": '["流动性宽松"]',
                "primary_conflict_id": "c1",
                "source_span_count": 21,
                "retrieval_chunk_count": 2,
                "evidence_count": 1,
                "causal_edge_count": 1,
                "causal_chain_count": 1,
                "conflict_count": 1,
                "conclusion_count": 1,
                "warning_count": 0,
                "error_count": 0,
                "has_feature_pack": True,
            }
        ]
    ).to_parquet(root / "feature_replay_index.parquet", index=False)
    pd.DataFrame(
        [
            {
                "generated_at": "2026-07-25T10:00:00+00:00",
                "documents": 1,
                "source_spans": 21,
                "retrieval_chunks": 2,
                "label_sample_selected": 1,
                "feature_pack_valid": 1,
                "feature_pack_failed": 0,
                "feature_pack_pending": 0,
                "selected_valid": 1,
                "selected_failed": 0,
                "selected_pending": 0,
                "evidence_items": 1,
                "causal_edges": 1,
                "causal_chains": 1,
                "conflict_cards": 1,
                "conclusions": 1,
                "audit_warnings": 0,
                "audit_errors": 0,
                "publish_year_min": 2024,
                "publish_year_max": 2024,
            }
        ]
    ).to_parquet(root / "feature_build_summary.parquet", index=False)
    pack = {
        "schema_version": "report_feature_pack.v1",
        "document_id": document_id,
        "sections": {"4_core_conflicts": {"primary_conflict_id": "c1"}},
    }
    pd.DataFrame(
        [
            {
                "document_id": document_id,
                "status": "valid",
                "attempts": 1,
                "analysis": "覆盖完整",
                "feature_pack_json": json.dumps(pack, ensure_ascii=False),
                "error": "",
                "labeled_at": "2026-07-25T10:00:00+00:00",
                "qoder_model": "default",
                "prompt_version": "report_feature_pack.v1",
                "extractor_version": "qodercli_feature_extractor.v1",
            }
        ]
    ).to_parquet(root / "feature_packs.parquet", index=False)

    tables = {
        "meta_documents": [{"document_id": document_id, "summary": "流动性改善"}],
        "evidence_items": [
            {
                "document_id": document_id,
                "evidence_id": "e1",
                "surface_text": "社融回升",
                "standardized_concept": "社会融资",
                "indicator": "社融",
                "source": "报告",
                "time_range_json": '"近三月"',
                "frequency": "月",
                "value_or_direction_json": '"回升"',
                "comparison_basis": "趋势",
                "evidence_role": "驱动",
                "source_span_ids_json": '["span_1"]',
                "confidence": 0.9,
            }
        ],
        "causal_edges": [
            {
                "document_id": document_id,
                "edge_id": "edge1",
                "source_node": "信用扩张",
                "relation": "推动",
                "target_node": "企业收入",
                "sign": "positive",
                "lag": "1季",
                "conditions_json": "[]",
                "failure_conditions_json": "[]",
                "evidence_refs_json": '["e1"]',
                "source_span_ids_json": '["span_1"]',
            }
        ],
        "causal_chains": [{"document_id": document_id, "chain_id": "chain1"}],
        "conflict_cards": [
            {
                "document_id": document_id,
                "conflict_id": "c1",
                "force_a": "流动性改善",
                "force_b": "盈利下修",
                "binding_constraint": "信用传导",
                "dominant_force": "盈利",
                "time_horizon": "中期",
                "resolution": "待验证",
                "reversal_signals_json": "[]",
                "evidence_refs_json": '["e1"]',
                "source_span_ids_json": '["span_1"]',
                "is_primary": True,
            }
        ],
        "conclusions": [
            {
                "document_id": document_id,
                "conclusion_id": "k1",
                "claim": "盈利企稳前估值修复受限",
                "horizon": "中期",
                "confidence": 0.8,
                "evidence_refs_json": '["e1"]',
                "causal_chain_refs_json": '["chain1"]',
                "conflict_refs_json": '["c1"]',
                "source_span_ids_json": '["span_1"]',
            }
        ],
        "feature_audit": [
            {
                "document_id": document_id,
                "severity": "info",
                "stage": "summary",
                "event_type": "fixture",
                "detail": "ok",
            }
        ],
    }
    for name, rows in tables.items():
        pd.DataFrame(rows).to_parquet(root / f"{name}.parquet", index=False)


def test_training_feature_storage_lists_summary_and_detail(tmp_path: Path) -> None:
    _write_feature_fixture(tmp_path)

    summary = training_features.feature_summary(feature_dir=tmp_path)
    listing = training_features.list_training_features(
        status="valid",
        selected="selected",
        publish_year=2024,
        report_type="research_topic",
        query="流动性",
        feature_dir=tmp_path,
    )
    detail = training_features.get_training_feature(
        "mac:article:1", feature_dir=tmp_path
    )

    assert summary["feature_pack_valid"] == 1
    assert listing["total"] == 1
    assert listing["items"][0]["topics"] == ["流动性", "盈利"]
    assert detail["feature_pack"]["document_id"] == "mac:article:1"
    assert detail["conflict_cards"][0]["binding_constraint"] == "信用传导"


def test_training_feature_api_is_read_only_cache_view(
    tmp_path: Path, monkeypatch
) -> None:
    _write_feature_fixture(tmp_path)
    monkeypatch.setattr(training_features, "FEATURE_CACHE_DIR", tmp_path)
    app = FastAPI()
    app.include_router(data_router.router, prefix="/api/data")
    client = TestClient(app)

    summary = client.get("/api/data/training-features/summary")
    listing = client.get(
        "/api/data/training-features",
        params={"status": "valid", "selected": "selected", "q": "盈利"},
    )
    detail = client.get(
        "/api/data/training-features/" + quote("mac:article:1", safe="")
    )

    assert summary.status_code == 200
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert detail.status_code == 200
    assert detail.json()["evidence_items"][0]["indicator"] == "社融"
