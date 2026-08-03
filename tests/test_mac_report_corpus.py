from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import pandas as pd

from agent.skills.data.mkt.scripts import (
    mac_export,
    mac_static_export,
    mkt_export,
    mkt_import,
)
from agent.skills.data.mkt.scripts.mac_raw_partition import (
    partition_mac_source,
    read_table,
)
from agent.skills.data.mkt.scripts.mac_report_corpus import (
    MacReportCorpusBuilder,
    decode_text_content,
    extract_card_refs,
    extract_chart_refs,
    extract_image_refs,
    load_article_body_html_enrichments,
    write_corpus,
)
from agent.skills.data.mkt.scripts.mac_topic_from_md import (
    EXPECTED_COLUMNS as TOPIC_COLUMNS,
)
from agent.skills.data.mkt.scripts.mac_topic_from_md import (
    parse_topic_markdown,
)


def _sid(value: int) -> str:
    return f"{value:015d}"


def _b64(html: str) -> str:
    return base64.b64encode(html.encode("utf-8")).decode("ascii")


def _synthetic_tables() -> dict[str, pd.DataFrame]:
    article_id = _sid(101)
    unpublished_article_id = _sid(102)
    report_id = _sid(201)
    article_text_component = _sid(301)
    article_chart_component = _sid(302)
    ppt_text_component = _sid(303)
    article_text_id = _sid(401)
    ppt_text_id = _sid(402)
    article_body_text_id = _sid(403)
    custom_chart_id = _sid(501)
    source_chart_id = _sid(601)
    filter_id = _sid(701)
    control_id = _sid(801)
    structure_root_id = _sid(901)
    structure_page_id = _sid(902)
    article_topic_id = _sid(1001)
    report_topic_id = _sid(1002)

    return {
        "article": pd.DataFrame(
            [
                {
                    "v_id": article_id,
                    "v_valid_id": "000000000000007",
                    "v_level_id": "000000000000004",
                    "v_visible": "1",
                    "v_title": "Word报告",
                    "v_publish_time": "2021-07-25T10:24:43",
                    "v_create_time": "2021-07-25T09:00:00",
                    "v_update_time": "2021-07-25T10:30:00",
                    "v_uploader": "researcher",
                    "v_version": "1",
                    "v_parent_id": None,
                    "v_topic_id": article_topic_id,
                    "v_signature": None,
                    "v_abstract_id": None,
                    "v_body_id": article_body_text_id,
                    "v_body_html": None,
                    "v_custom_ids": None,
                },
                {
                    "v_id": unpublished_article_id,
                    "v_valid_id": "000000000000001",
                    "v_level_id": "000000000000001",
                    "v_visible": "1",
                    "v_title": "编辑中报告",
                    "v_publish_time": None,
                },
            ]
        ),
        "article_body": pd.DataFrame(
            [
                {
                    "v_article_id": article_id,
                    "v_component_id": article_text_component,
                    "v_order": "0",
                    "v_index": "0",
                },
                {
                    "v_article_id": article_id,
                    "v_component_id": article_chart_component,
                    "v_order": "1",
                    "v_index": "1",
                },
            ]
        ),
        "report": pd.DataFrame(
            [
                {
                    "v_id": report_id,
                    "v_valid_id": "000000000000008",
                    "v_level_id": "000000000000002",
                    "v_visible": "1",
                    "v_structure_root_id": structure_root_id,
                    "v_title": "PPT报告",
                    "v_sub_title": "副标题",
                    "v_publish_time": "2022-01-01T12:00:00",
                    "v_create_time": "2022-01-01T10:00:00",
                    "v_update_time": "2022-01-01T12:01:00",
                    "v_uploader": "researcher",
                    "v_version": "1",
                    "v_parent_id": None,
                    "v_topic_id": None,
                    "v_signature": None,
                }
            ]
        ),
        "structure": pd.DataFrame(
            [
                {
                    "v_id": structure_root_id,
                    "v_parent_id": None,
                    "v_component_id": None,
                    "v_text_id": None,
                    "v_index": "0",
                    "v_title": None,
                    "v_type": "cover",
                },
                {
                    "v_id": structure_page_id,
                    "v_parent_id": structure_root_id,
                    "v_component_id": ppt_text_component,
                    "v_text_id": None,
                    "v_index": "1",
                    "v_title": "页面标题",
                    "v_type": "page",
                },
            ]
        ),
        "component": pd.DataFrame(
            [
                {
                    "v_id": article_text_component,
                    "v_item_id": article_text_id,
                    "v_app_id": "000000000000008",
                    "v_is_custom": "0",
                },
                {
                    "v_id": article_chart_component,
                    "v_item_id": custom_chart_id,
                    "v_app_id": "000000000000002",
                    "v_is_custom": "1",
                },
                {
                    "v_id": ppt_text_component,
                    "v_item_id": ppt_text_id,
                    "v_app_id": "000000000000008",
                    "v_is_custom": "0",
                },
            ]
        ),
        "text": pd.DataFrame(
            [
                {
                    "v_id": article_text_id,
                    "v_content": _b64(f'<p>Word正文</p><span data-card-id="{custom_chart_id}"></span>'),
                },
                {"v_id": ppt_text_id, "v_content": _b64("<p>PPT正文</p>")},
                {
                    "v_id": article_body_text_id,
                    "v_content": _b64("<p>V_BODY_ID直接正文</p>"),
                },
            ]
        ),
        "chart": pd.DataFrame(
            [
                {
                    "v_id": source_chart_id,
                    "v_title": "原图",
                    "v_filter_id": filter_id,
                    "v_resource_code": "result = 1",
                    "v_visualization": "setOptions({})",
                }
            ]
        ),
        "chart_custom": pd.DataFrame(
            [
                {
                    "v_id": custom_chart_id,
                    "v_parent_id": source_chart_id,
                    "v_title": "镜像图",
                    "v_filter_id": filter_id,
                    "v_resource_code": "result = 1",
                    "v_visualization": "setOptions({})",
                }
            ]
        ),
        "filter": pd.DataFrame([{"v_id": filter_id, "v_title": "筛选器"}]),
        "filter_control": pd.DataFrame([{"v_filter_id": filter_id, "v_control_id": control_id, "v_order": "0"}]),
        "control": pd.DataFrame([{"v_id": control_id, "v_title": "截止日", "v_resource_code": "result = {}"}]),
        "topic": pd.DataFrame(
            [
                {
                    "v_id": article_topic_id,
                    "v_title": "市场异动点评",
                    "v_visible": "1",
                    "v_valid_id": "8",
                    "v_level_id": "1",
                },
                {
                    "v_id": report_topic_id,
                    "v_title": "年度策略专题",
                    "v_visible": "1",
                    "v_valid_id": "8",
                    "v_level_id": "1",
                },
            ]
        ),
        "topic_item": pd.DataFrame(
            [
                {
                    "v_topic_id": article_topic_id,
                    "v_item_id": article_id,
                    "v_app_id": "000000000000003",
                    "v_priority": "0",
                },
                {
                    "v_topic_id": report_topic_id,
                    "v_item_id": report_id,
                    "v_app_id": "000000000000006",
                    "v_priority": "0",
                },
            ]
        ),
        "image": pd.DataFrame(
            columns=[
                "v_id",
                "v_path",
            ]
        ),
    }


