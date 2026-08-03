from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.parse import quote

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.backend.routers import data as data_router
from web.backend.storage import mac_reports


def _write_fixture(root: Path) -> None:
    rows = []
    for dataset_type, document_id, title, content, unresolved in (
        ("article", "mac:article:1", "流动性观察", "流动性边际改善。", 0),
        ("report", "mac:report:2", "年度策略展望", "盈利与估值仍有矛盾。", 2),
    ):
        row = {
            "document_id": document_id,
            "document_type": "word" if dataset_type == "article" else "ppt",
            "source_root_id": document_id.rsplit(":", 1)[-1],
            "structure_root_id": (
                "" if dataset_type == "article" else "000000000000901"
            ),
            "report_root_resolution": (
                "" if dataset_type == "article" else "structure"
            ),
            "title": title,
            "source_title": title,
            "title_source": "root_title",
            "subtitle": "",
            "uploader": "researcher",
            "publish_ts": "20260724120000",
            "create_ts": "20260724110000",
            "update_ts": "20260724130000",
            "valid_id": "7",
            "level_id": "1",
            "visible": "1",
            "version": "1",
            "topic_id": "",
            "topic_ids_json": '["000000000000400"]',
            "topic_titles_json": '["市场研究专题"]',
            "topic_relations_json": (
                '[{"relation":"direct_topic_id","resolved":true,'
                '"topic_id":"000000000000400",'
                '"topic_title":"市场研究专题"}]'
            ),
            "content_text": content,
            "body_html_source": ("visual_transcription" if dataset_type == "article" else "none"),
            "body_html_provenance_json": "{}",
            "content_storage_versions_json": ('["v1_component_text"]' if dataset_type == "article" else "[]"),
            "root_content_char_count": len(content),
            "recovered_content_char_count": 0,
            "content_recovery_status": "root_only",
            "content_recovery_methods_json": "[]",
            "support_record_ids_json": "[]",
            "block_count": 2,
            "text_block_count": 2,
            "chart_block_count": 0,
            "unresolved_ref_count": unresolved,
            "content_hash": "a" * 64,
        }
        pd.DataFrame([row]).to_parquet(root / f"{dataset_type}.parquet", index=False)
        rows.append(
            {
                "document_id": document_id,
                "dataset_type": dataset_type,
                "source_root_id": row["source_root_id"],
                "structure_root_id": row["structure_root_id"],
                "report_root_resolution": row["report_root_resolution"],
                "title": title,
                "source_title": title,
                "title_source": "root_title",
                "subtitle": "",
                "uploader": "researcher",
                "publish_ts": row["publish_ts"],
                "update_ts": row["update_ts"],
                "topic_ids_json": row["topic_ids_json"],
                "topic_titles_json": row["topic_titles_json"],
                "topic_relations_json": row["topic_relations_json"],
                "block_count": 2,
                "text_block_count": 2,
                "chart_block_count": 0,
                "unresolved_ref_count": unresolved,
                "content_hash": row["content_hash"],
                "content_storage_versions_json": row["content_storage_versions_json"],
                "root_content_char_count": len(content),
                "recovered_content_char_count": 0,
                "content_recovery_status": "root_only",
                "content_recovery_methods_json": "[]",
                "support_record_ids_json": "[]",
                "content_char_count": len(content),
                "content_preview": content,
            }
        )
    pd.DataFrame(rows).to_parquet(root / "report_replay_index.parquet", index=False)


def test_mac_report_storage_lists_and_reads_detail(tmp_path: Path) -> None:
    _write_fixture(tmp_path)

    listing = mac_reports.list_reports(
        document_type="article",
        uploader="RESEARCHER",
        recovery_status="root_only",
        query="流动性",
        corpus_dir=tmp_path,
    )
    detail = mac_reports.get_report("mac:report:2", corpus_dir=tmp_path)

    assert listing["total"] == 1
    assert listing["items"][0]["document_id"] == "mac:article:1"
    assert listing["items"][0]["source_root_id"] == "1"
    assert listing["items"][0]["quality_status"] == "ok"
    assert listing["items"][0]["content_recovery_status"] == "root_only"
    assert listing["items"][0]["content_storage_versions_json"] == ('["v1_component_text"]')
    topic_listing = mac_reports.list_reports(query="市场研究专题", corpus_dir=tmp_path)
    id_listing = mac_reports.list_reports(query="1", corpus_dir=tmp_path)
    root_listing = mac_reports.list_reports(
        report_root_resolution="structure",
        corpus_dir=tmp_path,
    )
    assert topic_listing["total"] == 2
    assert id_listing["total"] == 1
    assert root_listing["total"] == 1
    assert root_listing["items"][0]["document_id"] == "mac:report:2"
    assert detail["source_root_id"] == "2"
    assert detail["topic_titles_json"] == '["市场研究专题"]'
    assert detail["content_text"] == "盈利与估值仍有矛盾。"
    assert detail["body_html_source"] == "none"
    assert detail["quality_status"] == "warning"


