from __future__ import annotations

import asyncio
from pathlib import Path

import pandas as pd
import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.market_data_mcp import (
    create_market_data_mcp,
)
from factor.panyue.agent_market_research_training.exploration.market_news_search import (
    MarketNewsSearchError,
    SmartagMarketNewsSearch,
)
from matrix.ricequant.cn_cs_news_sentiment import (
    SEARCH_CORPUS_MATRIX as API_SEARCH_CORPUS_MATRIX,
)
from matrix.ricequant.cn_cs_news_sentiment import (
    normalize_ricequant_stock_news,
)
from matrix.ricequant.cn_news_smartag import (
    NEWS_DELIVERY_IDENTITY_FIELDS,
    SEARCH_CORPUS_MATRIX,
    _duplicate_delivery_sources_from_frames,
    build_event_evidence,
    normalize_smartag_news_events,
)
from quant_core.matrix import MatrixAdapter, store

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _news_row(
    *,
    operation: str,
    news_id: str,
    news_ts: str,
    news_original_ts: str | None,
    title: str,
    summary: str,
    whitelist_flag: int = 0,
    source_row_number: int,
) -> dict[str, object]:
    return {
        "operation": operation,
        "news_id": news_id,
        "news_ts": news_ts,
        "news_original_ts": news_original_ts,
        "news_title": title,
        "news_title_cn": "",
        "news_summary": summary,
        "news_source": "fixture",
        "news_url": f"https://example.test/{news_id}",
        "whitelist_flag": whitelist_flag,
        "capture_ts": f"2021-06-{source_row_number:02d} 12:00:00+00:00",
        "source_path_rel": f"{source_row_number}.csv",
        "source_file_sha256": f"{source_row_number:064x}",
        "source_row_number": source_row_number,
    }


def _raw_versions() -> pd.DataFrame:
    return pd.DataFrame(
        [
            _news_row(
                operation="A",
                news_id="n1",
                news_ts="2021-06-01 09:00:00",
                news_original_ts="2021-06-01 08:00:00",
                title="初始标题",
                summary="初始摘要",
                source_row_number=1,
            ),
            _news_row(
                operation="U",
                news_id="n1",
                news_ts="2021-06-02 09:00:00",
                news_original_ts="2021-06-01 08:00:00",
                title="更新标题",
                summary="更新摘要",
                source_row_number=2,
            ),
            _news_row(
                operation="D",
                news_id="n1",
                news_ts="2021-06-03 09:00:00",
                news_original_ts="2021-06-01 08:00:00",
                title="",
                summary="",
                source_row_number=3,
            ),
            _news_row(
                operation="A",
                news_id="n2",
                news_ts="2021-06-02 10:00:00",
                news_original_ts="2021-06-02 09:30:00",
                title="持续有效",
                summary="有效摘要",
                source_row_number=4,
            ),
        ]
    )


def _api_news_row(
    *,
    secu_code: str,
    news_id: int,
    datetime: str,
    original_time: str,
    title: str,
    pit_valid: bool = True,
) -> dict[str, object]:
    return {
        "secu_code": secu_code,
        "datetime": datetime,
        "news_id": news_id,
        "title": title,
        "original_time": original_time,
        "url": f"https://example.test/api/{news_id}",
        "source": "rq-fixture",
        "pit_valid": pit_valid,
        "capture_ts": "2024-08-02 00:00:00+00:00",
        "source_api": "news.get_stock_news",
        "query_start": "2024-08-01",
        "query_end": "2024-08-31",
    }


def _event_label(
    event_code: str,
    news_id: str,
    news_ts: str,
    row_number: int,
) -> dict[str, object]:
    return {
        "operation": "A",
        "event_code": event_code,
        "chinese_name": f"事件{event_code}",
        "news_id": news_id,
        "news_ts": news_ts,
        "capture_ts": "2021-06-02 12:00:00+00:00",
        "source_path_rel": "label.csv",
        "source_file_sha256": f"{row_number:064x}",
        "source_row_number": row_number,
    }


