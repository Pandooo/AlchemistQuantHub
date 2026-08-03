from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from factor.panyue.agent_market_research_training.exploration_v0_58_0.professional_phrase_assets import (
    run_phrase_asset_pipeline,
)
from factor.panyue.agent_market_research_training.exploration_v0_58_0.professional_phrase_seed_scan import (
    augment_candidate_occurrences,
    scan_seed_occurrences,
)
from factor.panyue.agent_market_research_training.exploration_v0_58_0.professional_phrases import (
    ExtractionBatch,
    ExtractionUnit,
    PhrasePipelineConfig,
    QoderPhraseClient,
    QoderPhraseConfig,
    _make_batch,
    _process_batch,
    assign_phrase_decisions,
    build_document_manifest,
    canonical_phrase_key,
    group_candidate_occurrences,
    pack_extraction_batches,
    parse_candidate_tsv,
    parse_phrase_description_tsv,
    parse_phrase_evaluation_tsv,
    recover_surface,
    render_batch_attachment,
    run_extraction,
    split_document_text,
    split_saturated_batch,
    validate_candidate_rows,
)


def _documents() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "document_id": "mac:article:000000000000001",
                "document_type": "word",
                "source_root_id": "000000000000001",
                "title": "测试报告",
                "uploader": "researcher",
                "publish_ts": "2020-01-01T00:00:00",
                "content_text": "第一处“深V”。第二处“深V”，并讨论MSCI“大考”。",
                "content_hash": "hash-1",
                "body_html_provenance_json": "{}",
            },
            {
                "document_id": "mac:report:000000000000002",
                "document_type": "ppt",
                "source_root_id": "000000000000002",
                "title": "空报告",
                "uploader": "researcher",
                "publish_ts": "2020-01-02T00:00:00",
                "content_text": "",
                "content_hash": "hash-2",
                "body_html_provenance_json": "{}",
            },
            {
                "document_id": "mac:article:000000000000003",
                "document_type": "word",
                "source_root_id": "000000000000003",
                "title": "时间冲突报告",
                "uploader": "researcher",
                "publish_ts": "2020-01-03T00:00:00",
                "content_text": "资产荒",
                "content_hash": "hash-3",
                "body_html_provenance_json": (
                    '{"pit_review_status":"blocked_temporal_conflict"}'
                ),
            },
        ]
    )


def test_document_manifest_keeps_missing_and_temporal_conflict() -> None:
    manifest = build_document_manifest(_documents()).set_index("document_id")

    assert len(manifest) == 3
    assert (
        manifest.loc[
            "mac:report:000000000000002", "coverage_status"
        ]
        == "missing_content"
    )
    assert not bool(
        manifest.loc["mac:report:000000000000002", "extract_eligible"]
    )
    assert bool(
        manifest.loc["mac:article:000000000000003", "extract_eligible"]
    )
    assert not bool(
        manifest.loc["mac:article:000000000000003", "pit_eligible"]
    )


def test_split_document_text_preserves_offsets_and_overlap() -> None:
    text = "  第一段资产荒。\n\n第二段存量博弈。\n\n第三段地量地价。  "
    units = split_document_text(
        "doc-1",
        text,
        max_chars=18,
        overlap_chars=3,
    )

    assert len(units) >= 2
    for unit in units:
        assert text[unit.char_start : unit.char_end] == unit.text
    reconstructed = "".join(unit.text for unit in units)
    for phrase in ("资产荒", "存量博弈", "地量地价"):
        assert phrase in reconstructed


def test_parse_tsv_and_quote_only_surface_recovery() -> None:
    rows, errors = parse_candidate_tsv(
        'doc-1|"深V"|深V|B|0.90\n'
        "doc-1|MSCI大考|MSCI大考|A|0.80"
    )
    assert not errors
    assert len(rows) == 2

    recovered, recovery, _ = recover_surface('"深V"', "市场走出“深V”。")
    assert recovered == "“深V”"
    assert recovery == "quote_glyph"

    recovered, recovery, _ = recover_surface(
        "MSCI大考", "马上迎来MSCI“大考”。"
    )
    assert recovered == "MSCI“大考”"
    assert recovery == "quote_insert_delete"

    recovered, recovery, position = recover_surface("不存在", "市场走出深V。")
    assert recovered == ""
    assert recovery == "failed"
    assert position == -1