def test_mac_export_owns_all_report_tables_and_mkt_export_has_none() -> None:
    expected = {
        "mac_article",
        "mac_article_body",
        "mac_report",
        "mac_structure",
        "mac_component",
        "mac_text",
        "mac_chart",
        "mac_chart_custom",
        "mac_filter",
        "mac_filter_control",
        "mac_control",
        "mac_topic",
        "mac_topic_item",
        "mac_image",
    }
    assert expected == set(mac_export.DATASETS)
    assert not any(key.startswith("mac_") for key in mkt_export.DATASETS)
    article_sql = mac_export.DATASETS["mac_article"]["sql_fn"]()
    assert "MAC.T_MAC_APP_ARTICLE" in article_sql
    assert "V_VISIBLE = '1'" not in article_sql
    structure = mac_export.DATASETS["mac_structure"]
    structure_sql = structure["sql_fn"]()
    assert structure["source_table"] == "MAC.T_MAC_APP_ITEM_STRUCTURE"
    assert "FROM MAC.T_MAC_APP_ITEM_STRUCTURE S" in structure_sql
    assert "FROM MAC.T_MAC_APP_STRUCTURE S" not in structure_sql
    assert "ORDER BY A.V_ID" in article_sql
    article_body_sql = mac_export.DATASETS["mac_article_body"]["sql_fn"]()
    assert "WHERE 1 = 1" in article_body_sql
    structure_sql = mac_export.DATASETS["mac_structure"]["sql_fn"]()
    assert "START WITH" not in structure_sql
    report_sql = mac_export.DATASETS["mac_report"]["sql_fn"]()
    assert "V_VISIBLE = '1'" in report_sql
    assert "THEN TO_NUMBER(TRIM(R.V_VALID_ID))" in report_sql
    assert "END >= 7" in report_sql
    assert "THEN TO_NUMBER(TRIM(R.V_LEVEL_ID))" in report_sql
    assert "END <= 4" in report_sql
    topic_sql = mac_export.DATASETS["mac_topic"]["sql_fn"]()
    assert "MAC.T_MAC_APP_TOPIC" in topic_sql
    topic_item_sql = mac_export.DATASETS["mac_topic_item"]["sql_fn"]()
    assert "MAC.T_MAC_APP_TOPIC_ITEM" in topic_item_sql
    image_sql = mac_export.DATASETS["mac_image"]["sql_fn"](
        "2026-07-01T00:00:00",
        "2026-07-02T00:00:00",
    )
    assert "MAC.T_MAC_APP_IMAGE" in image_sql
    assert "I.V_UPDATE_TIME" in image_sql


def test_mac_static_inventory_deduplicates_article_and_custom_chart() -> None:
    absolute = (
        "http://pmsweb.southernfund.com:8080/"
        "pms-web/commonagent/minio/software/static/image/page.png"
    )
    article = pd.DataFrame(
        [
            {
                "document_id": "mac:article:1",
                "content_html": f'<img src="{absolute}">',
                "body_html": '<img src="static/image/page.png">',
            }
        ]
    )
    chart_id = "000200000178457"
    inventory = mac_static_export.build_static_asset_inventory(
        article,
        pd.DataFrame([{"v_id": chart_id}]),
    )

    assert len(inventory) == 2
    page = inventory.loc[
        inventory["object_key"].eq("static/image/page.png")
    ].iloc[0]
    cover = inventory.loc[
        inventory["reference_kinds_json"].str.contains(
            "custom_chart_cover", regex=False
        )
    ].iloc[0]
    assert page["reference_count"] == 2
    assert cover["object_key"].endswith(
        "cover_chart_200000178457_0.png"
    )
    assert extract_chart_refs(
        '<table chart-id="200000178457"></table>'
    ) == [chart_id]


def test_sharded_snapshot_writes_independent_parquet_parts(tmp_path: Path, monkeypatch) -> None:
    chunks = iter(
        [
            pd.DataFrame({"V_ID": [_sid(1)], "V_CONTENT": [None]}),
            pd.DataFrame({"V_ID": [_sid(2)], "V_CONTENT": ["CLOB"]}),
        ]
    )
    monkeypatch.setattr(mac_export.pd, "read_sql", lambda *args, **kwargs: chunks)
    dataset = {
        "sql_fn": lambda: "SELECT * FROM MAC.TEST",
        "path": "mac/test",
        "chunksize": 1,
        "min_rows": 2,
    }

    results, failures = mac_export.export_snapshot_sharded(object(), "mac_test", dataset, tmp_path)

    assert failures == []
    assert [rows for _, rows in results] == [1, 1]
    assert (tmp_path / "mac/test/part_00000.parquet").exists()
    assert (tmp_path / "mac/test/part_00001.parquet").exists()


def test_mac_connection_config_is_independent_and_required(tmp_path: Path, monkeypatch) -> None:
    config_path = tmp_path / "mac.json"
    config_path.write_text(
        """
{
  "user": "mac_user",
  "password": "secret",
  "host": "mac-db.internal",
  "port": 1522,
  "service_name": "macsvc"
}
""".strip(),
        encoding="utf-8",
    )
    monkeypatch.setenv("MAC_ORACLE_HOST", "ignored-env-host")
    config = mac_export.resolve_connection_config(config_path)

    assert config["host"] == "mac-db.internal"
    assert config["port"] == 1522
    assert "secret" not in mac_export.connection_descriptor(config)
    mac_export.validate_connection_config(config)

    monkeypatch.delenv("MAC_ORACLE_HOST")
    monkeypatch.delenv("MAC_ORACLE_USER", raising=False)
    monkeypatch.delenv("MAC_ORACLE_PASSWORD", raising=False)
    monkeypatch.delenv("MAC_ORACLE_SERVICE_NAME", raising=False)
    try:
        mac_export.validate_connection_config({"port": 1521})
    except ValueError as exc:
        assert "MAC 连接配置不完整" in str(exc)
    else:
        raise AssertionError("缺失 MAC 连接配置时应失败")


def test_mkt_import_detects_mac_export_package(tmp_path: Path) -> None:
    part = tmp_path / "mac_export.part001.bin"
    part.write_bytes(b"sample")

    parts, mode, prefix = mkt_import.find_parts(tmp_path, None)

    assert parts == [part]
    assert mode == "parts"
    assert prefix == "mac_export"