def _event_dictionary(
    event_code: str,
    importance: int,
    inclusion_date: str,
    row_number: int,
) -> dict[str, object]:
    return {
        "operation": "A",
        "event_code": event_code,
        "event_name": f"事件{event_code}",
        "event_importance": importance,
        "inclusion_date": inclusion_date,
        "update_time": inclusion_date,
        "capture_ts": "2021-06-02 12:00:00+00:00",
        "source_path_rel": "dictionary.csv",
        "source_file_sha256": f"{row_number:064x}",
        "source_row_number": row_number,
    }


def test_smartag_corpus_preserves_revisions_without_topic_projection() -> None:
    result = normalize_smartag_news_events(_raw_versions())
    records = result.records
    n1 = records.loc[records.index.get_level_values("document_id") == "ricequant:smartag:news:n1"]

    assert n1["operation"].tolist() == ["A", "U", "D"]
    assert n1.iloc[1]["title"] == "更新标题"
    assert n1.iloc[2]["title"] == ""
    assert not bool(n1.iloc[2]["is_active"])
    assert n1.index.get_level_values("biz_date").nunique() == 1
    assert not any("topic" in str(column).lower() for column in records.columns)


def test_ricequant_api_news_aggregates_stock_associations_and_quarantines_pit() -> None:
    raw = pd.DataFrame(
        [
            _api_news_row(
                secu_code="000001.SZ",
                news_id=100,
                datetime="2024-08-01 10:00:00",
                original_time="2024-08-01 09:00:00",
                title="流动性边际改善",
            ),
            _api_news_row(
                secu_code="600000.SH",
                news_id=100,
                datetime="2024-08-01 10:00:00",
                original_time="2024-08-01 09:00:00",
                title="流动性边际改善",
            ),
            _api_news_row(
                secu_code="000002.SZ",
                news_id=101,
                datetime="2024-08-01 08:00:00",
                original_time="2024-08-01 09:00:00",
                title="时间倒挂",
                pit_valid=False,
            ),
        ]
    )

    result = normalize_ricequant_stock_news(raw)

    assert len(result.records) == 1
    assert result.quarantine_counts == {"datetime_before_original_time": 1}
    assert result.collapsed_association_rows == 1
    assert result.records.index.get_level_values("document_id").tolist() == [
        "ricequant:api-news:100"
    ]
    assert int(result.records.iloc[0]["related_security_count"]) == 2
    assert set(result.records.iloc[0]["related_secu_codes"].split("\x1e")) == {
        "000001.SZ",
        "600000.SH",
    }
    assert result.records["summary"].eq("").all()
    assert not any("emotion" in str(column) for column in result.records.columns)


def test_same_timestamp_conflicts_are_quarantined_across_batches() -> None:
    raw = pd.concat(
        [_raw_versions(), _raw_versions().iloc[[0]]],
        ignore_index=True,
    )
    result = normalize_smartag_news_events(raw)

    assert result.quarantine_counts["ambiguous_same_news_id_ts"] == 2
    assert len(result.records) == len(raw) - 2


def test_exact_duplicate_delivery_files_are_folded_before_conflict_gate() -> None:
    first = _raw_versions().iloc[:2].copy()
    first["source_path_rel"] = "20231101/news_info.zip"
    first["source_file_sha256"] = "a" * 64
    first["source_row_number"] = [1, 2]
    duplicate = first.copy()
    duplicate["source_path_rel"] = "20231201/news_info.zip"
    duplicate["source_file_sha256"] = "b" * 64

    audit = _duplicate_delivery_sources_from_frames(
        (first, duplicate),
        identity_fields=NEWS_DELIVERY_IDENTITY_FIELDS,
        year="2023",
    )

    assert audit.duplicate_source_hashes == frozenset({"b" * 64})
    assert audit.duplicate_rows == 2
    assert audit.groups[0]["canonical_source"]["source_path_rel"] == (
        "20231101/news_info.zip"
    )


def test_same_shape_delivery_with_changed_content_is_not_folded() -> None:
    first = _raw_versions().iloc[:2].copy()
    first["source_path_rel"] = "a/news_info.zip"
    first["source_file_sha256"] = "a" * 64
    first["source_row_number"] = [1, 2]
    changed = first.copy()
    changed["source_path_rel"] = "b/news_info.zip"
    changed["source_file_sha256"] = "b" * 64
    changed.loc[changed.index[0], "news_title"] = "语义已变化"

    audit = _duplicate_delivery_sources_from_frames(
        (first, changed),
        identity_fields=NEWS_DELIVERY_IDENTITY_FIELDS,
        year="2023",
    )

    assert not audit.duplicate_source_hashes
    assert audit.duplicate_rows == 0