def test_mac_report_api_replays_cache_without_raw_access(tmp_path: Path, monkeypatch) -> None:
    _write_fixture(tmp_path)
    monkeypatch.setattr(mac_reports, "MAC_CORPUS_DIR", tmp_path)
    app = FastAPI()
    app.include_router(data_router.router, prefix="/api/data")
    client = TestClient(app)

    listing = client.get(
        "/api/data/mac-reports",
        params={"document_type": "report", "q": "年度"},
    )
    detail = client.get("/api/data/mac-reports/" + quote("mac:report:2", safe=""))

    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert detail.status_code == 200
    assert detail.json()["title"] == "年度策略展望"


def test_mac_report_detail_uses_safe_body_html_fallback(
    tmp_path: Path,
) -> None:
    _write_fixture(tmp_path)
    article_path = tmp_path / "article.parquet"
    article = pd.read_parquet(article_path)
    article.loc[0, "content_text"] = ""
    article.loc[0, "content_recovery_status"] = "missing"
    article.loc[0, "content_html"] = (
        '<p>原始图片</p><img src="https://assets.example.com/chart-1.png" '
        'alt="图1" title="流动性图表">'
        '<img src="javascript:alert(1)" alt="危险图片">'
    )
    article.loc[0, "body_html"] = (
        "<article><h1>已复原标题</h1><p>第一段正文。</p>"
        '<img src="http://assets.example.com/chart-2.png" alt="图2">'
        '<img src="https://assets.example.com/chart-1.png" alt="重复图">'
        "<script>window.evil = true;</script>"
        "<style>.hidden{display:none}</style><p>第二段正文。</p></article>"
    )
    article.loc[0, "body_html_source"] = "visual_transcription"
    article.to_parquet(article_path, index=False)

    detail = mac_reports.get_report("mac:article:1", corpus_dir=tmp_path)

    assert detail["content_text"] == ("已复原标题\n第一段正文。\n第二段正文。")
    assert detail["content_display_source"] == "body_html_fallback"
    assert detail["body_html_available"] is True
    assert detail["body_html_fallback_used"] is True
    assert detail["quality_status"] == "warning"
    assert "window.evil" not in detail["content_text"]
    assert detail["content_image_count"] == 2
    assert detail["content_images"] == [
        {
            "src": "https://assets.example.com/chart-1.png",
            "alt": "图1",
            "title": "流动性图表",
            "source_html": "content_html",
            "transport_status": "remote",
        },
        {
            "src": "http://assets.example.com/chart-2.png",
            "alt": "图2",
            "title": "",
            "source_html": "body_html",
            "transport_status": "remote",
        },
    ]
    assert "content_html" not in detail
    assert "body_html" not in detail


