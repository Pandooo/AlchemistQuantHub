from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from factor.panyue.agent_market_research_training.exploration_v0_58_0.training_features import (
    ARTICLE_MATRIX_NAME,
    EXPECTED_SECTIONS,
    PROJECT_ROOT,
    PROMPT_PATH,
    PipelineConfig,
    QoderConfig,
    build_label_sample_manifest,
    build_split_assignments,
    extract_feature_pack,
    flatten_feature_packs,
    label_documents,
    normalize_text,
    parse_qoder_envelope,
    prepare_corpus,
    read_article_matrix,
    run_pipeline,
    validate_feature_pack,
)
from quant_core.matrix import store


def _sample_documents(years: tuple[int, ...] = (2020,)) -> pd.DataFrame:
    rows = []
    for offset, year in enumerate(years):
        rows.append(
            {
                "document_id": f"mac:article:{offset:015d}",
                "document_type": "word",
                "source_root_id": f"{offset:015d}",
                "title": "流动性与盈利的核心矛盾",
                "subtitle": "",
                "uploader": "researcher",
                "publish_ts": f"{year}-06-30T10:00:00",
                "content_hash": f"source-{offset}",
            }
        )
    return pd.DataFrame(rows)


def _sample_blocks(documents: pd.DataFrame) -> pd.DataFrame:
    text = (
        "社融增速连续三个月回升，银行间流动性保持宽松，但工业企业利润同比仍在下降。"
        "估值修复与盈利下修构成当前核心矛盾。若信用扩张能够传导至企业收入，权益风险偏好可能继续改善；"
        "若房地产销售再次走弱并拖累居民信用，流动性改善将难以转化为盈利。"
        "报告因此建议观察社融、地产销售和盈利预期三个反转指标。"
    )
    rows: list[dict[str, Any]] = []
    for document_id in documents["document_id"]:
        rows.extend(
            [
                {
                    "block_id": f"{document_id}:heading",
                    "document_id": document_id,
                    "order_path": "000001",
                    "block_type": "heading",
                    "title": "核心判断",
                    "text_plain": "核心判断",
                    "payload_json": "{}",
                },
                {
                    "block_id": f"{document_id}:text",
                    "document_id": document_id,
                    "order_path": "000002",
                    "block_type": "text",
                    "title": "",
                    "text_plain": text,
                    "payload_json": "{}",
                },
            ]
        )
    return pd.DataFrame(rows)


def _sample_content() -> str:
    return (
        "社融增速连续三个月回升，银行间流动性保持宽松，但工业企业利润同比仍在下降。"
        "估值修复与盈利下修构成当前核心矛盾。若信用扩张能够传导至企业收入，权益风险偏好可能继续改善；"
        "若房地产销售再次走弱并拖累居民信用，流动性改善将难以转化为盈利。"
        "报告因此建议观察社融、地产销售和盈利预期三个反转指标。"
    )


def _write_article_matrix(matrix_root: Path, documents: pd.DataFrame) -> None:
    rows: list[dict[str, Any]] = []
    index_rows: list[tuple[pd.Timestamp, pd.Timestamp, str]] = []
    for document in documents.to_dict(orient="records"):
        publish_ts = pd.Timestamp(document["publish_ts"])
        document_id = str(document["document_id"])
        content = _sample_content()
        rows.append(
            {
                "source_root_id": document["source_root_id"],
                "title": document["title"],
                "subtitle": document.get("subtitle", ""),
                "uploader": document.get("uploader", ""),
                "publish_ts": publish_ts,
                "content_text": content,
                "canonical_content_hash": f"matrix-{document_id}",
                "has_text": True,
                "is_text_trainable": True,
                "text_source_policy": "oracle_text_graph_only_v1",
                "unresolved_ref_count": 0,
            }
        )
        index_rows.append((publish_ts, publish_ts, document_id))
    frame = pd.DataFrame(
        rows,
        index=pd.MultiIndex.from_tuples(
            index_rows, names=["ann_date", "biz_date", "document_id"]
        ),
    )
    store.write_full(store.matrix_dir(matrix_root, ARTICLE_MATRIX_NAME), frame)