def test_mac_package_manifest_is_redacted_and_importable(tmp_path: Path) -> None:
    staging = tmp_path / "staging"
    parquet = staging / "mac/article/part_00000.parquet"
    parquet.parent.mkdir(parents=True)
    pd.DataFrame({"v_id": [_sid(1)]}).to_parquet(parquet, index=False)
    manifest = mac_export.create_manifest(
        staging,
        [("mac/article/part_00000.parquet", 1)],
        ["mac_article"],
        source="MAC Oracle (mac-db.internal:1522/macsvc)",
    )
    assert manifest["package_kind"] == "mac"
    assert manifest["datasets_exported"] == ["mac_article"]
    assert manifest["tables"] == {"mac_article": "MAC.T_MAC_APP_ARTICLE"}
    assert "static_assets" not in manifest
    assert all(item.get("kind") == "parquet" for item in manifest["files"])
    assert "secret" not in (staging / "manifest.json").read_text(encoding="utf-8")

    packages = mac_export.package_and_split(staging, tmp_path / "packages", max_bytes=10_000_000)
    assert [path.name for path in packages] == ["mac_export.tar.gz"]

    extracted = mkt_import.extract(packages[0], tmp_path / "extract")
    assert extracted.name == "mac_export"
    assert (extracted / "mac/article/part_00000.parquet").exists()
    imported_manifest = mkt_import.verify_manifest(extracted)
    assert imported_manifest is not None
    assert imported_manifest["package_kind"] == "mac"


def test_decode_and_card_reference_are_lossless() -> None:
    chart_id = _sid(501)
    html = f'<p>中文正文</p><span data-card-id="{chart_id}"></span>'
    decoded, status = decode_text_content(_b64(html))
    assert status == "ok"
    assert decoded == html
    assert extract_card_refs(decoded) == [chart_id]


def test_article_visual_transcription_enriches_body_html_with_provenance() -> None:
    tables = _synthetic_tables()
    article_id = tables["article"].iloc[0]["v_id"]
    article_text_id = tables["text"].iloc[0]["v_id"]
    image_urls = [
        "https://example.test/page-01.png",
        "https://example.test/page-02.png",
    ]
    image_html = "".join(f'<img src="{url}">' for url in image_urls)
    tables["text"].loc[
        tables["text"]["v_id"].eq(article_text_id),
        "v_content",
    ] = _b64(image_html)
    tables["article"].loc[
        tables["article"]["v_id"].eq(article_id),
        "v_body_id",
    ] = None
    body_html = "<article><h1>Word报告</h1><p>逐页视觉复原后的详细正文。</p></article>"
    enrichment = {
        "schema_version": "mac_article_body_html_enrichment.v1",
        "article_id": article_id,
        "document_id": f"mac:article:{article_id}",
        "source_text_id": article_text_id,
        "title": "Word报告",
        "source_image_count": 2,
        "source_image_urls": image_urls,
        "body_html": body_html,
        "body_text": "Word报告 逐页视觉复原后的详细正文。",
        "body_html_sha256": hashlib.sha256(body_html.encode("utf-8")).hexdigest(),
        "review_status": "page_by_page_reviewed",
    }

    builder = MacReportCorpusBuilder(
        tables,
        article_body_html_enrichments={article_id: enrichment},
    )
    documents, blocks, _, audit = builder.build()
    article = documents.loc[documents["source_root_id"].eq(article_id)].iloc[0]

    assert article["body_html"] == body_html
    assert article["body_html_source"] == "visual_transcription"
    assert "逐页视觉复原后的详细正文" in article["content_text"]
    assert article["content_html"].count("<img") == 2
    assert article["content_recovery_status"] == "support_recovered"
    assert "article_body_html_visual_transcription" in (article["content_recovery_methods_json"])
    assert json.loads(article["root_metadata_json"])["v_body_html"] is None
    assert "body_html_enrichment" in set(blocks["block_type"])
    assert "article_body_html_enrichment" in set(audit["event_type"])
    assert not audit["event_type"].eq("article_body_html_enrichment_rejected").any()


def test_article_visual_transcription_manifest_is_hash_bound(
    tmp_path: Path,
) -> None:
    body_html = "<article><p>图片复原正文</p></article>"
    html_path = tmp_path / "mac_article_000000000000101.html"
    html_path.write_text(body_html, encoding="utf-8")
    digest = hashlib.sha256(body_html.encode("utf-8")).hexdigest()
    manifest = {
        "schema_version": "mac_article_body_html_enrichment.v1",
        "article_id": _sid(101),
        "source_text_id": _sid(401),
        "body_html_file": html_path.name,
        "body_html_sha256": digest,
        "source_image_count": 1,
        "source_image_urls": ["https://example.test/page.png"],
    }
    manifest_path = tmp_path / "mac_article_000000000000101.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )

    loaded = load_article_body_html_enrichments(tmp_path)

    assert loaded[_sid(101)]["body_html"] == body_html
    assert loaded[_sid(101)]["body_html_sha256"] == digest
    assert extract_image_refs('<img src="a.png"><IMG src="b.png">') == ["a.png", "b.png"]


def test_mac_builder_joins_word_and_ppt_with_app_id_protocol() -> None:
    builder = MacReportCorpusBuilder(_synthetic_tables())
    documents, blocks, edges, audit = builder.build()
    article, report, chart = builder.build_primary_datasets(documents, blocks)

    assert set(documents["document_type"]) == {"word", "ppt"}
    assert len(documents) == 2
    assert len(article) == 1
    assert len(report) == 1
    assert len(chart) == 2
    assert set(chart["dataset_chart_type"]) == {"chart", "chart_custom"}
    assert chart["dataset_payload_hash"].str.len().eq(64).all()
    word = documents.loc[documents["document_type"] == "word"].iloc[0]
    ppt = documents.loc[documents["document_type"] == "ppt"].iloc[0]
    assert "Word正文" in word["content_text"]
    assert "V_BODY_ID直接正文" in word["content_text"]
    assert "v1_component_text" in word["content_storage_versions_json"]
    assert "v3_inline_text" in word["content_storage_versions_json"]
    assert "PPT正文" in ppt["content_text"]
    assert "页面标题" in ppt["content_text"]
    assert word["title"] == "Word报告"
    assert word["title_source"] == "root_title"
    assert word["topic_ids_json"] == f'["{_sid(1001)}"]'
    assert "市场异动点评" in word["topic_titles_json"]
    assert "direct_topic_id" in word["topic_relations_json"]
    assert "topic_item_membership" in word["topic_relations_json"]
    assert "年度策略专题" in ppt["topic_titles_json"]

    assert {"text", "chart_custom", "heading"} <= set(blocks["block_type"])
    assert {
        "html_data_card",
        "copyfrom",
        "contains_control",
        "direct_topic_id",
        "topic_item_membership",
    } <= set(edges["relation"])
    assert not audit["event_type"].isin(["unresolved_item", "ambiguous_item"]).any()