def test_mac_report_detail_replaces_internal_image_with_local_static_asset(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _write_fixture(tmp_path)
    article_path = tmp_path / "article.parquet"
    article = pd.read_parquet(article_path)
    article.loc[0, "content_html"] = (
        "<p>图表页</p><img "
        'src="http://pmsweb.southernfund.com:8080/'
        'pms-web/commonagent/minio/software/static/chart.svg" '
        'alt="内网图">'
    )
    article.loc[0, "image_block_count"] = 1
    article.loc[0, "source_graph_status"] = "resolved"
    article.loc[0, "replay_issue_types_json"] = "[]"
    article.to_parquet(article_path, index=False)
    payload = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"
    static_root = tmp_path / "static"
    sha256 = hashlib.sha256(payload).hexdigest()
    relative = "software/static/chart.svg"
    asset = static_root / relative
    asset.parent.mkdir(parents=True)
    asset.write_bytes(payload)
    pd.DataFrame(
        [
            {
                "request_id": "request-1",
                "source_values_json": json.dumps(
                    [
                    "http://pmsweb.southernfund.com:8080/"
                    "pms-web/commonagent/minio/software/static/chart.svg"
                    ]
                ),
                "export_status": "success",
                "local_relative_path": relative,
                "content_type": "image/svg+xml",
                "sha256": sha256,
                "bytes": len(payload),
            }
        ]
    ).to_parquet(
        static_root / "mac_static_asset_index.parquet",
        index=False,
    )

    monkeypatch.setattr(mac_reports, "MAC_CORPUS_DIR", tmp_path)
    monkeypatch.setattr(mac_reports, "MAC_STATIC_ROOT", static_root)
    monkeypatch.setattr(
        mac_reports,
        "MAC_STATIC_INDEX",
        static_root / "mac_static_asset_index.parquet",
    )
    app = FastAPI()
    app.include_router(data_router.router, prefix="/api/data")
    client = TestClient(app)

    response = client.get(
        "/api/data/mac-reports/" + quote("mac:article:1", safe="")
    )

    assert response.status_code == 200
    detail = response.json()
    assert detail["content_image_count"] == 1
    image = detail["content_images"][0]
    assert image["src"] == f"/api/data/mac-static/{relative}"
    assert image["source_path"].endswith("/software/static/chart.svg")
    assert image["transport_status"] == "local_static"
    asset_response = client.get(image["src"])
    assert asset_response.status_code == 200
    assert asset_response.content == payload
    assert asset_response.headers["x-content-type-options"] == "nosniff"
    assert asset_response.headers["etag"] == f'"{sha256}"'
    assert client.get("/api/data/mac-static/../secret.txt").status_code == 404


def test_mac_report_detail_appends_custom_chart_cover_and_counts_pending(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _write_fixture(tmp_path)
    report_path = tmp_path / "report.parquet"
    report = pd.read_parquet(report_path)
    report.loc[0, "content_text"] = ""
    report.loc[0, "structure_root_id"] = "000000000000901"
    report.loc[0, "report_root_resolution"] = "structure"
    report.loc[0, "text_block_count"] = 0
    report.loc[0, "chart_block_count"] = 2
    report.loc[0, "image_block_count"] = 0
    report.to_parquet(report_path, index=False)

    chart_id = "000200000000044"
    pending_chart_id = "000200000000045"
    available_source = (
        "static/image/chart/cover/cover_chart_200000000044_0.png"
    )
    pending_source = (
        "static/image/chart/cover/cover_chart_200000000045_0.png"
    )
    pd.DataFrame(
        [
            {
                "document_id": "mac:report:2",
                "block_type": "chart_custom",
                "source_row_id": chart_id,
                "order_path": "000001",
            },
            {
                "document_id": "mac:report:2",
                "block_type": "chart_custom",
                "source_row_id": pending_chart_id,
                "order_path": "000002",
            },
        ]
    ).to_parquet(tmp_path / "blocks.parquet", index=False)
    pd.DataFrame(
        [
            {
                "request_id": "cover-available",
                "document_ids_json": '["mac:report:2"]',
                "reference_kinds_json": '["custom_chart_cover"]',
                "source_values_json": json.dumps([available_source]),
                "fetch_url": available_source,
                "canonical_locator": f"minio://software/{available_source}",
                "source_scope": "internal",
                "custom_chart_ids_json": json.dumps([chart_id]),
                "image_ids_json": "[]",
            },
            {
                "request_id": "cover-pending",
                "document_ids_json": '["mac:report:2"]',
                "reference_kinds_json": '["custom_chart_cover"]',
                "source_values_json": json.dumps([pending_source]),
                "fetch_url": pending_source,
                "canonical_locator": f"minio://software/{pending_source}",
                "source_scope": "internal",
                "custom_chart_ids_json": json.dumps([pending_chart_id]),
                "image_ids_json": "[]",
            },
        ]
    ).to_parquet(tmp_path / "static_asset_inventory.parquet", index=False)

    payload = b"\x89PNG\r\n\x1a\ncover"
    static_root = tmp_path / "static"
    relative = f"software/{available_source}"
    asset = static_root / relative
    asset.parent.mkdir(parents=True)
    asset.write_bytes(payload)
    sha256 = hashlib.sha256(payload).hexdigest()
    pd.DataFrame(
        [
            {
                "request_id": "cover-available",
                "source_values_json": json.dumps([available_source]),
                "export_status": "success",
                "local_relative_path": relative,
                "content_type": "image/png",
                "sha256": sha256,
                "bytes": len(payload),
            }
        ]
    ).to_parquet(
        static_root / "mac_static_asset_index.parquet",
        index=False,
    )

    monkeypatch.setattr(mac_reports, "MAC_STATIC_ROOT", static_root)
    monkeypatch.setattr(
        mac_reports,
        "MAC_STATIC_INDEX",
        static_root / "mac_static_asset_index.parquet",
    )

    detail = mac_reports.get_report("mac:report:2", corpus_dir=tmp_path)

    assert detail["structure_root_id"] == "000000000000901"
    assert detail["report_root_resolution"] == "structure"
    assert detail["content_image_count"] == 1
    assert detail["content_image_reference_count"] == 2
    assert detail["content_image_unavailable_count"] == 1
    assert detail["quality_status"] == "visual"
    assert detail["content_images"][0]["source_html"] == (
        "custom_chart_cover"
    )
    assert detail["content_images"][0]["source_chart_id"] == chart_id
    assert detail["content_images"][0]["src"] == (
        f"/api/data/mac-static/{relative}"
    )


def test_mac_report_api_handles_empty_null_typed_image_dataset(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _write_fixture(tmp_path)
    article_path = tmp_path / "article.parquet"
    article = pd.read_parquet(article_path)
    article.loc[0, "content_html"] = (
        '<img src="http://internal.example/pending.png" alt="待导入图片">'
    )
    article.to_parquet(article_path, index=False)
    pd.DataFrame(
        columns=[
            "dataset_image_id",
            "dataset_payload_valid",
            "dataset_static_relative_path",
            "v_path",
        ]
    ).to_parquet(tmp_path / "image.parquet", index=False)
    monkeypatch.setattr(mac_reports, "MAC_CORPUS_DIR", tmp_path)
    app = FastAPI()
    app.include_router(data_router.router, prefix="/api/data")
    client = TestClient(app)

    response = client.get(
        "/api/data/mac-reports/" + quote("mac:article:1", safe="")
    )

    assert response.status_code == 200
    detail = response.json()
    assert detail["content_image_count"] == 1
    assert detail["content_images"][0]["src"] == (
        "http://internal.example/pending.png"
    )