def _write_phrase_assets(phrase_root: Path, documents: pd.DataFrame) -> None:
    phrase_root.mkdir(parents=True)
    occurrences: list[dict[str, Any]] = []
    occurrence_ids: list[str] = []
    surface = "核心矛盾"
    for ordinal, document in enumerate(documents.to_dict(orient="records")):
        occurrence_id = f"occ-{ordinal}"
        occurrence_ids.append(occurrence_id)
        occurrences.append(
            {
                "occurrence_id": occurrence_id,
                "document_id": document["document_id"],
                "surface_text": surface,
                "normalized_phrase": surface,
                "category": "C",
                "confidence": 0.9,
                "publish_ts": document["publish_ts"],
                "surface_start": _sample_content().find(surface),
                "candidate_source": "llm_extractor",
            }
        )
    assets = pd.DataFrame(
        [
            {
                "phrase_id": "phrase-1",
                "phrase_key": surface,
                "sense_id": "sense-1",
                "normalized_phrase": surface,
                "surface_forms_json": json.dumps([surface], ensure_ascii=False),
                "categories_predicted_json": '["C"]',
                "source_occurrence_ids_json": json.dumps(occurrence_ids),
                "phrase_type": "jargon",
                "score_total": 17,
                "asset_decision": "accepted_jargon",
                "meaning_in_context": "决定市场运行方向的主导约束",
                "use_when": "比较相反力量并识别主导项",
                "do_not_use_when": "只是在罗列普通分歧",
                "inference": "来自报告原文",
            }
        ]
    )
    pd.DataFrame(occurrences).to_parquet(
        phrase_root / "candidate_occurrence_augmented.parquet"
    )
    assets.to_parquet(phrase_root / "professional_phrase_assets.parquet")


def _valid_pack(document_id: str, span_id: str) -> dict[str, Any]:
    sections = {section: {} for section in EXPECTED_SECTIONS}
    sections["1_primary_request_and_intent"] = {
        "report_objective": "判断流动性改善能否传导至盈利",
        "scope": ["A股"],
        "explicit_questions": ["流动性是否能驱动盈利改善"],
    }
    sections["2_key_market_concepts_and_regime"] = {
        "concepts": ["社融", "盈利"],
        "market_regime": ["流动性宽松"],
    }
    sections["3_reference_data_and_evidence"] = {
        "evidence_items": [
            {
                "evidence_id": "e1",
                "surface_text": "社融增速连续三个月回升",
                "standardized_concept": "社会融资规模增速",
                "entity_scope": "中国宏观",
                "indicator": "社融增速",
                "source": "报告",
                "time_range": "近三个月",
                "frequency": "月",
                "value_or_direction": "回升",
                "comparison_basis": "趋势",
                "evidence_role": "驱动",
                "source_span_ids": [span_id],
                "confidence": 0.9,
            }
        ]
    }
    sections["4_core_conflicts"] = {
        "conflict_cards": [
            {
                "conflict_id": "c1",
                "force_a": "流动性改善",
                "force_b": "盈利下修",
                "binding_constraint": "信用向收入传导",
                "dominant_force": "盈利下修",
                "transmission_path": ["edge1"],
                "time_horizon": "中期",
                "resolution": "待验证",
                "reversal_signals": ["盈利预期"],
                "evidence_refs": ["e1"],
                "source_span_ids": [span_id],
            }
        ],
        "primary_conflict_id": "c1",
    }
    sections["5_causal_logic_and_problem_solving"] = {
        "causal_edges": [
            {
                "edge_id": "edge1",
                "source_node": "信用扩张",
                "relation": "推动",
                "target_node": "企业收入",
                "sign": "positive",
                "lag": "1-2季",
                "conditions": ["地产企稳"],
                "failure_conditions": ["居民信用收缩"],
                "evidence_refs": ["e1"],
                "source_span_ids": [span_id],
            }
        ],
        "complete_chains": [{"chain_id": "chain1", "path": ["edge1"]}],
    }
    sections["6_conclusions_and_market_mapping"] = {
        "conclusions": [
            {
                "conclusion_id": "k1",
                "claim": "盈利企稳前估值修复空间受限",
                "horizon": "中期",
                "confidence": 0.7,
                "evidence_refs": ["e1"],
                "causal_chain_refs": ["chain1"],
                "conflict_refs": ["c1"],
                "source_span_ids": [span_id],
            }
        ]
    }
    sections["7_errors_revisions_invalidations_pending"] = {
        "pending_questions": ["地产销售能否企稳"]
    }
    sections["8_current_state_provenance_handoff"] = {
        "current_dominant_view": "盈利约束估值修复",
        "current_working_model": "社融→收入→盈利，但地产是约束",
        "source_span_index": [span_id],
    }
    return {
        "schema_version": "report_feature_pack.v1",
        "document_id": document_id,
        "sections": sections,
    }