def test_validation_binds_to_attached_unit_not_first_document_occurrence() -> None:
    documents = _documents().set_index("document_id").to_dict("index")
    text = documents["mac:article:000000000000001"]["content_text"]
    second_start = text.rfind("“深V”")
    unit = ExtractionUnit(
        unit_id="unit-1",
        document_id="mac:article:000000000000001",
        segment_index=1,
        segment_count=2,
        char_start=second_start,
        char_end=len(text),
        text=text[second_start:],
    )
    batch = _make_batch([unit])
    parsed, errors = parse_candidate_tsv(
        'mac:article:000000000000001|"深V"|深V|B|0.90'
    )
    assert not errors

    validated, errors = validate_candidate_rows(
        parsed,
        batch=batch,
        documents=documents,
    )

    assert not errors
    assert len(validated) == 1
    assert validated[0]["surface_start"] == second_start
    assert validated[0]["surface_text"] == "“深V”"


def test_pack_and_saturated_split_are_deterministic() -> None:
    units = [
        ExtractionUnit(
            unit_id=f"u{index}",
            document_id=f"d{index}",
            segment_index=0,
            segment_count=1,
            char_start=0,
            char_end=10,
            text="十" * 10,
        )
        for index in range(4)
    ]
    config = PhrasePipelineConfig(
        batch_documents=3,
        batch_chars=25,
        min_split_chars=4,
    )
    batches = pack_extraction_batches(units, config=config)
    assert [len(batch.units) for batch in batches] == [2, 2]

    children = split_saturated_batch(batches[0], config=config)
    assert len(children) == 2
    assert all(child.parent_batch_id == batches[0].batch_id for child in children)
    assert {unit.unit_id for child in children for unit in child.units} == {"u0", "u1"}

    single = _make_batch([units[0]])
    bisected = split_saturated_batch(single, config=config)
    assert len(bisected) == 2
    assert all(child.units[0].parent_unit_id == "u0" for child in bisected)


def test_process_batch_repairs_schema_and_reuses_checkpoint(tmp_path: Path) -> None:
    documents = _documents().set_index("document_id").to_dict("index")
    text = documents["mac:article:000000000000001"]["content_text"]
    unit = ExtractionUnit(
        unit_id="unit-1",
        document_id="mac:article:000000000000001",
        segment_index=0,
        segment_count=1,
        char_start=0,
        char_end=len(text),
        text=text,
    )
    batch = _make_batch([unit])

    class FakeClient:
        def __init__(self) -> None:
            self.config = QoderPhraseConfig(
                model="fake",
                provider_attempts=3,
                schema_attempts=2,
                provider_backoff_seconds=0,
            )
            self.prompt_hash = "prompt"
            self.system_prompt_hash = "system"
            self.calls = 0

        def call(self, *, attachment_path: Path, correction: str = "") -> dict:
            assert "<document>" in attachment_path.read_text(encoding="utf-8")
            self.calls += 1
            if self.calls == 1:
                result = "unknown|资产荒|资产荒|B|0.90"
            else:
                assert "unknown_document_id" in correction
                result = (
                    "mac:article:000000000000001|MSCI大考|"
                    "MSCI大考|A|0.90"
                )
            return {
                "envelope": {"type": "result", "subtype": "success"},
                "result": result,
                "stderr": "",
                "returncode": 0,
                "wall_time_seconds": 0.01,
            }

    client = FakeClient()
    record = _process_batch(
        batch,
        documents=documents,
        client=client,  # type: ignore[arg-type]
        checkpoint_root=tmp_path,
        force=False,
    )

    assert record["status"] == "valid"
    assert len(record["attempts"]) == 2
    assert record["rows"][0]["surface_text"] == "MSCI“大考”"
    assert client.calls == 2

    reused = _process_batch(
        batch,
        documents=documents,
        client=client,  # type: ignore[arg-type]
        checkpoint_root=tmp_path,
        force=False,
    )
    assert reused["status"] == "valid"
    assert client.calls == 2
    checkpoint = json.loads((tmp_path / f"{batch.batch_id}.json").read_text())
    assert checkpoint["status"] == "valid"