def test_event_importance_is_visible_only_after_dictionary_inclusion() -> None:
    labels = pd.DataFrame(
        [
            _event_label("E1", "n2", "2021-06-02 10:00:00", 1),
            _event_label("E2", "n2", "2021-06-02 10:00:00", 2),
        ]
    )
    dictionary = pd.DataFrame(
        [
            _event_dictionary("E1", 4, "2021-06-01", 1),
            _event_dictionary("E2", 5, "2021-07-01", 2),
        ]
    )
    result = build_event_evidence(labels, dictionary)
    row = result.evidence.iloc[0]

    assert set(row["event_codes"]) == {"E1", "E2"}
    assert int(row["max_event_importance"]) == 4
    assert int(row["distinct_event_count"]) == 2


def test_event_evidence_folds_exact_duplicate_delivery_file() -> None:
    original = _event_label("E1", "n2", "2021-06-02 10:00:00", 1)
    original["source_path_rel"] = "20231101/news_event_label.zip"
    original["source_file_sha256"] = "a" * 64
    duplicate = dict(original)
    duplicate["source_path_rel"] = "20231201/news_event_label.zip"
    duplicate["source_file_sha256"] = "b" * 64
    dictionary = pd.DataFrame(
        [_event_dictionary("E1", 4, "2021-06-01", 1)]
    )

    result = build_event_evidence(
        pd.DataFrame([original, duplicate]),
        dictionary,
    )

    assert len(result.evidence) == 1
    assert result.counters[
        "event_label_exact_delivery_duplicate_source_files"
    ] == 1
    assert result.counters["event_label_exact_delivery_duplicate_rows"] == 1
    assert result.counters["event_label_duplicate_key_rows"] == 0


def _search_records() -> pd.DataFrame:
    raw = pd.DataFrame(
        [
            _news_row(
                operation="A",
                news_id="n1",
                news_ts="2021-06-01 10:00:00",
                news_original_ts="2021-06-01 09:00:00",
                title="央行降准释放流动性",
                summary="资金面边际改善。",
                source_row_number=1,
            ),
            _news_row(
                operation="A",
                news_id="n2",
                news_ts="2021-06-02 10:00:00",
                news_original_ts="2021-06-02 09:00:00",
                title="行业盈利改善",
                summary="白名单来源的重要新闻。",
                whitelist_flag=1,
                source_row_number=2,
            ),
            _news_row(
                operation="A",
                news_id="n3",
                news_ts="2021-06-03 10:00:00",
                news_original_ts="2021-06-03 09:00:00",
                title="央行政策观察",
                summary="政策信号值得关注。" * 200,
                source_row_number=3,
            ),
            _news_row(
                operation="A",
                news_id="future",
                news_ts="2021-06-05 10:00:00",
                news_original_ts="2021-06-05 09:00:00",
                title="央行未来新闻",
                summary="查询截面不可见。",
                whitelist_flag=1,
                source_row_number=4,
            ),
        ]
    )
    evidence = pd.DataFrame(
        {
            "news_id": ["n1", "n2", "n3", "future"],
            "news_ts": pd.to_datetime(
                [
                    "2021-06-01 10:00:00",
                    "2021-06-02 10:00:00",
                    "2021-06-03 10:00:00",
                    "2021-06-05 10:00:00",
                ]
            ).tz_localize("Asia/Shanghai"),
            "event_codes": [["E1"], ["E2"], ["E3"], ["E4"]],
            "event_names": [["事件1"], ["事件2"], ["事件3"], ["事件4"]],
            "max_event_importance": pd.Series([1, 2, 4, 5], dtype="Int8"),
            "distinct_event_count": pd.Series([1, 1, 1, 1], dtype="Int16"),
        }
    )
    return normalize_smartag_news_events(
        raw,
        event_evidence=evidence,
    ).records