def test_prepare_corpus_normalizes_spans_chunks_and_dedup() -> None:
    documents = _sample_documents((2020, 2021))
    documents.loc[1, "content_hash"] = "other-source"
    blocks = _sample_blocks(documents)

    originals, spans, chunks, dedup, audit = prepare_corpus(
        documents,
        blocks,
        config=PipelineConfig(minimum_document_tokens=20),
    )

    assert normalize_text("Ａ股\u00a0  测试") == "A股 测试"
    assert len(originals) == 2
    assert spans.groupby("document_id")["token_end"].max().min() > 20
    assert (spans["token_end"] - spans["token_start"]).max() <= 20
    assert chunks["token_count"].max() <= 500
    assert dedup["is_exact_duplicate"].all()
    assert originals["markdown"].str.contains("report_document_json").all()
    assert not audit["event_type"].eq("empty_document").any()


def test_prepare_corpus_treats_visual_body_html_as_paragraph() -> None:
    documents = _sample_documents()
    blocks = _sample_blocks(documents)
    blocks.loc[
        blocks["block_type"].eq("text"), "block_type"
    ] = "body_html_enrichment"

    originals, _, _, _, audit = prepare_corpus(
        documents,
        blocks,
        config=PipelineConfig(minimum_document_tokens=20),
    )

    assert "社融增速连续三个月回升" in originals.iloc[0]["markdown"]
    assert not audit["event_type"].eq("empty_document").any()


def test_long_block_chunk_span_overlap_is_interval_exact() -> None:
    documents = _sample_documents()
    blocks = _sample_blocks(documents)
    blocks.loc[blocks["block_type"].eq("text"), "text_plain"] = (
        "流动性改善推动风险偏好上升，但盈利约束仍然存在。"
        * 180
    )
    _, spans, chunks, _, _ = prepare_corpus(
        documents,
        blocks,
        config=PipelineConfig(
            minimum_document_tokens=20,
            chunk_tokens_max=120,
            chunk_tokens_min=60,
            chunk_overlap_tokens=20,
        ),
    )

    for chunk in chunks.to_dict(orient="records"):
        expected = set(
            spans.loc[
                spans["token_start"].lt(chunk["token_end"])
                & spans["token_end"].gt(chunk["token_start"]),
                "span_id",
            ].astype(str)
        )
        actual = set(json.loads(chunk["atomic_span_ids_json"]))
        assert actual == expected


def test_qoder_envelope_pack_parser_and_validator() -> None:
    pack = _valid_pack("doc-1", "span_" + "a" * 24)
    model_text = (
        "<analysis>覆盖完整</analysis><report_feature_pack>"
        + json.dumps(pack, ensure_ascii=False)
        + "</report_feature_pack>"
    )
    envelope = json.dumps(
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": model_text,
        },
        ensure_ascii=False,
    )
    result, outer = parse_qoder_envelope(envelope)
    parsed, analysis = extract_feature_pack(result)

    assert outer["subtype"] == "success"
    assert analysis == "覆盖完整"
    assert validate_feature_pack(
        parsed,
        document_id="doc-1",
        known_span_ids={"span_" + "a" * 24},
    ) == []
    assert PROMPT_PATH.read_text(encoding="utf-8") in (
        PROJECT_ROOT
        / "factor/panyue/agent_market_research_training/SPEC_v0.58.0.md"
    ).read_text(encoding="utf-8")


def test_label_repairs_once_and_flattens_features() -> None:
    documents = _sample_documents()
    blocks = _sample_blocks(documents)
    originals, spans, _, _, _ = prepare_corpus(
        documents,
        blocks,
        config=PipelineConfig(minimum_document_tokens=20),
    )
    document_id = str(originals.iloc[0]["document_id"])
    span_id = str(spans.iloc[0]["span_id"])

    class FakeQoder:
        config = QoderConfig(attempts=2)

        def __init__(self) -> None:
            self.calls = 0

        def invoke(self, attachment_text: str, *, repair: bool) -> tuple[str, dict[str, Any]]:
            self.calls += 1
            assert document_id in attachment_text
            if not repair:
                return '{"schema_version":"bad"}', {}
            pack = _valid_pack(document_id, span_id)
            return (
                "<analysis>已修复</analysis><report_feature_pack>"
                + json.dumps(pack, ensure_ascii=False)
                + "</report_feature_pack>",
                {},
            )

    client = FakeQoder()
    checkpoint_sizes: list[int] = []
    packs, audit = label_documents(
        originals,
        spans,
        client=client,  # type: ignore[arg-type]
        prompt_text="test prompt",
        checkpoint=lambda frame: checkpoint_sizes.append(len(frame)),
    )
    flattened = flatten_feature_packs(packs, originals)

    assert client.calls == 2
    assert packs.iloc[0]["status"] == "valid"
    assert packs.iloc[0]["attempts"] == 2
    assert checkpoint_sizes and set(checkpoint_sizes) == {1}
    assert audit.empty
    assert len(flattened["evidence_items"]) == 1
    assert len(flattened["causal_edges"]) == 1
    assert len(flattened["causal_chains"]) == 1
    assert len(flattened["conflict_cards"]) == 1
    assert len(flattened["conclusions"]) == 1