def test_item_structure_replays_explicit_app_id_protocol() -> None:
    tables = _synthetic_tables()
    root_id = tables["report"].iloc[0]["v_structure_root_id"]
    ppt_component_id = _sid(303)
    ppt_text_id = _sid(402)
    custom_chart_id = _sid(501)
    tables["structure"] = pd.DataFrame(
        [
            {
                "v_id": root_id,
                "v_parent_id": None,
                "v_item_id": None,
                "v_app_id": None,
                "v_index": "0",
                "v_title": None,
                "v_type": "cover",
            },
            {
                "v_id": _sid(902),
                "v_parent_id": root_id,
                "v_item_id": ppt_component_id,
                "v_app_id": "000000000000007",
                "v_index": "1",
                "v_title": "组件页",
                "v_type": "page",
            },
            {
                "v_id": _sid(903),
                "v_parent_id": root_id,
                "v_item_id": ppt_text_id,
                "v_app_id": "000000000000008",
                "v_index": "2",
                "v_title": "直接文本页",
                "v_type": "comp",
            },
            {
                "v_id": _sid(904),
                "v_parent_id": root_id,
                "v_item_id": custom_chart_id,
                "v_app_id": "000000000000002",
                "v_index": "3",
                "v_title": "图表页",
                "v_type": "comp",
            },
        ]
    )

    builder = MacReportCorpusBuilder(tables)
    documents, blocks, edges, audit = builder.build()
    ppt = documents.loc[documents["document_type"] == "ppt"].iloc[0]

    assert builder.structure_schema == "item_structure"
    assert "PPT正文" in ppt["content_text"]
    assert {"app_7_component", "app_8_text", "app_2_chart"} <= set(edges["relation"])
    assert "MAC.T_MAC_APP_ITEM_STRUCTURE" in set(edges["source_table"])
    assert "chart_custom" in set(blocks["block_type"])
    assert not audit["event_type"].isin(
        ["unknown_structure_app", "unresolved_item", "ambiguous_item"]
    ).any()


def test_mixed_structure_snapshot_dispatches_each_row_by_its_schema() -> None:
    tables = _synthetic_tables()
    root_id = tables["report"].iloc[0]["v_structure_root_id"]
    ppt_text_id = _sid(402)
    tables["structure"] = pd.concat(
        [
            tables["structure"],
            pd.DataFrame(
                [
                    {
                        "v_id": _sid(905),
                        "v_parent_id": root_id,
                        "v_item_id": ppt_text_id,
                        "v_app_id": "000000000000008",
                        "v_index": "2",
                        "v_title": "新版直接文本页",
                        "v_type": "comp",
                    }
                ]
            ),
        ],
        ignore_index=True,
    )

    builder = MacReportCorpusBuilder(tables)
    documents, _, edges, audit = builder.build()
    ppt = documents.loc[documents["document_type"] == "ppt"].iloc[0]

    assert builder.structure_schema == "mixed_structure"
    assert "PPT正文" in ppt["content_text"]
    assert {"contains_component", "app_8_text"} <= set(edges["relation"])
    assert {
        "MAC.T_MAC_APP_STRUCTURE",
        "MAC.T_MAC_APP_ITEM_STRUCTURE",
    } <= set(edges["source_table"])
    assert not audit["event_type"].isin(
        ["unknown_structure_app", "unresolved_item", "ambiguous_item"]
    ).any()


def test_item_structure_historical_image_app_ids_are_explicit() -> None:
    tables = _synthetic_tables()
    root_id = tables["report"].iloc[0]["v_structure_root_id"]
    image_14 = _sid(714)
    image_22 = _sid(722)
    tables["structure"] = pd.DataFrame(
        [
            {
                "v_id": root_id,
                "v_parent_id": None,
                "v_item_id": None,
                "v_app_id": None,
                "v_index": "0",
                "v_title": None,
                "v_type": "cover",
            },
            {
                "v_id": _sid(914),
                "v_parent_id": root_id,
                "v_item_id": image_14,
                "v_app_id": "000000000000014",
                "v_index": "1",
                "v_title": None,
                "v_type": "comp",
            },
            {
                "v_id": _sid(922),
                "v_parent_id": root_id,
                "v_item_id": image_22,
                "v_app_id": "000000000000022",
                "v_index": "2",
                "v_title": None,
                "v_type": "comp",
            },
        ]
    )
    tables["image"] = pd.DataFrame(
        [
            {"v_id": image_14, "v_path": "static/file/report/history.svg"},
            {"v_id": image_22, "v_path": "static/file/report/current.png"},
        ]
    )

    builder = MacReportCorpusBuilder(tables)
    _, blocks, edges, audit = builder.build()

    assert {"app_14_image", "app_22_image"} <= set(edges["relation"])
    assert int(blocks["block_type"].eq("image").sum()) == 2
    assert not audit["event_type"].eq("unknown_structure_app").any()


def test_report_structure_component_image_replays_from_static(
    tmp_path: Path,
) -> None:
    tables = _synthetic_tables()
    root_id = tables["report"].iloc[0]["v_structure_root_id"]
    structure_id = _sid(203)
    outer_component_id = _sid(306)
    inner_component_id = _sid(307)
    image_id = _sid(701)
    payload = b"\x89PNG\r\n\x1a\nreport-image"
    tables["structure"] = pd.concat(
        [
            tables["structure"],
            pd.DataFrame(
                [
                    {
                        "v_id": structure_id,
                        "v_parent_id": root_id,
                        "v_component_id": outer_component_id,
                        "v_text_id": None,
                        "v_index": "2",
                        "v_title": None,
                        "v_type": "comp",
                    }
                ]
            ),
        ],
        ignore_index=True,
    )
    tables["component"] = pd.concat(
        [
            tables["component"],
            pd.DataFrame(
                [
                    {
                        "v_id": outer_component_id,
                        "v_item_id": inner_component_id,
                        "v_app_id": "000000000000007",
                        "v_is_custom": "0",
                    },
                    {
                        "v_id": inner_component_id,
                        "v_item_id": image_id,
                        "v_app_id": "000000000000009",
                        "v_is_custom": "0",
                    }
                ]
            ),
        ],
        ignore_index=True,
    )
    tables["text"] = pd.concat(
        [
            tables["text"],
            pd.DataFrame(
                [
                    {
                        "v_id": inner_component_id,
                        "v_content": _b64("<p>跨表同号伪正文</p>"),
                    }
                ]
            ),
        ],
        ignore_index=True,
    )
    tables["image"] = pd.DataFrame(
        [
            {
                "v_id": image_id,
                "v_title": "报告原图",
                "v_path": (
                    "http://pmsweb.southernfund.com:8080/"
                    "pms-web/commonagent/minio/software/"
                    "static/image/report/report.png"
                ),
            }
        ]
    )
    sha256 = hashlib.sha256(payload).hexdigest()
    relative = "software/static/image/report/report.png"
    asset = tmp_path / relative
    asset.parent.mkdir(parents=True)
    asset.write_bytes(payload)
    source_path = tables["image"].iloc[0]["v_path"]
    locator = mac_static_export.classify_static_reference(source_path)
    request_id = hashlib.sha256(
        locator["canonical_locator"].encode("utf-8")
    ).hexdigest()
    pd.DataFrame(
        [
            {
                "request_id": request_id,
                "source_values_json": json.dumps([source_path]),
                "export_status": "success",
                "local_relative_path": relative,
                "content_type": "image/png",
                "sha256": sha256,
                "bytes": len(payload),
                "resolved_object_key": locator["object_key"],
            }
        ]
    ).to_parquet(tmp_path / "mac_static_asset_index.parquet", index=False)

    builder = MacReportCorpusBuilder(tables, static_root=tmp_path)
    documents, blocks, edges, audit = builder.build()
    image = builder.build_image_dataset(blocks)
    report = documents.loc[documents["document_type"].eq("ppt")].iloc[0]

    assert report["image_block_count"] == 1
    assert report["source_graph_status"] == "resolved"
    assert "跨表同号伪正文" not in report["content_text"]
    assert "image" in set(blocks["block_type"])
    assert "image" in set(edges["to_type"])
    assert {"app_7_component", "app_9_image"} <= set(edges["relation"])
    assert image.iloc[0]["dataset_payload_valid"]
    assert image.iloc[0]["dataset_static_relative_path"] == relative
    assert image.iloc[0]["dataset_document_ref_count"] == 1
    assert not audit["event_type"].eq("image_static_unavailable").any()


