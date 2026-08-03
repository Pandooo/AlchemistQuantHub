from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.corpus_pipeline import (
    CorpusStagingStore,
    ResearchCorpusProcessor,
    experiment_corpus_source,
    source_matrix_hash,
    split_source_spans,
)
from factor.panyue.agent_market_research_training.exploration.data_annotation import (
    SourceSpan,
)
from factor.panyue.agent_market_research_training.exploration.target_extraction import (
    FeaturePackError,
)
from factor.panyue.agent_market_research_training.exploration.topic_registry import (
    TopicRegistryBuilder,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class FakeRuntime:
    def invoke(self, cfg, request, *, system_prompt_path, output_schema_path):
        schema_name = Path(output_schema_path).name
        if schema_name == "topic_registry_discovery.v1.schema.json":
            payload = {
                "schema_version": "topic_registry_discovery.v1",
                "groups": [
                    {
                        "canonical_label": "A股策略",
                        "description": "A股市场策略研究",
                        "aliases": ["股票策略周报"],
                    }
                ],
                "unknown_labels": [],
            }
        elif schema_name == "document_annotation.v1.schema.json":
            source = request["input"]["source_spans"]
            payload = {
                "schema_version": "document_annotation.v1",
                "document_id": request["input"]["document_id"],
                "source_span_decisions": [
                    {
                        "source_span_id": item["source_span_id"],
                        "action": "drop",
                        "reason": "fixture拒绝样本",
                    }
                    for item in source
                ],
                "topic_suggestions": [
                    {"role": "primary", "topic_code": "UNKNOWN"}
                ],
                "quality_status": "reject",
            }
        else:
            raise AssertionError(f"fixture 不应进入 target: {schema_name}")
        return SimpleNamespace(
            payload=payload,
            model="gpt-5.6-terra",
            reasoning_effort="xhigh",
            cli_version="codex-cli fixture",
            prompt_hash="p" * 64,
            request_hash="q" * 64,
            response_hash="r" * 64,
            wall_time_ms=1,
        )


def _source_frame() -> pd.DataFrame:
    index = pd.MultiIndex.from_tuples(
        [
            (
                pd.Timestamp("2021-03-31 09:00:00"),
                pd.Timestamp("2021-03-31 09:00:00"),
                "mac:article:1",
            )
        ],
        names=["ann_date", "biz_date", "document_id"],
    )
    return pd.DataFrame(
        {
            "title": ["测试报告"],
            "content_text": ["第一段。\n第二段。"],
            "canonical_content_hash": ["a" * 64],
            "topic_titles_json": ['["股票策略周报"]'],
            "source_document_type": ["article"],
            "source_root_id": ["1"],
            "uploader": ["researcher"],
            "publish_ts": [pd.Timestamp("2021-03-31 09:00:00")],
        },
        index=index,
    )


def _source_frame_two_documents() -> pd.DataFrame:
    first = _source_frame()
    second_index = pd.MultiIndex.from_tuples(
        [
            (
                pd.Timestamp("2021-07-01 09:00:00"),
                pd.Timestamp("2021-07-01 09:00:00"),
                "mac:article:2",
            )
        ],
        names=first.index.names,
    )
    second = first.copy()
    second.index = second_index
    second["title"] = "测试报告二"
    second["canonical_content_hash"] = "b" * 64
    second["publish_ts"] = pd.Timestamp("2021-07-01 09:00:00")
    return pd.concat([first, second])


def test_split_source_spans_is_exactly_reversible() -> None:
    text = "第一段。\n\n第二段。"
    spans = split_source_spans(text)
    assert "".join(span.text for span in spans) == text
    assert len({span.source_span_id for span in spans}) == len(spans)


def test_corpus_pipeline_resumes_and_finalizes_via_cache_writer(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    store = CorpusStagingStore(cfg, root=tmp_path / "stage")
    processor = ResearchCorpusProcessor(
        cfg,
        runtime=FakeRuntime(),
        store=store,
    )
    source = _source_frame()
    registry, source_hash = processor.ensure_topic_registry(cfg, source)
    first = processor.process(cfg, source, registry)
    second = processor.process(cfg, source, registry)
    original_contract_hash = processor.pipeline_contract_hash
    processor.pipeline_contract_hash = "f" * 64
    contract_changed = processor.process(cfg, source, registry)
    processor.pipeline_contract_hash = original_contract_hash
    contract_restored = processor.process(cfg, source, registry)
    documents = store.finalize(
        cfg,
        source,
        registry,
        source_hash=source_hash,
        require_complete=True,
    )

    assert first == {"complete": 1, "failed": 0, "resumed": 0}
    assert second == {"complete": 0, "failed": 0, "resumed": 1}
    assert contract_changed == {"complete": 1, "failed": 0, "resumed": 0}
    assert contract_restored == {"complete": 1, "failed": 0, "resumed": 0}
    assert documents.loc["mac:article:1", "quality_status"] == "reject"
    assert documents.loc["mac:article:1", "clean_body"] == ""
    assert (store.root / "documents.parquet").is_file()
    assert (store.root / "topic_registry.parquet").is_file()
    assert len(source_matrix_hash(source)) == 64


def test_corpus_pipeline_processes_multiple_documents_with_configured_workers(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    store = CorpusStagingStore(cfg, root=tmp_path / "stage")
    processor = ResearchCorpusProcessor(
        cfg,
        runtime=FakeRuntime(),
        store=store,
    )
    source = _source_frame_two_documents()
    registry, _ = processor.ensure_topic_registry(cfg, source)

    result = processor.process(cfg, source, registry)

    assert result == {"complete": 2, "failed": 0, "resumed": 0}
    assert store.load_record(cfg, "mac:article:1")["status"] == "complete"
    assert store.load_record(cfg, "mac:article:2")["status"] == "complete"


def test_corpus_staging_reuses_semantic_records_across_non_corpus_config(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    root = tmp_path / "stage"
    source = _source_frame()
    first_store = CorpusStagingStore(cfg, root=root)
    first_processor = ResearchCorpusProcessor(
        cfg,
        runtime=FakeRuntime(),
        store=first_store,
    )
    registry, source_hash = first_processor.ensure_topic_registry(cfg, source)
    assert first_processor.process(cfg, source, registry)["complete"] == 1

    selected = load_project_config(CONFIG, experiment="glm_5_2_transfer")
    second_store = CorpusStagingStore(selected, root=root)
    second_processor = ResearchCorpusProcessor(
        selected,
        runtime=FakeRuntime(),
        store=second_store,
    )
    reused_registry, reused_source_hash = (
        second_processor.ensure_topic_registry(selected, source)
    )
    result = second_processor.process(
        selected,
        source,
        reused_registry,
    )
    documents = second_store.finalize(
        selected,
        source,
        reused_registry,
        source_hash=reused_source_hash,
        require_complete=True,
    )

    assert source_hash == reused_source_hash
    assert cfg.config_hash != selected.config_hash
    assert cfg.corpus_config_hash == selected.corpus_config_hash
    assert result == {"complete": 0, "failed": 0, "resumed": 1}
    assert documents.iloc[0]["config_hash"] == cfg.config_hash


def test_corpus_staging_migrates_alias_topics_and_promotes_removed_primary(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    source = _source_frame_two_documents()
    builder = TopicRegistryBuilder(cfg)
    prior_registry = builder.materialize(
        cfg,
        {"宏观与利率周报": 1, "国内数据/事件点评": 1},
        {
            "schema_version": "topic_registry_discovery.v1",
            "groups": [
                {
                    "canonical_label": "宏观与利率",
                    "description": "宏观与利率研究",
                    "aliases": ["宏观与利率周报"],
                },
                {
                    "canonical_label": "中国宏观",
                    "description": "中国宏观数据与事件研究",
                    "aliases": ["国内数据/事件点评"],
                },
            ],
            "unknown_labels": [],
        },
        effective_from="2016-06-26",
    )
    registry = builder.materialize(
        cfg,
        {"国内数据/事件点评": 1},
        {
            "schema_version": "topic_registry_discovery.v1",
            "groups": [
                {
                    "canonical_label": "中国宏观数据与事件研究",
                    "description": "中国宏观数据与事件研究",
                    "aliases": ["国内数据/事件点评"],
                }
            ],
            "unknown_labels": [],
        },
        effective_from="2016-06-26",
    )

    def code_for_alias(topic_registry, alias: str) -> str:
        return next(
            entry.topic_code
            for entry in topic_registry.entries
            if alias in entry.aliases
        )

    prior_macro = code_for_alias(prior_registry, "宏观与利率周报")
    prior_domestic = code_for_alias(prior_registry, "国内数据/事件点评")
    new_domestic = code_for_alias(registry, "国内数据/事件点评")

    class PriorRuntime(FakeRuntime):
        def invoke(self, cfg, request, *, system_prompt_path, output_schema_path):
            if Path(output_schema_path).name != "document_annotation.v1.schema.json":
                return super().invoke(
                    cfg,
                    request,
                    system_prompt_path=system_prompt_path,
                    output_schema_path=output_schema_path,
                )
            source_spans = request["input"]["source_spans"]
            document_id = request["input"]["document_id"]
            topics = (
                [
                    {"role": "primary", "topic_code": prior_macro},
                    {"role": "secondary", "topic_code": prior_domestic},
                ]
                if document_id == "mac:article:1"
                else [{"role": "primary", "topic_code": prior_domestic}]
            )
            return SimpleNamespace(
                payload={
                    "schema_version": "document_annotation.v1",
                    "document_id": document_id,
                    "source_span_decisions": [
                        {
                            "source_span_id": item["source_span_id"],
                            "action": "drop",
                            "reason": "fixture拒绝样本",
                        }
                        for item in source_spans
                    ],
                    "topic_suggestions": topics,
                    "quality_status": "reject",
                },
                model="gpt-5.6-terra",
                reasoning_effort="xhigh",
                cli_version="codex-cli fixture",
                prompt_hash="p" * 64,
                request_hash="q" * 64,
                response_hash="r" * 64,
                wall_time_ms=1,
            )

    source_hash = source_matrix_hash(source)
    prior_store = CorpusStagingStore(cfg, root=tmp_path / "prior")
    prior_store.write_topic_registry(
        cfg,
        prior_registry,
        source_hash=source_hash,
        discovery_source_hash=source_hash,
        discovery_document_count=len(source),
        invocation=SimpleNamespace(
            model="gpt-5.6-terra",
            reasoning_effort="xhigh",
            cli_version="codex-cli fixture",
            prompt_hash="p" * 64,
            request_hash="q" * 64,
            response_hash="r" * 64,
        ),
    )
    prior_processor = ResearchCorpusProcessor(
        cfg,
        runtime=PriorRuntime(),
        store=prior_store,
    )
    assert prior_processor.process(cfg, source, prior_registry)["complete"] == 2
    prior_store.finalize(
        cfg,
        source,
        prior_registry,
        source_hash=source_hash,
        require_complete=True,
    )

    class NoInvokeRuntime:
        def invoke(self, *args, **kwargs):
            raise AssertionError("确定性 staging 迁移不得调用 LLM")

    store = CorpusStagingStore(cfg, root=tmp_path / "current")
    processor = ResearchCorpusProcessor(
        cfg,
        runtime=NoInvokeRuntime(),
        store=store,
    )
    first = processor.migrate_from_previous_staging(
        cfg,
        source,
        registry,
        previous_root=prior_store.root,
    )
    second = processor.migrate_from_previous_staging(
        cfg,
        source,
        registry,
        previous_root=prior_store.root,
    )

    promoted = store.load_record(cfg, "mac:article:1")
    equivalent = store.load_record(cfg, "mac:article:2")
    audit = json.loads(promoted["migration_audit_json"])
    assert first == {
        "migrated": 2,
        "resumed": 0,
        "alias_equivalent": 1,
        "promoted_secondary": 1,
        "fallback_unknown": 0,
    }
    assert second["migrated"] == 0
    assert second["resumed"] == 2
    assert promoted["primary_topic_code"] == new_domestic
    assert promoted["secondary_topic_code"] is None
    assert equivalent["primary_topic_code"] == new_domestic
    assert audit["llm_reinvoked"] is False
    assert audit["source_span_decisions_revalidated"] is True


def test_topic_registry_discovery_never_reads_historical_test_labels(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    source = _source_frame_two_documents()
    source.loc[
        source.index.get_level_values("document_id") == "mac:article:2",
        "topic_titles_json",
    ] = '["测试期新增标签"]'

    class CaptureRuntime(FakeRuntime):
        def __init__(self) -> None:
            self.source_topics = []

        def invoke(self, cfg, request, *, system_prompt_path, output_schema_path):
            if Path(output_schema_path).name == (
                "topic_registry_discovery.v1.schema.json"
            ):
                self.source_topics = request["source_topics"]
            return super().invoke(
                cfg,
                request,
                system_prompt_path=system_prompt_path,
                output_schema_path=output_schema_path,
            )

    runtime = CaptureRuntime()
    processor = ResearchCorpusProcessor(
        cfg,
        runtime=runtime,
        store=CorpusStagingStore(cfg, root=tmp_path / "stage"),
    )
    processor.ensure_topic_registry(cfg, source)

    assert runtime.source_topics == [
        {"label": "股票策略周报", "document_count": 1}
    ]


def test_first_fold_corpus_excludes_years_after_sealed_validation() -> None:
    cfg = load_project_config(CONFIG)
    source = _source_frame_two_documents()
    future = _source_frame().copy()
    future.index = pd.MultiIndex.from_tuples(
        [
            (
                pd.Timestamp("2023-01-01 09:00:00"),
                pd.Timestamp("2023-01-01 09:00:00"),
                "mac:article:future",
            )
        ],
        names=source.index.names,
    )
    future["publish_ts"] = pd.Timestamp("2023-01-01 09:00:00")

    selected = experiment_corpus_source(
        cfg,
        pd.concat([source, future]),
    )

    assert "mac:article:future" not in set(
        selected.index.get_level_values("document_id")
    )


def test_target_validation_failure_is_resampled_under_same_contract(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)

    class RetryRuntime:
        def __init__(self):
            self.calls = 0

        def invoke(
            self,
            cfg,
            request,
            *,
            system_prompt_path,
            output_schema_path,
        ):
            del cfg, request, system_prompt_path, output_schema_path
            self.calls += 1
            return SimpleNamespace(
                payload={"attempt": self.calls},
                model="gpt-5.6-terra",
                reasoning_effort="xhigh",
                cli_version="codex-cli fixture",
                prompt_hash="p" * 64,
                request_hash="q" * 64,
                response_hash=str(self.calls) * 64,
                wall_time_ms=1,
            )

    class RetryExtractor:
        def validate(self, cfg, *, document_id, source_spans, response):
            del cfg, document_id, source_spans
            if response["attempt"] == 1:
                raise FeaturePackError("fixture dangling reference")
            return SimpleNamespace(payload_hash="ok")

    runtime = RetryRuntime()
    processor = ResearchCorpusProcessor(
        cfg,
        runtime=runtime,
        store=CorpusStagingStore(cfg, root=tmp_path / "stage"),
    )
    processor.target_extractor = RetryExtractor()
    feature_pack, invocation, audit = (
        processor._invoke_target_with_validation_retry(
            cfg,
            target_request={"runtime": {}},
            document_id="mac:article:retry",
            source_spans=(SourceSpan("span", "text"),),
        )
    )

    assert runtime.calls == 2
    assert feature_pack.payload_hash == "ok"
    assert invocation.response_hash == "2" * 64
    assert [item["passed"] for item in audit] == [False, True]