def test_qoder_timeout_is_deferred_instead_of_immediate_repair() -> None:
    documents = _sample_documents()
    blocks = _sample_blocks(documents)
    originals, spans, _, _, _ = prepare_corpus(
        documents,
        blocks,
        config=PipelineConfig(minimum_document_tokens=20),
    )

    class TimeoutQoder:
        config = QoderConfig(attempts=2)

        def __init__(self) -> None:
            self.calls = 0

        def invoke(
            self,
            attachment_text: str,
            *,
            repair: bool,
        ) -> tuple[str, dict[str, Any]]:
            del attachment_text, repair
            self.calls += 1
            raise subprocess.TimeoutExpired("qodercli", 600)

    client = TimeoutQoder()
    packs, audit = label_documents(
        originals,
        spans,
        client=client,  # type: ignore[arg-type]
        prompt_text="test prompt",
    )

    assert client.calls == 1
    assert packs.iloc[0]["status"] == "failed"
    assert packs.iloc[0]["attempts"] == 1
    assert "TimeoutExpired" in packs.iloc[0]["error"]
    assert audit.iloc[0]["event_type"] == "feature_pack_failed"


def test_existing_valid_pack_is_not_reused_outside_current_label_sample() -> None:
    documents = _sample_documents()
    blocks = _sample_blocks(documents)
    originals, spans, _, _, _ = prepare_corpus(
        documents,
        blocks,
        config=PipelineConfig(minimum_document_tokens=20),
    )
    existing = pd.DataFrame(
        [
            {
                "document_id": originals.iloc[0]["document_id"],
                "document_hash": originals.iloc[0]["clean_content_hash"],
                "prompt_version": "report_feature_pack.v1",
                "extractor_version": "qodercli_feature_extractor.v1",
                "status": "valid",
            }
        ]
    )

    packs, _ = label_documents(
        originals,
        spans,
        client=None,
        prompt_text="test prompt",
        existing=existing,
        skip_llm=True,
        label_document_ids=set(),
    )

    assert packs.iloc[0]["status"] == "pending"


def test_walk_forward_assignments_use_prior_validation_and_test_years() -> None:
    documents = _sample_documents((2017, 2018, 2019, 2020, 2021))
    blocks = _sample_blocks(documents)
    originals, _, _, _, _ = prepare_corpus(
        documents,
        blocks,
        config=PipelineConfig(minimum_document_tokens=20),
    )
    assignments = build_split_assignments(originals, min_prior_years=3)
    fold = assignments.loc[assignments["split_id"] == "walk_forward_2021"]

    assert set(fold["role"]) == {"train", "validation", "test"}
    assert set(fold.loc[fold["role"] == "validation", "document_year"]) == {2020}
    assert set(fold.loc[fold["role"] == "test", "document_year"]) == {2021}
    assert fold.loc[fold["role"] == "train", "document_year"].max() == 2019


def test_label_sample_is_deterministic_stratified_and_canonical() -> None:
    documents = _sample_documents(tuple(range(2017, 2027)))
    labels = ("年度展望", "季度策略", "市场周报", "专题研究")
    documents["title"] = [
        f"{labels[index % len(labels)]}{2017 + index}" for index in range(len(documents))
    ]
    blocks = _sample_blocks(documents)
    originals, _, _, _, _ = prepare_corpus(
        documents,
        blocks,
        config=PipelineConfig(minimum_document_tokens=20),
    )
    originals["canonical_document_id"] = originals["document_id"]
    first = build_label_sample_manifest(originals, sample_size=5)
    second = build_label_sample_manifest(originals, sample_size=5)

    assert first["selected"].sum() == 5
    first_selected = first.loc[first["selected"]].sort_values("sample_rank")
    second_selected = second.loc[second["selected"]].sort_values("sample_rank")
    assert first_selected["sample_rank"].tolist() == [1, 2, 3, 4, 5]
    assert first_selected["document_id"].tolist() == second_selected["document_id"].tolist()
    assert first.loc[first["selected"], "stratum"].nunique() == 5


