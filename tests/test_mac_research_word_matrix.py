from __future__ import annotations

import pandas as pd

from matrix.mac.research_document_pit import _to_research_word_matrix


def _document(
    *,
    document_id: str,
    document_type: str,
    title: str,
    content: str,
    publish_ts: pd.Timestamp,
) -> dict[str, object]:
    return {
        "document_id": document_id,
        "document_type": document_type,
        "source_root_id": document_id.rsplit(":", 1)[-1],
        "title": title,
        "source_title": title,
        "title_source": "root_title",
        "subtitle": "",
        "uploader": "researcher",
        "publish_ts": publish_ts,
        "topic_id": "",
        "topic_ids_json": "[]",
        "topic_titles_json": "[]",
        "topic_relations_json": "[]",
        "signature": "",
        "content_text": content,
        "content_hash": ("a" if document_type == "word" else "b") * 64,
        "body_html": "<p>不得进入</p>",
        "content_storage_versions_json": "[]",
        "root_content_char_count": len(content),
        "recovered_content_char_count": 0,
        "content_recovery_status": "root_only" if content else "missing",
        "content_recovery_methods_json": "[]",
        "support_record_ids_json": "[]",
        "block_count": int(bool(content)),
        "text_block_count": int(bool(content)),
        "unresolved_ref_count": 0,
        "source_graph_status": "resolved" if content else "empty",
        "replay_issue_types_json": "[]",
        "source_tables_json": '["MAC.T_MAC_APP_TEXT"]',
    }


def test_research_word_matrix_unifies_article_and_report_without_visual_fields() -> None:
    publish_ts = pd.Timestamp("2021-06-30 09:00:00")
    documents = pd.DataFrame(
        [
            _document(
                document_id="mac:article:000000000000001",
                document_type="word",
                title="文章",
                content="文章正文",
                publish_ts=publish_ts,
            ),
            _document(
                document_id="mac:report:000000000000002",
                document_type="ppt",
                title="报告",
                content="报告正文",
                publish_ts=publish_ts,
            ),
        ]
    )

    result = _to_research_word_matrix(documents)

    assert result.index.names == ["ann_date", "biz_date", "document_id"]
    assert result.index.is_unique
    assert result.index.get_level_values("ann_date").duplicated(keep=False).all()
    assert result["source_document_type"].tolist() == ["article", "report"]
    assert result["text_source_policy"].tolist() == [
        "oracle_article_text_graph_only_v1",
        "oracle_report_structure_text_only_v1",
    ]
    assert result["training_text"].tolist() == [
        "文章\n\n文章正文",
        "报告\n\n报告正文",
    ]
    assert "body_html" not in result.columns