def test_topic_restores_empty_article_title_with_version() -> None:
    tables = _synthetic_tables()
    article_id = tables["article"].iloc[0]["v_id"]
    article_mask = tables["article"]["v_id"].eq(article_id)
    tables["article"].loc[article_mask, "v_title"] = None
    tables["article"].loc[article_mask, "v_version"] = "176"

    documents, _, edges, audit = MacReportCorpusBuilder(tables).build()
    article = documents.loc[documents["document_id"].eq(f"mac:article:{article_id}")].iloc[0]

    assert article["source_title"] == ""
    assert article["title"] == "市场异动点评_第[176]期"
    assert article["title_source"] == "topic_version"
    assert article["topic_ids_json"] == f'["{_sid(1001)}"]'
    assert "direct_topic_id" in set(edges["relation"])
    assert "topic_item_membership" in set(edges["relation"])
    assert "topic_title_fallback" in set(audit["event_type"])


def test_unknown_topic_item_app_is_audited_not_guessed() -> None:
    tables = _synthetic_tables()
    unknown = tables["topic_item"].iloc[[0]].copy()
    unknown["v_topic_id"] = _sid(1002)
    unknown["v_app_id"] = "000000000000099"
    tables["topic_item"] = pd.concat([tables["topic_item"], unknown], ignore_index=True)

    documents, _, _, audit = MacReportCorpusBuilder(tables).build()
    article = documents.loc[documents["document_type"].eq("word")].iloc[0]

    assert _sid(1002) not in article["topic_ids_json"]
    assert "unknown_topic_item_app" in set(audit["event_type"])


def test_app_id_8_forces_text_even_when_item_id_collides() -> None:
    tables = _synthetic_tables()
    text_id = tables["text"].iloc[0]["v_id"]
    collision = tables["chart"].iloc[[0]].copy()
    collision["v_id"] = text_id
    collision["v_title"] = "同ID图表"
    tables["chart"] = pd.concat(
        [tables["chart"], collision],
        ignore_index=True,
    )

    documents, _, edges, audit = MacReportCorpusBuilder(tables).build()
    article = documents.loc[documents["document_type"].eq("word")].iloc[0]

    assert "Word正文" in article["content_text"]
    assert "app_8_text" in set(edges["relation"])
    assert not audit["event_type"].eq("ambiguous_item").any()


def test_app_id_3_recurses_nested_article_until_text() -> None:
    tables = _synthetic_tables()
    root_id = tables["article"].iloc[0]["v_id"]
    nested_id = _sid(103)
    nested_component_id = _sid(304)
    nested_text_id = _sid(404)
    bridge_component_id = _sid(305)
    nested = {
        "v_id": nested_id,
        "v_parent_id": root_id,
        "v_valid_id": "000000000000001",
        "v_level_id": "000000000000001",
        "v_visible": "1",
        "v_title": "",
        "v_publish_time": "2021-07-25T10:24:43",
        "v_create_time": "2021-07-25T09:30:00",
        "v_update_time": "2021-07-25T10:30:00",
        "v_uploader": "researcher",
        "v_abstract_id": None,
        "v_body_id": None,
        "v_body_html": None,
        "v_custom_ids": None,
    }
    tables["article"] = pd.concat(
        [tables["article"], pd.DataFrame([nested])],
        ignore_index=True,
    )
    tables["article_body"] = pd.concat(
        [
            tables["article_body"],
            pd.DataFrame(
                [
                    {
                        "v_article_id": root_id,
                        "v_component_id": bridge_component_id,
                        "v_order": "2",
                        "v_index": "2",
                    },
                    {
                        "v_article_id": nested_id,
                        "v_component_id": nested_component_id,
                        "v_order": "0",
                        "v_index": "0",
                    },
                ]
            ),
        ],
        ignore_index=True,
    )
    tables["component"] = pd.concat(
        [
            tables["component"],
            pd.DataFrame(
                [
                    {
                        "v_id": bridge_component_id,
                        "v_item_id": nested_id,
                        "v_app_id": "000000000000003",
                        "v_is_custom": "0",
                    },
                    {
                        "v_id": nested_component_id,
                        "v_item_id": nested_text_id,
                        "v_app_id": "000000000000008",
                        "v_is_custom": "0",
                    },
                ]
            ),
        ],
        ignore_index=True,
    )
    tables["text"] = pd.concat(
        [
            tables["text"],
            pd.DataFrame(
                [
                    {
                        "v_id": nested_text_id,
                        "v_content": _b64("<p>嵌套历史正文</p>"),
                    }
                ]
            ),
        ],
        ignore_index=True,
    )

    documents, _, edges, audit = MacReportCorpusBuilder(tables).build()
    article = documents.loc[documents["source_root_id"].eq(root_id)].iloc[0]

    assert "嵌套历史正文" in article["content_text"]
    assert "v2_component_article" in article["content_storage_versions_json"]
    assert {"app_3_article", "app_8_text"} <= set(edges["relation"])
    assert not audit["event_type"].eq("missing_nested_article").any()


def test_article_pit_order_uses_publish_time_not_update_time() -> None:
    tables = _synthetic_tables()
    earlier = tables["article"].iloc[[0]].copy()
    earlier["v_id"] = _sid(99)
    earlier["v_title"] = "较早发布"
    earlier["v_publish_time"] = "2020-01-01T09:00:00"
    earlier["v_create_time"] = "2026-01-01T09:00:00"
    earlier["v_update_time"] = "2026-01-02T09:00:00"
    earlier["v_body_id"] = None
    tables["article"] = pd.concat(
        [tables["article"], earlier],
        ignore_index=True,
    )

    documents, _, _, _ = MacReportCorpusBuilder(tables).build()
    articles = documents.loc[documents["document_type"].eq("word")].reset_index(drop=True)

    assert articles["source_root_id"].tolist()[:2] == [
        _sid(99),
        _sid(101),
    ]
    assert articles.iloc[0]["publish_ts"] == "2020-01-01T09:00:00"


def test_article_source_body_html_becomes_canonical_text() -> None:
    tables = _synthetic_tables()
    article_id = tables["article"].iloc[0]["v_id"]
    tables["article"].loc[0, "v_body_id"] = None
    tables["article"]["v_body_html"] = tables["article"]["v_body_html"].astype(object)
    tables["article"].loc[0, "v_body_html"] = _b64("<article><h1>复原标题</h1><p>复原后的正文。</p></article>")
    tables["article_body"] = (
        tables["article_body"].loc[~tables["article_body"]["v_article_id"].eq(article_id)].reset_index(drop=True)
    )

    documents, _, _, _ = MacReportCorpusBuilder(tables).build()
    article = documents.loc[documents["source_root_id"].eq(article_id)].iloc[0]

    assert "复原后的正文" in article["content_text"]
    assert "<article>" in article["body_html"]
    assert article["body_html_source"] == "source_v_body_html"
    assert article["content_recovery_status"] == "root_only"