def test_skip_llm_pipeline_writes_complete_cache_contract(tmp_path: Path) -> None:
    matrix_root = tmp_path / "matrix"
    phrase_root = tmp_path / "phrases"
    output_root = tmp_path / "output"
    documents = _sample_documents()
    _write_article_matrix(matrix_root, documents)
    _write_phrase_assets(phrase_root, documents)

    result = run_pipeline(
        matrix_root=matrix_root,
        phrase_root=phrase_root,
        matrix_as_of="2020-12-31 23:59:59",
        output_root=output_root,
        pipeline_config=PipelineConfig(minimum_document_tokens=20),
        skip_llm=True,
    )

    expected = {
        "original_documents.parquet",
        "source_spans.parquet",
        "retrieval_chunks.parquet",
        "phrase_occurrences_pit.parquet",
        "phrase_assets_pit.parquet",
        "phrase_projection_audit.parquet",
        "dedup_clusters.parquet",
        "label_sample_manifest.parquet",
        "feature_packs.parquet",
        "meta_documents.parquet",
        "evidence_items.parquet",
        "causal_edges.parquet",
        "causal_chains.parquet",
        "conflict_cards.parquet",
        "conclusions.parquet",
        "split_assignments.parquet",
        "feature_audit.parquet",
        "feature_replay_index.parquet",
        "feature_build_summary.parquet",
        "meta.md",
        "FEATURE_AUDIT.md",
    }
    assert expected <= {path.name for path in output_root.iterdir()}
    assert result["feature_status"] == {"pending": 1}
    assert result["phrase_occurrences_pit"] == 1
    assert result["phrase_assets_semantic_eligible"] == 1
    occurrence = pd.read_parquet(output_root / "phrase_occurrences_pit.parquet").iloc[0]
    asset = pd.read_parquet(output_root / "phrase_assets_pit.parquet").iloc[0]
    assert occurrence["context_role"] == "target_label_or_strict_prior_retrieval"
    assert occurrence["source_span_ids_json"] != "[]"
    assert asset["visibility_rule"].endswith(
        "available_after_ts < target_publish_ts"
    )
    assert asset["cold_start_eligible"]
    assert "[[matrix/mac_cn_doc_article_pit_text|" in (
        output_root / "meta.md"
    ).read_text(encoding="utf-8")
    assert re.search(
        r"\[\[cache/.+/meta\|特征集元数据\]\]",
        (output_root / "FEATURE_AUDIT.md").read_text(encoding="utf-8"),
    )


def test_subset_run_cannot_shrink_existing_full_cache(tmp_path: Path) -> None:
    matrix_root = tmp_path / "matrix"
    phrase_root = tmp_path / "phrases"
    output_root = tmp_path / "output"
    documents = _sample_documents((2020, 2021))
    _write_article_matrix(matrix_root, documents)
    _write_phrase_assets(phrase_root, documents)
    run_pipeline(
        matrix_root=matrix_root,
        phrase_root=phrase_root,
        matrix_as_of="2021-12-31 23:59:59",
        output_root=output_root,
        pipeline_config=PipelineConfig(minimum_document_tokens=20),
        skip_llm=True,
    )

    with pytest.raises(ValueError, match="拒绝用子集运行覆盖"):
        run_pipeline(
            matrix_root=matrix_root,
            phrase_root=phrase_root,
            matrix_as_of="2021-12-31 23:59:59",
            output_root=output_root,
            pipeline_config=PipelineConfig(minimum_document_tokens=20),
            skip_llm=True,
            max_documents=1,
        )


def test_phrase_asset_semantics_fail_closed_when_future_source_is_outside_snapshot(
    tmp_path: Path,
) -> None:
    matrix_root = tmp_path / "matrix"
    phrase_root = tmp_path / "phrases"
    output_root = tmp_path / "output"
    documents = _sample_documents((2020, 2021))
    _write_article_matrix(matrix_root, documents)
    _write_phrase_assets(phrase_root, documents)

    result = run_pipeline(
        matrix_root=matrix_root,
        phrase_root=phrase_root,
        matrix_as_of="2020-12-31 23:59:59",
        output_root=output_root,
        pipeline_config=PipelineConfig(minimum_document_tokens=20),
        skip_llm=True,
    )

    loaded = read_article_matrix(
        matrix_root=matrix_root,
        matrix_as_of="2020-12-31 23:59:59",
    )
    asset = pd.read_parquet(output_root / "phrase_assets_pit.parquet").iloc[0]
    assert len(loaded) == 1
    assert result["phrase_occurrences_pit"] == 1
    assert not asset["all_source_occurrences_native"]
    assert not asset["semantic_context_eligible"]
    assert asset["pit_asset_decision"] == "blocked_incomplete_native_evidence"
    assert asset["meaning_in_context"] == ""