def _build_search_fixture(matrix_root: Path) -> None:
    records = _search_records()
    corpus_version = "a" * 64
    store.write_full_stream(
        matrix_root / SEARCH_CORPUS_MATRIX,
        [records.iloc[:2], records.iloc[2:]],
        manifest_factory=lambda: {
            "schema_version": "market_news_search_corpus_manifest.v1",
            "matrix_name": SEARCH_CORPUS_MATRIX,
            "contract_version": "smartag_market_news_search.v1",
            "corpus_version": corpus_version,
            "topic_tagging": False,
            "active_training_channel": False,
            "event_list_encoding": "ascii_record_separator_v1",
            "has_revisions_or_tombstones": False,
        },
    )
    api_records = normalize_ricequant_stock_news(
        pd.DataFrame(
            [
                _api_news_row(
                    secu_code="000001.SZ",
                    news_id=200,
                    datetime="2024-08-01 10:00:00",
                    original_time="2024-08-01 09:00:00",
                    title="央行释放流动性信号",
                ),
                _api_news_row(
                    secu_code="600000.SH",
                    news_id=200,
                    datetime="2024-08-01 10:00:00",
                    original_time="2024-08-01 09:00:00",
                    title="央行释放流动性信号",
                ),
                _api_news_row(
                    secu_code="000002.SZ",
                    news_id=201,
                    datetime="2024-08-01 11:00:00",
                    original_time="2024-08-01 10:00:00",
                    title="普通公司动态",
                ),
            ]
        )
    ).records
    store.write_full_stream(
        matrix_root / API_SEARCH_CORPUS_MATRIX,
        [api_records],
        manifest_factory=lambda: {
            "schema_version": "market_news_search_corpus_manifest.v1",
            "matrix_name": API_SEARCH_CORPUS_MATRIX,
            "contract_version": "smartag_market_news_search.v1",
            "corpus_version": "c" * 64,
            "topic_tagging": False,
            "active_training_channel": False,
            "event_list_encoding": "ascii_record_separator_v1",
            "has_revisions_or_tombstones": False,
            "ranking_fields": ["related_security_count"],
        },
    )