def test_article_support_row_recovers_content_through_explicit_parent() -> None:
    tables = _synthetic_tables()
    root = tables["article"].iloc[0]
    support_id = _sid(103)
    support_text_id = _sid(404)
    support = {
        "v_id": support_id,
        "v_parent_id": root["v_id"],
        "v_valid_id": "000000000000001",
        "v_level_id": "000000000000001",
        "v_visible": "1",
        "v_title": "",
        "v_publish_time": root["v_publish_time"],
        "v_create_time": "2021-07-25T09:30:00",
        "v_update_time": "2021-07-25T10:31:00",
        "v_uploader": root["v_uploader"],
        "v_version": "1",
        "v_topic_id": None,
        "v_signature": None,
        "v_abstract_id": None,
        "v_body_id": support_text_id,
        "v_body_html": None,
        "v_custom_ids": None,
    }
    tables["article"] = pd.concat(
        [tables["article"], pd.DataFrame([support])],
        ignore_index=True,
    )
    tables["text"] = pd.concat(
        [
            tables["text"],
            pd.DataFrame(
                [
                    {
                        "v_id": support_text_id,
                        "v_content": _b64("<p>历史支持行补回正文</p>"),
                    }
                ]
            ),
        ],
        ignore_index=True,
    )

    documents, _, edges, audit = MacReportCorpusBuilder(tables).build()
    article = documents.loc[documents["document_type"].eq("word")].iloc[0]

    assert "历史支持行补回正文" in article["content_text"]
    assert article["content_recovery_status"] == "support_augmented"
    assert article["recovered_content_char_count"] > 0
    assert support_id in article["support_record_ids_json"]
    assert "has_content_record" in set(edges["relation"])
    assert "article_support_rejected" not in set(audit["event_type"])


def test_linyaheng_is_excluded_from_corpus_but_audited() -> None:
    tables = _synthetic_tables()
    noise = tables["article"].iloc[[0]].copy()
    noise["v_id"] = _sid(104)
    noise["v_title"] = "公共原文"
    noise["v_uploader"] = "LinYaHeng"
    tables["article"] = pd.concat(
        [tables["article"], noise],
        ignore_index=True,
    )

    documents, _, _, audit = MacReportCorpusBuilder(tables).build()

    assert not documents["uploader"].str.casefold().eq("linyaheng").any()
    excluded = audit.loc[audit["event_type"].eq("excluded_uploader_noise")]
    assert len(excluded) == 1
    assert excluded.iloc[0]["document_id"] == f"mac:article:{_sid(104)}"


def test_internal_and_damaged_weekly_reports_are_excluded() -> None:
    tables = _synthetic_tables()
    source = tables["article"].iloc[0].copy()
    explicit = source.copy()
    explicit["v_id"] = _sid(371)
    explicit["v_title"] = "每日复盘"
    explicit["v_uploader"] = "tangxiaodong"
    internal_weekly = source.copy()
    internal_weekly["v_id"] = _sid(10_000)
    internal_weekly["v_title"] = "宏观策略部-周度工作报告"
    internal_weekly["v_uploader"] = "PanYue"
    damaged_weekly = source.copy()
    damaged_weekly["v_id"] = _sid(10_004)
    damaged_weekly["v_title"] = "周度工作报告"
    damaged_weekly["v_uploader"] = "lintuoyu"
    damaged_weekly["v_body_id"] = None
    healthy_weekly = source.copy()
    healthy_weekly["v_id"] = _sid(10_065)
    healthy_weekly["v_title"] = "周度工作报告"
    healthy_weekly["v_uploader"] = "chenzilin"
    tables["article"] = pd.concat(
        [
            tables["article"],
            pd.DataFrame(
                [
                    explicit,
                    internal_weekly,
                    damaged_weekly,
                    healthy_weekly,
                ]
            ),
        ],
        ignore_index=True,
    )

    documents, blocks, edges, audit = MacReportCorpusBuilder(tables).build()

    present_ids = set(documents["source_root_id"])
    assert _sid(371) not in present_ids
    assert _sid(10_000) not in present_ids
    assert _sid(10_004) not in present_ids
    assert _sid(10_065) in present_ids
    excluded_document_ids = {
        f"mac:article:{_sid(371)}",
        f"mac:article:{_sid(10_000)}",
        f"mac:article:{_sid(10_004)}",
    }
    assert not blocks["document_id"].isin(excluded_document_ids).any()
    assert not edges["document_id"].isin(excluded_document_ids).any()
    counts = audit["event_type"].value_counts().to_dict()
    assert counts["excluded_explicit_damaged_document"] == 1
    assert counts["excluded_internal_weekly_work_report"] == 1
    assert counts["excluded_damaged_weekly_work_report"] == 1


def test_report_root_falls_back_to_text_only_when_structure_is_missing() -> None:
    tables = _synthetic_tables()
    text_root_id = tables["text"].loc[tables["text"]["v_content"].eq(_b64("<p>PPT正文</p>")), "v_id"].iloc[0]
    tables["report"].loc[0, "v_structure_root_id"] = text_root_id

    documents, _, edges, audit = MacReportCorpusBuilder(tables).build()
    report = documents.loc[documents["document_type"].eq("ppt")].iloc[0]

    assert "PPT正文" in report["content_text"]
    assert report["structure_root_id"] == text_root_id
    assert report["report_root_resolution"] == "text_fallback"
    assert "structure_root_text_fallback" in set(edges["relation"])
    assert "structure_root_text_fallback" in set(audit["event_type"])


def test_report_distinguishes_empty_root_field_from_broken_structure() -> None:
    tables = _synthetic_tables()
    tables["report"].loc[0, "v_structure_root_id"] = None

    documents, _, _, _ = MacReportCorpusBuilder(tables).build()
    missing_field = documents.loc[
        documents["document_type"].eq("ppt")
    ].iloc[0]

    assert missing_field["structure_root_id"] == ""
    assert missing_field["report_root_resolution"] == (
        "missing_structure_root_id"
    )
    assert missing_field["source_graph_status"] == "missing_structure"
    assert "missing_structure_root_id" in (
        missing_field["replay_issue_types_json"]
    )

    tables = _synthetic_tables()
    broken_root_id = _sid(999_999)
    tables["report"].loc[0, "v_structure_root_id"] = broken_root_id
    documents, _, _, _ = MacReportCorpusBuilder(tables).build()
    broken = documents.loc[documents["document_type"].eq("ppt")].iloc[0]

    assert broken["structure_root_id"] == broken_root_id
    assert broken["report_root_resolution"] == "missing_structure"
    assert broken["source_graph_status"] == "missing_structure"
    assert "missing_structure" in broken["replay_issue_types_json"]