def test_render_attachment_carries_segment_provenance() -> None:
    documents = _documents().set_index("document_id").to_dict("index")
    text = documents["mac:article:000000000000001"]["content_text"]
    unit = ExtractionUnit(
        unit_id="unit-1",
        document_id="mac:article:000000000000001",
        segment_index=1,
        segment_count=2,
        char_start=5,
        char_end=len(text),
        text=text[5:],
    )
    batch = ExtractionBatch(batch_id="batch-1", units=(unit,))

    rendered = render_batch_attachment(batch, documents)

    assert "document_id: mac:article:000000000000001" in rendered
    assert "segment: 2/2" in rendered
    assert f"char_range: [5,{len(text)})" in rendered


def test_run_extraction_persists_complete_coverage_manifest(
    tmp_path: Path, monkeypatch
) -> None:
    def fake_call(
        self: QoderPhraseClient,
        *,
        attachment_path: Path,
        correction: str = "",
    ) -> dict:
        assert not correction
        assert attachment_path.exists()
        return {
            "envelope": {"type": "result", "subtype": "success"},
            "result": "NO_CANDIDATE",
            "stderr": "",
            "returncode": 0,
            "wall_time_seconds": 0.01,
        }

    monkeypatch.setattr(QoderPhraseClient, "call", fake_call)
    output_root = tmp_path / "phrases"

    metrics = run_extraction(
        documents=_documents(),
        output_root=output_root,
        pipeline_config=PhrasePipelineConfig(
            max_unit_chars=100,
            batch_documents=3,
            batch_chars=1_000,
        ),
        qoder_config=QoderPhraseConfig(model="fake", workers=1),
        prompt_text="prompt",
        system_prompt="system",
    )

    manifest = pd.read_parquet(output_root / "document_manifest.parquet")
    state = json.loads((output_root / "run_state.json").read_text())
    assert len(manifest) == 3
    assert int(manifest["selected_for_run"].sum()) == 2
    assert metrics["coverage_status"]["missing_content"] == 1
    assert state["status"] == "complete"
    assert (output_root / "PHRASE_AUDIT.md").exists()


