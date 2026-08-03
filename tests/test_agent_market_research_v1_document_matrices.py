from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

import pandas as pd

from quant_core.matrix.matrix_class_registry import load_matrix_module


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = (
    ROOT / "matrix/derived/agent_market_research_training.py"
)


def _module():
    return load_matrix_module(MODULE_PATH)


def _canonical_json(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _source_record_hash(index, row):
    payload = {
        "index": [str(value) for value in index],
        "title": str(row["title"]),
        "content_hash": str(row["canonical_content_hash"]),
        "topic_titles_json": str(row["topic_titles_json"]),
        "source_document_type": str(row["source_document_type"]),
        "publish_ts": str(row["publish_ts"]),
    }
    return sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _fixtures():
    module = _module()
    index = pd.MultiIndex.from_tuples(
        [
            (
                pd.Timestamp("2021-06-30 09:00:00"),
                pd.Timestamp("2021-06-30 09:00:00"),
                "mac:article:1",
            ),
            (
                pd.Timestamp("2021-07-01 09:00:00"),
                pd.Timestamp("2021-07-01 09:00:00"),
                "mac:report:2",
            ),
        ],
        names=["ann_date", "biz_date", "document_id"],
    )
    source = pd.DataFrame(
        {
            "title": ["标题一", "标题二"],
            "content_text": ["正文一", "正文二"],
            "canonical_content_hash": ["a" * 64, "b" * 64],
            "topic_titles_json": ['["策略"]', '["宏观"]'],
            "source_document_type": ["article", "report"],
            "publish_ts": [index[0][0], index[1][0]],
        },
        index=index,
    )
    config_hash = "c" * 64
    corpus_config_hash = "f" * 64
    registry_version = "d" * 64
    source_hash = module.compute_source_matrix_hash(source)
    documents = pd.DataFrame(
        [
            {
                "document_id": "mac:article:1",
                "ann_date": str(index[0][0]),
                "biz_date": str(index[0][1]),
                "config_hash": config_hash,
                "corpus_config_hash": corpus_config_hash,
                "topic_registry_version": registry_version,
                "pipeline_contract_hash": "e" * 64,
                "source_record_hash": _source_record_hash(index[0], source.iloc[0]),
                "primary_topic_code": "TOPIC_A",
                "secondary_topic_code": "TOPIC_B",
                "title": "标题一",
                "clean_body": "正文一",
                "summary_text": '{"摘要":"一"}',
                "reference_text": '{"证据":"一"}',
            },
            {
                "document_id": "mac:report:2",
                "ann_date": str(index[1][0]),
                "biz_date": str(index[1][1]),
                "config_hash": config_hash,
                "corpus_config_hash": corpus_config_hash,
                "topic_registry_version": registry_version,
                "pipeline_contract_hash": "e" * 64,
                "source_record_hash": _source_record_hash(index[1], source.iloc[1]),
                "primary_topic_code": "UNKNOWN",
                "secondary_topic_code": "",
                "title": "标题二",
                "clean_body": "",
                "summary_text": "",
                "reference_text": "",
            },
        ]
    )
    registry = pd.DataFrame(
        {
            "topic_code": ["TOPIC_A", "TOPIC_B", "UNKNOWN"],
            "canonical_label": ["策略", "宏观", "未知"],
        }
    )
    staging_manifest = {
        "schema_version": "research_corpus_staging.v1",
        "config_hash": config_hash,
        "corpus_config_hash": corpus_config_hash,
        "source_matrix": "mac_cn_doc_research_word_pit_text",
        "source_matrix_hash": source_hash,
        "corpus_start": "2016-06-26 00:00:00",
        "corpus_end": "2022-12-31 23:59:59",
        "topic_registry_version": registry_version,
        "pipeline_contract_hash": "e" * 64,
        "source_document_count": 2,
        "complete_record_count": 2,
        "incomplete_record_count": 0,
        "require_complete": True,
    }
    topic_manifest = {
        "config_hash": config_hash,
        "corpus_config_hash": corpus_config_hash,
        "source_matrix_hash": source_hash,
        "corpus_start": "2016-06-26 00:00:00",
        "corpus_end": "2022-12-31 23:59:59",
        "registry_version": registry_version,
    }
    return (
        module,
        source,
        documents,
        registry,
        staging_manifest,
        topic_manifest,
    )


def test_four_document_matrices_have_identical_axes_and_cell_semantics():
    (
        module,
        source,
        documents,
        registry,
        staging_manifest,
        topic_manifest,
    ) = _fixtures()
    frames = module.project_research_document_matrices(
        source,
        documents,
        registry,
        staging_manifest,
        topic_manifest,
    )

    assert tuple(frames) == tuple(module.OUTPUT_CHANNELS)
    for frame in frames.values():
        assert frame.index.equals(source.index)
        assert frame.columns.tolist() == ["TOPIC_A", "TOPIC_B", "UNKNOWN"]
    title = frames["mac_cn_doc_research_pit_title"]
    body = frames["mac_cn_doc_research_pit_body"]
    assert title.iloc[0]["TOPIC_A"] == "标题一"
    assert title.iloc[0]["TOPIC_B"] == "标题一"
    assert pd.isna(title.iloc[0]["UNKNOWN"])
    assert title.iloc[1]["UNKNOWN"] == "标题二"
    assert body.iloc[1]["UNKNOWN"] == ""


def test_document_matrix_class_declares_all_outputs_as_literals():
    module = _module()
    matrix_cls = module.AgentMarketResearchTrainingDocumentMatrices
    assert matrix_cls.matrix_name == "mac_cn_doc_research_pit_title"
    assert tuple(output.matrix_name for output in matrix_cls.outputs) == tuple(
        module.OUTPUT_CHANNELS
    )