def test_report_recovers_explicit_orphan_structure_children() -> None:
    tables = _synthetic_tables()
    structure_root_id = tables["report"].iloc[0]["v_structure_root_id"]
    tables["structure"] = (
        tables["structure"].loc[~tables["structure"]["v_id"].eq(structure_root_id)].reset_index(drop=True)
    )

    documents, _, edges, audit = MacReportCorpusBuilder(tables).build()
    report = documents.loc[documents["document_type"].eq("ppt")].iloc[0]

    assert "PPT正文" in report["content_text"]
    assert report["content_recovery_status"] == "support_recovered"
    assert "structure_root_children_fallback" in (report["content_recovery_methods_json"])
    assert "structure_root_child" in set(edges["relation"])
    assert "structure_root_children_fallback" in set(audit["event_type"])


def test_write_corpus_uses_cachewriter_contract(tmp_path: Path) -> None:
    builder = MacReportCorpusBuilder(_synthetic_tables())
    documents, blocks, edges, audit = builder.build()
    article, report, chart = builder.build_primary_datasets(documents, blocks)
    image = builder.build_image_dataset(blocks)
    static_asset_inventory = (
        mac_static_export.build_static_asset_inventory(
            article,
            builder.tables["chart_custom"],
            builder.tables["image"],
        )
    )
    output = write_corpus(
        tmp_path / "corpus",
        user="panyue",
        module="corpus",
        name="mac_test",
        article=article,
        report=report,
        chart=chart,
        image=image,
        static_asset_inventory=static_asset_inventory,
        documents=documents,
        blocks=blocks,
        edges=edges,
        audit=audit,
    )

    assert (output / "article.parquet").exists()
    assert (output / "report.parquet").exists()
    assert (output / "report_replay_index.parquet").exists()
    assert (output / "ppt_replay_audit.parquet").exists()
    replay = pd.read_parquet(output / "report_replay_index.parquet")
    assert replay["source_root_id"].tolist() == (replay["document_id"].str.rsplit(":", n=1).str[-1].tolist())
    assert {
        "structure_root_id",
        "report_root_resolution",
    } <= set(replay.columns)
    ppt_audit = pd.read_parquet(output / "ppt_replay_audit.parquet")
    assert len(ppt_audit) == len(report)
    assert set(ppt_audit["blank_reason"]) == {"has_text"}
    assert (output / "chart.parquet").exists()
    assert (output / "image.parquet").exists()
    assert (output / "static_asset_inventory.parquet").exists()
    assert (output / "documents.parquet").exists()
    assert (output / "blocks.parquet").exists()
    assert (output / "edges.parquet").exists()
    assert (output / "audit.parquet").exists()
    assert "[[raw/mac/README|← MAC raw]]" in (output / "meta.md").read_text(encoding="utf-8")
    assert "[[cache/corpus/CORPUS_AUDIT|语料审计]]" in (output / "meta.md").read_text(encoding="utf-8")


def test_mac_snapshot_install_is_source_atomic_and_removes_stale_parts(
    tmp_path: Path,
) -> None:
    staging = tmp_path / "staging"
    datasets = []
    for key, table in mac_export.DATASETS.items():
        relative = Path(str(table["path"]))
        datasets.append(f"mac_{relative.name}")
        target = staging / relative / "part_00000.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        contract = mkt_import.MAC_TABLE_CONTRACTS[relative.name]
        row = {column: _sid(1) for column in contract["primary_key"]}
        row.update(
            {
                column: _sid(2)
                for column in contract.get("required_columns", [])
                if column not in row
            }
        )
        if key in {"mac_article", "mac_report"}:
            row.update(
                {
                    "v_visible": "1",
                    "v_valid_id": "7",
                    "v_level_id": "4",
                }
            )
        if key == "mac_image":
            row.update(
                {
                    "v_path": (
                        "http://pmsweb.southernfund.com:8080/"
                        "pms-web/commonagent/minio/software/image.png"
                    ),
                }
            )
        pd.DataFrame([row]).to_parquet(target, index=False)
    manifest = {
        "package_kind": "mac",
        "export_time": "2026-07-25T01:41:52+00:00",
        "datasets_exported": datasets,
    }

    next_manifest = {
        **manifest,
        "export_time": "2026-07-26T01:41:52+00:00",
    }
    installed = mkt_import.install_mac_snapshot(staging, tmp_path / "raw", next_manifest)
    stale = installed / "article/part_99999.parquet"
    stale.write_bytes(b"stale")

    installed = mkt_import.install_mac_snapshot(staging, tmp_path / "raw", manifest)

    assert installed == tmp_path / "raw/mac"
    assert not stale.exists()
    assert (installed / "README.md").exists()
    assert (installed / "FIELD_INDEX.md").exists()
    assert (installed / "SNAPSHOT_AUDIT.md").exists()
    assert (installed / "snapshot_audit_latest.json").exists()
    assert (installed / "article/README.md").exists()
    assert (installed / "manifest_latest.json").exists()
    assert len(list((installed / "manifests").glob("manifest__*.json"))) == 2
    assert "[[raw/mac/article/README|article]]" in (installed / "README.md").read_text(encoding="utf-8")