def test_run_extraction_uses_fallback_only_after_primary_schema_failure(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[str] = []

    def fake_call(
        self: QoderPhraseClient,
        *,
        attachment_path: Path,
        correction: str = "",
    ) -> dict:
        calls.append(self.config.model)
        if self.config.model == "primary":
            result = (
                "mac:article:000000000000001|模型改写短语|"
                "模型改写短语|B|0.90"
            )
        else:
            result = (
                "mac:article:000000000000001|MSCI大考|"
                "MSCI大考|A|0.90"
            )
        return {
            "envelope": {"type": "result", "subtype": "success"},
            "result": result,
            "stderr": "",
            "returncode": 0,
            "wall_time_seconds": 0.01,
        }

    monkeypatch.setattr(QoderPhraseClient, "call", fake_call)
    output_root = tmp_path / "phrases"
    metrics = run_extraction(
        documents=_documents().iloc[:1],
        output_root=output_root,
        pipeline_config=PhrasePipelineConfig(
            max_unit_chars=100,
            batch_documents=1,
            batch_chars=1_000,
        ),
        qoder_config=QoderPhraseConfig(
            model="primary",
            workers=1,
            schema_attempts=1,
        ),
        fallback_qoder_config=QoderPhraseConfig(
            model="fallback",
            workers=1,
            schema_attempts=1,
        ),
        prompt_text="prompt",
        system_prompt="system",
    )

    occurrences = pd.read_parquet(output_root / "candidate_occurrence.parquet")
    audit = pd.read_parquet(output_root / "batch_validation.parquet")
    assert calls == ["primary", "fallback"]
    assert metrics["fallback_model"] == "fallback"
    assert metrics["failed_batches"] == 0
    assert occurrences.iloc[0]["extractor_model"] == "fallback"
    assert set(audit["resolution"]) == {
        "superseded_by_fallback",
        "fallback_valid",
    }


def test_group_candidates_separates_support_from_asset_decision() -> None:
    occurrences = pd.DataFrame(
        [
            {
                "occurrence_id": "o1",
                "document_id": "d1",
                "surface_text": "“资产荒”",
                "normalized_phrase": "资产荒",
                "category": "B",
                "evidence_context": "资产荒背景下，无风险利率下行。",
                "title": "报告1",
                "uploader": "a1",
                "publish_ts": "2020-01-01T00:00:00",
                "pit_eligible": True,
                "surface_start": 0,
            },
            {
                "occurrence_id": "o2",
                "document_id": "d2",
                "surface_text": "资产荒",
                "normalized_phrase": "资产荒",
                "category": "C",
                "evidence_context": "资产荒仍在延续。",
                "title": "报告2",
                "uploader": "a2",
                "publish_ts": "2021-01-01T00:00:00",
                "pit_eligible": True,
                "surface_start": 2,
            },
            {
                "occurrence_id": "o3",
                "document_id": "d3",
                "surface_text": "资产荒",
                "normalized_phrase": "资产荒",
                "category": "B",
                "evidence_context": "时间冲突版本中的资产荒。",
                "title": "报告3",
                "uploader": "a2",
                "publish_ts": "2019-01-01T00:00:00",
                "pit_eligible": False,
                "surface_start": 3,
            },
        ]
    )

    grouped = group_candidate_occurrences(occurrences)

    assert len(grouped) == 1
    row = grouped.iloc[0]
    assert canonical_phrase_key("“资产 荒”") == "资产荒"
    assert row["document_count"] == 3
    assert row["author_count"] == 2
    assert row["support_state"] == "cross_author_repeated"
    assert row["first_seen_ts"] == "2020-01-01T00:00:00"
    assert row["pit_blocked_occurrence_count"] == 1
    assert set(json.loads(row["surface_forms_json"])) == {"“资产荒”", "资产荒"}


def test_evaluation_parser_and_type_specific_decisions() -> None:
    expected = {"p1", "p2", "p3", "p4"}
    text = "\n".join(
        [
            "p1|alias|3|2|3|2|3|1|共同指代清楚",
            "p2|expression|2|3|3|3|3|1|压缩研究逻辑",
            "p3|jargon|3|3|3|3|2|1|机制边界清楚",
            "p4|reject|4|4|4|4|4|1|普通指标",
        ]
    )

    parsed, errors = parse_phrase_evaluation_tsv(
        text, expected_ids=expected
    )
    decided = assign_phrase_decisions(parsed).set_index("phrase_id")

    assert not errors
    assert decided.loc["p1", "asset_decision"] == "accepted_alias"
    assert decided.loc["p2", "asset_decision"] == "accepted_expression"
    assert decided.loc["p3", "asset_decision"] == "accepted_jargon"
    assert decided.loc["p4", "asset_decision"] == "rejected"


def test_evaluation_and_description_parsers_reject_missing_ids() -> None:
    _, evaluation_errors = parse_phrase_evaluation_tsv(
        "p1|alias|3|2|3|2|3|1|有效",
        expected_ids={"p1", "p2"},
    )
    assert any(error.startswith("missing_ids=") for error in evaluation_errors)

    descriptions, description_errors = parse_phrase_description_tsv(
        "p1|市场对资产稀缺的概括|讨论低利率与资金配置|供给充足时不要使用|-",
        expected_ids={"p1"},
    )
    assert not description_errors
    assert descriptions.iloc[0]["inference"] == ""


def test_seed_scan_adds_exact_occurrences_without_inheriting_final_decision() -> None:
    documents = _documents().iloc[:1].copy()
    seed = pd.DataFrame(
        [
            {
                "phrase_id": "old-1",
                "normalized_phrase": "深V",
                "surface_forms_json": '["“深V”"]',
                "asset_decision": "accepted_expression",
            },
            {
                "phrase_id": "old-2",
                "normalized_phrase": "普通名词",
                "surface_forms_json": '["普通名词"]',
                "asset_decision": "rejected",
            },
        ]
    )

    scanned = scan_seed_occurrences(
        documents=documents,
        seed_evaluation=seed,
        seed_hash="seed-hash",
        selected_document_ids={"mac:article:000000000000001"},
    )
    augmented = augment_candidate_occurrences(
        pd.DataFrame(
            [
                {
                    **scanned.iloc[0].to_dict(),
                    "candidate_source": "llm_extractor",
                }
            ]
        ),
        scanned,
    )

    assert len(scanned) == 2
    assert set(scanned["surface_text"]) == {"“深V”"}
    assert set(scanned["seed_asset_decision"]) == {"accepted_expression"}
    assert len(augmented) == 2
    assert (augmented["candidate_source"] == "llm_extractor").sum() == 1


def test_asset_pipeline_prefers_augmented_occurrences(
    tmp_path: Path, monkeypatch
) -> None:
    def occurrence(
        occurrence_id: str, phrase: str, document_id: str
    ) -> dict:
        return {
            "occurrence_id": occurrence_id,
            "document_id": document_id,
            "surface_text": phrase,
            "normalized_phrase": phrase,
            "category": "B",
            "evidence_context": f"{phrase}具有清楚的市场机制含义。",
            "title": f"{phrase}报告",
            "uploader": "researcher",
            "publish_ts": "2020-01-01T00:00:00",
            "pit_eligible": True,
            "surface_start": 0,
        }

    base = pd.DataFrame([occurrence("o1", "资产荒", "doc-1")])
    augmented = pd.DataFrame(
        [
            occurrence("o1", "资产荒", "doc-1"),
            occurrence("o2", "存量博弈", "doc-2"),
        ]
    )
    base.to_parquet(tmp_path / "candidate_occurrence.parquet", index=False)
    augmented.to_parquet(
        tmp_path / "candidate_occurrence_augmented.parquet", index=False
    )

    def fake_call(
        self: QoderPhraseClient,
        *,
        attachment_path: Path,
        correction: str = "",
        final_instruction: str = "",
    ) -> dict:
        assert not correction
        assert final_instruction
        ids = re.findall(
            r"^ID: (phr_[0-9a-f]+)$",
            attachment_path.read_text(encoding="utf-8"),
            flags=re.MULTILINE,
        )
        if "phrase_id|type|S1" in self.prompt_text:
            result = "\n".join(
                f"{phrase_id}|jargon|3|3|3|3|3|1|机制稳定"
                for phrase_id in ids
            )
        else:
            result = "\n".join(
                f"{phrase_id}|市场机制含义|讨论相关市场状态|对象不匹配时|-"
                for phrase_id in ids
            )
        return {
            "envelope": {"type": "result", "subtype": "success"},
            "result": result,
            "stderr": "",
            "returncode": 0,
            "wall_time_seconds": 0.01,
        }

    monkeypatch.setattr(QoderPhraseClient, "call", fake_call)
    metrics = run_phrase_asset_pipeline(
        output_root=tmp_path,
        evaluator_config=QoderPhraseConfig(model="fake", workers=1),
        evaluation_batch_size=40,
        description_batch_size=30,
        force=True,
    )
    assets = pd.read_parquet(
        tmp_path / "professional_phrase_assets.parquet"
    )

    assert metrics["candidate_table"] == "candidate_occurrence_augmented.parquet"
    assert metrics["candidate_occurrences"] == 2
    assert metrics["phrase_groups"] == 2
    assert len(assets) == 2
    assert set(assets["asset_decision"]) == {"accepted_jargon"}
