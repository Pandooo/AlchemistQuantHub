from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.backend.routers import data as data_router
from web.backend.storage import professional_phrases


def _write_phrase_fixture(root: Path) -> None:
    (root / "checkpoints" / "DeepSeek-V4-Flash").mkdir(parents=True)
    (root / "checkpoints" / "DeepSeek-V4-Flash" / "batch-1.json").write_text(
        json.dumps(
            {
                "status": "valid",
                "attempts": [
                    {
                        "provider_ok": True,
                        "kind": "initial",
                        "errors": ["line 1: surface_not_bound"],
                    },
                    {"provider_ok": True, "kind": "schema", "errors": []},
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "checkpoints" / "DeepSeek-V4-Flash" / "batch-2.json").write_text(
        json.dumps(
            {
                "status": "failed",
                "attempts": [
                    {"provider_ok": False, "kind": "provider"},
                    {"provider_ok": False, "kind": "provider"},
                ],
            }
        ),
        encoding="utf-8",
    )
    (
        root
        / "checkpoints"
        / "DeepSeek-V4-Flash"
        / "recursive-child.json"
    ).write_text(
        json.dumps(
            {
                "batch_id": "recursive-child",
                "status": "valid",
                "split_depth": 1,
                "attempts": [
                    {
                        "provider_ok": True,
                        "kind": "initial",
                        "errors": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "checkpoints" / "Kimi-K3").mkdir(parents=True)
    (root / "checkpoints" / "Kimi-K3" / "batch-2.json").write_text(
        json.dumps(
            {
                "batch_id": "batch-2",
                "status": "valid",
                "attempts": [
                    {
                        "provider_ok": True,
                        "kind": "initial",
                        "errors": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "checkpoints" / "evaluate" / "GLM-5.2").mkdir(parents=True)
    (
        root
        / "checkpoints"
        / "evaluate"
        / "GLM-5.2"
        / "evaluation-1.json"
    ).write_text(
        '{"status":"valid"}',
        encoding="utf-8",
    )
    (root / "run_state.json").write_text(
        json.dumps(
            {
                "status": "complete",
                "pipeline_version": "professional_phrase_pipeline.v2",
                "model": "DeepSeek-V4-Flash",
                "fallback_model": "Kimi-K3",
                "selected_documents": 2,
                "initial_batches": 2,
                "started_at": "2026-07-28T00:00:00+08:00",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (root / "asset_run_state.json").write_text(
        '{"status":"complete"}', encoding="utf-8"
    )
    (root / "run_metrics.json").write_text(
        json.dumps(
            {
                "candidate_occurrences": 3,
                "failed_batches": 0,
                "unresolved_saturated_batches": [],
            }
        ),
        encoding="utf-8",
    )
    (root / "asset_metrics.json").write_text(
        json.dumps(
            {
                "phrase_groups": 2,
                "completed_at": "2026-07-28T01:00:00+08:00",
            }
        ),
        encoding="utf-8",
    )
    pd.DataFrame(
        [
            {
                "document_id": "mac:article:1",
                "coverage_status": "eligible",
                "selected_for_run": True,
            },
            {
                "document_id": "mac:report:2",
                "coverage_status": "missing_content",
                "selected_for_run": False,
            },
        ]
    ).to_parquet(root / "document_manifest.parquet", index=False)
    pd.DataFrame(
        [{"batch_id": "batch-1"}, {"batch_id": "batch-2"}]
    ).to_parquet(
        root / "initial_batch_plan.parquet", index=False
    )
    pd.DataFrame(
        [
            {
                "phrase_id": "phr_asset",
                "normalized_phrase": "资产荒",
                "phrase_type": "jargon",
                "asset_decision": "accepted_jargon",
                "support_state": "cross_author_repeated",
                "document_count": 3,
                "author_count": 2,
                "occurrence_count": 3,
                "pit_blocked_occurrence_count": 0,
                "first_seen_ts": "2016-01-01T00:00:00",
                "last_seen_ts": "2020-01-01T00:00:00",
                "meaning_in_context": "资金追逐稀缺优质资产的配置状态",
                "use_when": "低利率且优质资产供给不足时",
                "do_not_use_when": "资产供给充足且利率上行时",
                "inference": "市场配置压力",
                "evaluation_reason": "机制含义稳定",
                "surface_forms_json": '["资产荒", "“资产荒”"]',
                "categories_predicted_json": '["B"]',
                "source_occurrence_ids_json": '["o1", "o2", "o3"]',
                "evidence_json": json.dumps(
                    [
                        {
                            "occurrence_id": "o1",
                            "document_id": "mac:article:1",
                            "title": "资产配置报告",
                            "uploader": "researcher",
                            "publish_ts": "2016-01-01T00:00:00",
                            "surface_text": "资产荒",
                            "context": "资产荒的大背景没有改变。",
                            "pit_eligible": True,
                        }
                    ],
                    ensure_ascii=False,
                ),
            },
            {
                "phrase_id": "phr_reject",
                "normalized_phrase": "宏观经济",
                "phrase_type": "reject",
                "asset_decision": "rejected",
                "support_state": "single_observation",
                "document_count": 1,
                "author_count": 1,
                "occurrence_count": 1,
                "pit_blocked_occurrence_count": 0,
                "first_seen_ts": "2019-01-01T00:00:00",
                "last_seen_ts": "2019-01-01T00:00:00",
                "meaning_in_context": "",
                "use_when": "",
                "do_not_use_when": "",
                "inference": "",
                "evaluation_reason": "普通金融名词",
                "surface_forms_json": '["宏观经济"]',
                "categories_predicted_json": '["B"]',
                "source_occurrence_ids_json": '["o4"]',
                "evidence_json": "[]",
            },
        ]
    ).to_parquet(root / "professional_phrase_assets.parquet", index=False)


def test_professional_phrase_storage_summary_list_and_detail(
    tmp_path: Path,
) -> None:
    _write_phrase_fixture(tmp_path)

    summary = professional_phrases.phrase_summary(phrase_dir=tmp_path)
    listing = professional_phrases.list_professional_phrases(
        decision="accepted",
        phrase_type="jargon",
        support_state="cross_author_repeated",
        query="低利率",
        phrase_dir=tmp_path,
    )
    detail = professional_phrases.get_professional_phrase(
        "phr_asset", phrase_dir=tmp_path
    )

    assert summary["checkpoint_count"] == 2
    assert summary["checkpoint_total_count"] == 2
    assert summary["checkpoint_failed_count"] == 0
    assert summary["checkpoint_provider_retry_batches"] == 1
    assert summary["checkpoint_schema_retry_batches"] == 1
    assert summary["checkpoint_models"]["DeepSeek-V4-Flash"]["valid"] == 1
    assert summary["checkpoint_models"]["DeepSeek-V4-Flash"]["failed"] == 1
    assert summary["checkpoint_models"]["Kimi-K3"]["valid"] == 1
    assert summary["candidate_occurrences"] == 3
    assert summary["accepted"] == 1
    assert summary["rejected"] == 1
    assert listing["total"] == 1
    assert listing["items"][0]["surface_forms"] == ["资产荒", "“资产荒”"]
    assert detail["evidence"][0]["document_id"] == "mac:article:1"
    assert detail["decision_family"] == "accepted"


def test_professional_phrase_api_is_read_only_cache_view(
    tmp_path: Path, monkeypatch
) -> None:
    _write_phrase_fixture(tmp_path)
    monkeypatch.setattr(
        professional_phrases, "PHRASE_CACHE_DIR", tmp_path
    )
    app = FastAPI()
    app.include_router(data_router.router, prefix="/api/data")
    client = TestClient(app)

    summary = client.get("/api/data/professional-phrases/summary")
    listing = client.get(
        "/api/data/professional-phrases",
        params={"decision": "accepted", "q": "资产"},
    )
    detail = client.get("/api/data/professional-phrases/phr_asset")

    assert summary.status_code == 200
    assert summary.json()["asset_status"] == "complete"
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert detail.status_code == 200
    assert detail.json()["use_when"] == "低利率且优质资产供给不足时"