def test_mac_raw_rolls_history_and_recent_partitions_with_derived_links(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    tables = _synthetic_tables()
    tables["filter"]["v_update_time"] = "2026-07-24T08:00:00"
    tables["control"]["v_update_time"] = "2026-07-23T08:00:00"
    for table, frame in tables.items():
        target = source / table / "part_00000.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(target, index=False)

    output = tmp_path / "partitioned"
    manifest = partition_mac_source(
        source,
        output,
        mode="full",
        as_of_date="2026-07-25",
    )

    assert (output / "article/history/year=2021/data.parquet").exists()
    assert (output / "article_body/history/year=2021/data.parquet").exists()
    assert (output / "filter_control/recent/date=2026-07-24/data.parquet").exists()
    assert manifest["tables"]["article_body"]["partition_time_source"] == ("derived_article_v_update_time")
    assert manifest["tables"]["filter_control"]["partition_time_source"] == ("derived_max_filter_control_v_update_time")


def test_mac_incremental_upsert_moves_key_without_duplicate(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    tables = _synthetic_tables()
    for table, frame in tables.items():
        target = source / table / "part_00000.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(target, index=False)
    base = tmp_path / "base"
    partition_mac_source(
        source,
        base,
        mode="full",
        as_of_date="2026-07-25",
    )

    article_id = tables["article"].iloc[0]["v_id"]
    delta = tmp_path / "delta"
    updated = tables["article"].iloc[[0]].copy()
    updated["v_title"] = "增量更新后的报告"
    updated["v_update_time"] = "2026-07-24T12:00:00"
    target = delta / "article/part_00000.parquet"
    target.parent.mkdir(parents=True)
    updated.to_parquet(target, index=False)

    merged = tmp_path / "merged"
    partition_mac_source(
        delta,
        merged,
        mode="incremental",
        as_of_date="2026-07-25",
        base_source=base,
    )

    article = read_table(merged / "article")
    selected = article.loc[article["v_id"].eq(article_id)]
    assert len(selected) == 1
    assert selected.iloc[0]["v_title"] == "增量更新后的报告"
    assert (merged / "article/recent/date=2026-07-24/data.parquet").exists()
    assert (merged / "article_body/recent/date=2026-07-24/data.parquet").exists()


def test_mac_importer_applies_partial_incremental_package(
    tmp_path: Path,
) -> None:
    full = tmp_path / "full"
    datasets = []
    for key, dataset in mac_export.DATASETS.items():
        table = Path(str(dataset["path"])).name
        datasets.append(key)
        contract = mkt_import.MAC_TABLE_CONTRACTS[table]
        row = {column: _sid(1) for column in contract["primary_key"]}
        row.update(
            {
                column: _sid(2)
                for column in contract.get("required_columns", [])
                if column not in row
            }
        )
        if table in {"article", "report"}:
            row.update({"v_visible": "1", "v_valid_id": "7", "v_level_id": "4"})
        if table == "image":
            row.update(
                {
                    "v_path": (
                        "http://pmsweb.southernfund.com:8080/"
                        "pms-web/commonagent/minio/software/image.png"
                    ),
                }
            )
        target = full / "mac" / table / "part_00000.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([row]).to_parquet(target, index=False)
    base_manifest = {
        "package_kind": "mac",
        "export_mode": "full",
        "export_time": "2026-07-25T00:00:00+00:00",
        "datasets_exported": datasets,
    }
    raw_root = tmp_path / "raw"
    mkt_import.install_mac_snapshot(full, raw_root, base_manifest)

    delta = tmp_path / "delta"
    target = delta / "mac/article/part_00000.parquet"
    target.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "v_id": _sid(1),
                "v_visible": "1",
                "v_valid_id": "7",
                "v_level_id": "4",
                "v_title": "增量标题",
                "v_update_time": "2026-07-25T12:00:00",
            }
        ]
    ).to_parquet(target, index=False)
    incremental_manifest = {
        "package_kind": "mac",
        "export_mode": "incremental",
        "incremental": True,
        "since": "2026-07-25T00:00:00+00:00",
        "until": "2026-07-26T00:00:00+00:00",
        "export_time": "2026-07-26T00:05:00+00:00",
        "datasets_exported": ["mac_article"],
    }

    installed = mkt_import.install_mac_snapshot(delta, raw_root, incremental_manifest)

    article = read_table(installed / "article")
    assert len(article) == 1
    assert article.iloc[0]["v_title"] == "增量标题"
    assert len(read_table(installed / "control")) == 1


def test_mac_importer_applies_partial_full_table_to_legacy_base(
    tmp_path: Path,
) -> None:
    full = tmp_path / "full"
    datasets = []
    for table in sorted(mkt_import.MAC_REQUIRED_CORE_TABLES):
        datasets.append(f"mac_{table}")
        contract = mkt_import.MAC_TABLE_CONTRACTS[table]
        row = {column: _sid(1) for column in contract["primary_key"]}
        row.update(
            {
                column: _sid(2)
                for column in contract.get("required_columns", [])
                if column not in row
            }
        )
        if table in {"article", "report"}:
            row.update({"v_visible": "1", "v_valid_id": "7", "v_level_id": "4"})
        target = full / "mac" / table / "part_00000.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([row]).to_parquet(target, index=False)
    base_manifest = {
        "package_kind": "mac",
        "export_mode": "full",
        "export_time": "2026-07-25T00:00:00+00:00",
        "datasets_exported": datasets,
    }
    raw_root = tmp_path / "raw"
    installed = mkt_import.install_mac_snapshot(full, raw_root, base_manifest)
    assert not (installed / "topic").exists()
    assert not (installed / "topic_item").exists()

    partial = tmp_path / "partial"
    target = partial / "mac/topic_item/part_00000.parquet"
    target.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "v_topic_id": _sid(10),
                "v_item_id": _sid(101),
                "v_app_id": _sid(3),
                "v_priority": "1",
                "v_update_time": "2026-07-27T10:00:00",
            },
            {
                "v_topic_id": _sid(10),
                "v_item_id": _sid(101),
                "v_app_id": _sid(3),
                "v_priority": "9",
                "v_update_time": "2026-07-27T10:02:00",
            },
            {
                "v_topic_id": _sid(11),
                "v_item_id": _sid(201),
                "v_app_id": _sid(6),
                "v_priority": "0",
                "v_update_time": "2026-07-27T10:01:00",
            },
        ]
    ).to_parquet(target, index=False)
    partial_manifest = {
        "package_kind": "mac",
        "export_mode": "full",
        "export_time": "2026-07-27T02:43:13+00:00",
        "datasets_exported": ["mac_topic_item"],
    }

    installed = mkt_import.install_mac_snapshot(partial, raw_root, partial_manifest)

    topic_items = read_table(installed / "topic_item")
    assert len(topic_items) == 2
    assert topic_items.loc[topic_items["v_topic_id"].eq(_sid(10)), "v_priority"].iloc[0] == "9"
    assert not (installed / "topic").exists()
    assert len(read_table(installed / "control")) == 1
    readme = (installed / "README.md").read_text(encoding="utf-8")
    assert "migration optional missing: `image, topic`" in readme
    assert len(list((installed / "manifests").glob("manifest__*.json"))) == 2
    partition_manifest = json.loads((installed / "partition_manifest_latest.json").read_text(encoding="utf-8"))
    assert partition_manifest["tables"]["topic_item"]["deduplicated_rows"] == 1


def test_parse_topic_markdown_full_text_table(tmp_path: Path) -> None:
    source = tmp_path / "mac_relations.md"
    values = {
        "v_id": _sid(382),
        "v_valid_id": _sid(8),
        "v_group_id": _sid(2),
        "v_visible": "1",
        "v_title": "南方基金市场周度点评",
        "v_description_id": _sid(141_516),
        "v_create_time": "20230214224657",
        "v_cover_id": _sid(98_645),
        "v_uploader": "panyue",
        "v_update_time": "20230214225036",
        "v_gid": "6cca0d63ac7611ed94f30050569d5664",
        "v_level_id": _sid(1),
        "v_primary_app_id": _sid(3),
        "v_template_id": _sid(18_021),
    }
    header = "|".join(column.upper() for column in TOPIC_COLUMNS) + "|"
    separator = "+".join("-" * 15 for _ in TOPIC_COLUMNS) + "+"
    row = "|".join(values[column] for column in TOPIC_COLUMNS) + "|"
    source.write_text(
        "\n".join(
            [
                "# MAC",
                "### Topic",
                "完整数据",
                "```text",
                header,
                separator,
                row,
                "```",
                "#### Topic_Item",
                "",
            ]
        ),
        encoding="utf-8",
    )

    frame, metadata = parse_topic_markdown(source)

    assert len(frame) == 1
    assert frame.loc[0, "v_id"] == _sid(382)
    assert frame.loc[0, "v_title"] == "南方基金市场周度点评"
    assert str(frame.loc[0, "v_update_time"]) == "2023-02-14 22:50:36"
    assert metadata["source_section"] == "### Topic"
    assert len(metadata["source_section_sha256"]) == 64
