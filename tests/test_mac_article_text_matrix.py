from __future__ import annotations

import pandas as pd

from matrix.mac.article_text_pit import _to_article_text_matrix


def test_article_text_matrix_preserves_same_time_documents_and_excludes_visual_fields() -> None:
    publish_ts = pd.Timestamp("2026-07-28 09:30:00")
    documents = pd.DataFrame(
        [
            {
                "document_id": "mac:article:000000000000001",
                "document_type": "word",
                "source_root_id": "000000000000001",
                "title": "标题一",
                "source_title": "标题一",
                "title_source": "root_title",
                "subtitle": "",
                "uploader": "researcher",
                "publish_ts": publish_ts,
                "topic_id": "",
                "topic_ids_json": "[]",
                "topic_titles_json": "[]",
                "topic_relations_json": "[]",
                "signature": "",
                "content_text": "第一篇正文",
                "content_hash": "a" * 64,
                "body_html": "<p>不应进入matrix</p>",
                "body_html_source": "visual_transcription",
                "content_storage_versions_json": '["v1_component_text"]',
                "root_content_char_count": 5,
                "recovered_content_char_count": 0,
                "content_recovery_status": "root_only",
                "content_recovery_methods_json": "[]",
                "support_record_ids_json": "[]",
                "block_count": 1,
                "text_block_count": 1,
                "unresolved_ref_count": 0,
                "source_graph_status": "resolved",
                "replay_issue_types_json": "[]",
                "source_tables_json": '["MAC.T_MAC_APP_TEXT"]',
            },
            {
                "document_id": "mac:article:000000000000002",
                "document_type": "word",
                "source_root_id": "000000000000002",
                "title": "标题二",
                "source_title": "标题二",
                "title_source": "root_title",
                "subtitle": "",
                "uploader": "researcher",
                "publish_ts": publish_ts,
                "topic_id": "",
                "topic_ids_json": "[]",
                "topic_titles_json": "[]",
                "topic_relations_json": "[]",
                "signature": "",
                "content_text": "",
                "content_hash": "b" * 64,
                "body_html": "<p>视觉正文</p>",
                "body_html_source": "visual_transcription",
                "content_storage_versions_json": "[]",
                "root_content_char_count": 0,
                "recovered_content_char_count": 0,
                "content_recovery_status": "missing",
                "content_recovery_methods_json": "[]",
                "support_record_ids_json": "[]",
                "block_count": 0,
                "text_block_count": 0,
                "unresolved_ref_count": 0,
                "source_graph_status": "empty",
                "replay_issue_types_json": "[]",
                "source_tables_json": "[]",
            },
        ]
    )

    result = _to_article_text_matrix(documents)

    assert result.index.names == ["ann_date", "biz_date", "document_id"]
    assert not result.index.has_duplicates
    assert result.index.get_level_values("ann_date").duplicated(keep=False).all()
    assert result.index.get_level_values("document_id").nunique() == 2
    assert "document_id" not in result.columns
    assert result["text_source_policy"].eq("oracle_text_graph_only_v1").all()
    assert result["has_text"].tolist() == [True, False]
    assert result.iloc[0]["training_text"] == "标题一\n\n第一篇正文"
    assert "body_html" not in result.columns
    assert "body_html_source" not in result.columns