def test_stateless_news_search_is_pit_bounded_and_reproducible(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    _build_search_fixture(tmp_path)
    searcher = SmartagMarketNewsSearch(
        cfg,
        adapter=MatrixAdapter(matrix_root=tmp_path, code_style="ricequant"),
    )

    keyword = searcher.search(
        cfg,
        as_of="2021-06-04",
        lookback_days=4,
        keywords=["央行"],
        limit=10,
    )
    repeated = searcher.search(
        cfg,
        as_of="2021-06-04",
        lookback_days=4,
        keywords=["央行"],
        limit=10,
    )
    any_keyword = searcher.search(
        cfg,
        as_of="2021-06-04",
        lookback_days=4,
        keywords=["央行", "完全不存在的词"],
        match_mode="any",
        limit=10,
    )
    all_keyword = searcher.search(
        cfg,
        as_of="2021-06-04",
        lookback_days=4,
        keywords=["央行", "完全不存在的词"],
        match_mode="all",
        limit=10,
    )
    important = searcher.search(
        cfg,
        as_of="2021-06-04",
        lookback_days=4,
        limit=2,
    )

    assert keyword == repeated
    assert keyword["mode"] == "keyword"
    assert keyword["returned_count"] == 2
    assert any_keyword["returned_count"] == 2
    assert all_keyword["returned_count"] == 0
    assert keyword["items"][0]["document_id"].endswith(":n3")
    assert keyword["items"][0]["content_truncated"] is True
    assert len(keyword["items"][0]["summary"]) == 1200
    assert all(not item["document_id"].endswith(":future") for item in keyword["items"])
    assert important["mode"] == "important"
    assert important["items"][0]["document_id"].endswith(":n3")
    assert len(keyword["query_hash"]) == 64
    assert len(keyword["result_hash"]) == 64
    assert {item["adapter"] for item in keyword["corpus_sources"]} == {
        "smartag",
        "ricequant_stock_news",
    }

    try:
        searcher.search(
            cfg,
            as_of="",
            lookback_days=4,
        )
    except MarketNewsSearchError as exc:
        assert "as_of 必填" in str(exc)
    else:
        raise AssertionError("空 as_of 必须 fail closed")


def test_search_replays_latest_revision_and_tombstone(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    records = normalize_smartag_news_events(_raw_versions()).records
    store.write_full_stream(
        tmp_path / SEARCH_CORPUS_MATRIX,
        [records],
        manifest_factory=lambda: {
            "schema_version": "market_news_search_corpus_manifest.v1",
            "matrix_name": SEARCH_CORPUS_MATRIX,
            "contract_version": "smartag_market_news_search.v1",
            "corpus_version": "b" * 64,
            "topic_tagging": False,
            "active_training_channel": False,
            "event_list_encoding": "ascii_record_separator_v1",
            "has_revisions_or_tombstones": True,
        },
    )
    api_records = normalize_ricequant_stock_news(
        pd.DataFrame(
            [
                _api_news_row(
                    secu_code="000001.SZ",
                    news_id=200,
                    datetime="2024-08-01 10:00:00",
                    original_time="2024-08-01 09:00:00",
                    title="央行释放流动性信号",
                )
            ]
        )
    ).records
    store.write_full_stream(
        tmp_path / API_SEARCH_CORPUS_MATRIX,
        [api_records],
        manifest_factory=lambda: {
            "schema_version": "market_news_search_corpus_manifest.v1",
            "matrix_name": API_SEARCH_CORPUS_MATRIX,
            "contract_version": "smartag_market_news_search.v1",
            "corpus_version": "c" * 64,
            "topic_tagging": False,
            "active_training_channel": False,
            "event_list_encoding": "ascii_record_separator_v1",
            "has_revisions_or_tombstones": False,
            "ranking_fields": ["related_security_count"],
        },
    )
    searcher = SmartagMarketNewsSearch(
        cfg,
        adapter=MatrixAdapter(matrix_root=tmp_path, code_style="ricequant"),
    )

    before_delete = searcher.search(
        cfg,
        as_of="2021-06-02",
        lookback_days=5,
        keywords=["更新标题"],
        limit=10,
    )
    after_delete = searcher.search(
        cfg,
        as_of="2021-06-03",
        lookback_days=5,
        limit=10,
    )

    assert [item["title"] for item in before_delete["items"]] == ["更新标题"]
    assert not any(item["document_id"].endswith(":n1") for item in after_delete["items"])


def test_search_merges_ricequant_api_source_without_topic_projection(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    _build_search_fixture(tmp_path)
    searcher = SmartagMarketNewsSearch(
        cfg,
        adapter=MatrixAdapter(matrix_root=tmp_path, code_style="ricequant"),
    )

    result = searcher.search(
        cfg,
        as_of="2024-08-02",
        lookback_days=2,
        keywords=["流动性"],
        limit=10,
    )

    assert result["returned_count"] == 1
    assert result["items"][0]["source_adapter"] == "ricequant_stock_news"
    assert result["items"][0]["summary"] == ""

    important = searcher.search(
        cfg,
        as_of="2024-08-02",
        lookback_days=2,
        limit=1,
    )
    assert important["items"][0]["document_id"] == "ricequant:api-news:200"
    assert important["items"][0]["ranking_evidence"][
        "related_security_count"
    ] == 2


def test_news_search_enforces_frozen_research_horizon(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    _build_search_fixture(tmp_path)
    searcher = SmartagMarketNewsSearch(
        cfg,
        adapter=MatrixAdapter(matrix_root=tmp_path, code_style="ricequant"),
    )

    at_last_supported_day = searcher.search(
        cfg,
        as_of="2024-12-31",
        lookback_days=365,
        limit=10,
    )

    assert at_last_supported_day["study_horizon"]["sealed_years"] == [
        2022,
        2023,
        2024,
    ]
    assert at_last_supported_day["study_horizon"]["end_exclusive"].startswith(
        "2025-01-01T00:00:00"
    )
    with pytest.raises(
        MarketNewsSearchError,
        match="OUTSIDE_FROZEN_RESEARCH_HORIZON",
    ):
        searcher.search(
            cfg,
            as_of="2025-01-01",
            lookback_days=1,
            limit=10,
        )


def test_market_data_mcp_exposes_only_explicit_historical_query() -> None:
    cfg = load_project_config(CONFIG)
    server = create_market_data_mcp(cfg)
    tools = asyncio.run(server.list_tools())
    tool = next(item for item in tools if item.name == "search_market_news")

    assert server.settings.stateless_http is True
    assert set(tool.inputSchema["required"]) >= {
        "as_of",
        "lookback_days",
    }
    assert "keywords" in tool.inputSchema["properties"]
