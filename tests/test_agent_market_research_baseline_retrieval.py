from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pandas as pd
import pytest

from factor.panyue.agent_market_research_training.exploration_v0_58_0.baseline_generation import (
    DEFAULT_TRAINING_LLM_MODEL,
    GenerationConfig,
    generate_baseline_reports,
)
from factor.panyue.agent_market_research_training.exploration_v0_58_0.baseline_retrieval import (
    _bm25_scores,
    build_keyword_baseline,
)
from factor.panyue.agent_market_research_training.exploration_v0_58_0.codex_text_runtime import (
    CODEX_TEXT_INPUT_PROTOCOL,
    build_codex_text_command,
    parse_codex_events,
)
from factor.panyue.agent_market_research_training.exploration_v0_58_0.memory_learning import (
    compile_error_cards,
    validate_memory_candidates,
)
from factor.panyue.agent_market_research_training.exploration_v0_58_0.segmented_feature_extraction import (
    SECTION_FIELDS,
    SECTION_SCHEMA_VERSION,
    SectionTask,
    _extract_one_section,
    _project_upstream_for_prompt,
    _validate_section,
    extract_segmented_baseline_features,
)
from factor.panyue.agent_market_research_training.exploration_v0_58_0.semantic_evaluator import (
    JudgeConfig,
    _candidate_pairs,
    _groundedness_audit,
    _match_domain,
    _pair_components,
    _parse_judgment_tsv,
    evaluate_baseline_feature_packs,
)
from factor.panyue.agent_market_research_training.exploration_v0_58_0.training_features import (
    EXPECTED_SECTIONS,
    QoderConfig,
)


def test_training_runtime_defaults_to_codex_sol_xhigh() -> None:
    assert DEFAULT_TRAINING_LLM_MODEL == "gpt-5.6-sol"
    assert GenerationConfig().executable == "codex"
    assert GenerationConfig().model == "gpt-5.6-sol"
    assert GenerationConfig().reasoning_effort == "xhigh"
    assert QoderConfig().executable == "codex"
    assert QoderConfig().model == "gpt-5.6-sol"
    assert QoderConfig().reasoning_effort == "xhigh"
    assert CODEX_TEXT_INPUT_PROTOCOL == "codex_stdin_ephemeral.v1"


def test_codex_text_command_and_event_pollution_gate(tmp_path: Path) -> None:
    output_path = tmp_path / "final.txt"
    command = build_codex_text_command(
        executable="codex",
        model="gpt-5.6-sol",
        reasoning_effort="xhigh",
        output_path=output_path,
    )
    assert command[:5] == [
        "codex",
        "-c",
        "model_reasoning_effort=xhigh",
        "--model",
        "gpt-5.6-sol",
    ]
    assert "--ephemeral" in command
    assert ["--sandbox", "read-only"] == command[command.index("--sandbox") : command.index("--sandbox") + 2]
    assert command[-1] == "-"

    clean = parse_codex_events(
        "\n".join(
            [
                '{"type":"thread.started","thread_id":"thread-1"}',
                '{"type":"item.completed","item":{"type":"reasoning"}}',
                '{"type":"item.completed","item":{"type":"agent_message"}}',
                '{"type":"turn.completed","usage":{"input_tokens":12}}',
            ]
        )
    )
    assert clean["tool_item_types"] == ()
    assert clean["usage"] == {"input_tokens": 12}

    polluted = parse_codex_events('{"type":"item.completed","item":{"type":"command_execution"}}')
    assert polluted["tool_item_types"] == ("command_execution",)


def test_memory_error_cards_are_deterministic_and_typed(
    tmp_path: Path,
) -> None:
    arm = "keyword_context_no_memory"
    pd.DataFrame(
        [
            {
                "arm": arm,
                "domain": "evidence",
                "target_id": "target-evidence",
                "answer_id": "answer-evidence",
                "target_payload_json": json.dumps(
                    {"indicator": "盈利", "value_or_direction": "改善"},
                    ensure_ascii=False,
                ),
                "answer_payload_json": json.dumps(
                    {"indicator": "估值", "value_or_direction": "偏低"},
                    ensure_ascii=False,
                ),
            }
        ]
    ).to_parquet(tmp_path / "evaluation_candidates.parquet")
    pd.DataFrame(
        [
            {
                "arm": arm,
                "domain": "evidence",
                "target_id": "target-evidence",
                "answer_id": "answer-evidence",
                "pair_score": 0.4,
                "component_a": 0.5,
                "component_b": 0.5,
                "component_c": 0.25,
                "component_d": 0.25,
                "component_e": 0.0,
            }
        ]
    ).to_parquet(tmp_path / "matched_pairs.parquet")
    pd.DataFrame(
        [
            {
                "arm": arm,
                "domain": "evidence",
                "side": "target",
                "item_id": "missing-target",
            },
            {
                "arm": arm,
                "domain": "evidence",
                "side": "answer",
                "item_id": "extra-answer",
            },
        ]
    ).to_parquet(tmp_path / "unmatched_items.parquet")
    pd.DataFrame(
        [
            {
                "arm": arm,
                "evidence_id": "answer-evidence",
                "pair_score_blocked": True,
            }
        ]
    ).to_parquet(tmp_path / "groundedness_audit.parquet")
    pd.DataFrame([{"arm": arm, "hard_gate_pass": True}]).to_parquet(tmp_path / "scorecards.parquet")

    first = compile_error_cards(tmp_path)
    second = compile_error_cards(tmp_path)

    assert first["error_id"].tolist() == second["error_id"].tolist()
    assert set(first["error_type"]) == {
        "missing_target",
        "extra_answer",
        "low_fidelity",
        "ungrounded_evidence",
    }
    assert first["error_id"].str.startswith("error_").all()


def test_memory_candidate_validation_requires_generalized_domain_coverage() -> None:
    cards = pd.DataFrame(
        [
            {"error_id": "error_evidence", "domain": "evidence"},
            {"error_id": "error_edge", "domain": "edge"},
            {"error_id": "error_chain", "domain": "chain"},
            {"error_id": "error_condition", "domain": "condition"},
            {"error_id": "error_conflict", "domain": "conflict"},
        ]
    )
    candidates = [
        {
            "statement": "关键判断必须由可核验信息支持并保留来源边界",
            "trigger_pattern": "准备把检索材料写入市场状态或结论时触发",
            "recommended_action": "先核对证据口径再写明状态与影响对象",
            "anti_pattern": "不要把相关材料直接改写成无来源的市场事实",
            "evidence_refs": ["error_evidence"],
        },
        {
            "statement": "逻辑表达必须从驱动因素贯通到最终资产影响",
            "trigger_pattern": "形成因果判断或跨层传导解释时触发",
            "recommended_action": "逐项补齐因果边完整路径及成立失效条件",
            "anti_pattern": "不要用主题罗列代替有方向的完整传导链",
            "evidence_refs": [
                "error_edge",
                "error_chain",
                "error_condition",
            ],
        },
        {
            "statement": "核心矛盾必须说明竞争力量约束与当前主导项",
            "trigger_pattern": "报告出现相互竞争的多空力量时触发",
            "recommended_action": "明确约束条件主导力量以及可观察反转信号",
            "anti_pattern": "不要只并列多空观点而回避当前主次判断",
            "evidence_refs": ["error_conflict"],
        },
    ]

    assert validate_memory_candidates(candidates, error_cards=cards) == []
    candidates[0]["statement"] += " 于2021年执行"
    assert any(
        "样本专有数字" in error
        for error in validate_memory_candidates(
            candidates,
            error_cards=cards,
        )
    )


def _write_feature_fixture(root: Path) -> str:
    root.mkdir()
    target_id = "mac:article:target"
    target_ts = pd.Timestamp("2023-04-13 10:00:00")
    original_rows = [
        {
            "document_id": target_id,
            "title": "2023Q2资产配置委员会会议纪要",
            "publish_ts": target_ts.isoformat(),
            "near_cluster_id": "near-target",
            "clean_content_hash": "target-hash",
        },
        {
            "document_id": "mac:article:near-copy",
            "title": "目标近重复",
            "publish_ts": "2023-04-12T10:00:00",
            "near_cluster_id": "near-target",
            "clean_content_hash": "near-hash",
        },
    ]
    chunk_rows = []
    span_rows = [
        {
            "span_id": "span-target",
            "document_id": target_id,
        }
    ]
    for index in range(14):
        document_id = f"mac:article:prior-{index:02d}"
        original_rows.append(
            {
                "document_id": document_id,
                "title": f"历史资产配置报告{index}",
                "publish_ts": (target_ts - pd.Timedelta(days=30 + index)).isoformat(),
                "near_cluster_id": f"near-{index}",
                "clean_content_hash": f"prior-hash-{index}",
            }
        )
        span_id = f"span-prior-{index}"
        span_rows.append({"span_id": span_id, "document_id": document_id})
        chunk_rows.append(
            {
                "chunk_id": f"chunk-prior-{index}",
                "document_id": document_id,
                "publish_ts": (target_ts - pd.Timedelta(days=30 + index)).isoformat(),
                "section_path_json": "[]",
                "chunk_type": "paragraph",
                "token_start": 0,
                "token_end": 20,
                "token_count": 20,
                "text": (f"二季度宏观环境与A股债券商品资产配置核心矛盾传导链风险情景 {index}"),
                "context_prefix": f"历史资产配置报告{index}",
                "atomic_span_ids_json": json.dumps([span_id]),
                "content_hash": f"chunk-hash-{index}",
            }
        )
    chunk_rows.extend(
        [
            {
                "chunk_id": "chunk-near-copy",
                "document_id": "mac:article:near-copy",
                "publish_ts": "2023-04-12T10:00:00",
                "section_path_json": "[]",
                "chunk_type": "paragraph",
                "token_start": 0,
                "token_end": 20,
                "token_count": 20,
                "text": "二季度宏观环境A股债券商品资产配置核心矛盾传导链风险情景",
                "context_prefix": "目标近重复",
                "atomic_span_ids_json": '["span-near"]',
                "content_hash": "near-chunk-hash",
            },
            {
                "chunk_id": "chunk-future",
                "document_id": "mac:article:future",
                "publish_ts": "2023-04-14T10:00:00",
                "section_path_json": "[]",
                "chunk_type": "paragraph",
                "token_start": 0,
                "token_end": 20,
                "token_count": 20,
                "text": "二季度宏观环境A股债券商品资产配置核心矛盾传导链风险情景",
                "context_prefix": "未来文档",
                "atomic_span_ids_json": '["span-future"]',
                "content_hash": "future-chunk-hash",
            },
        ]
    )
    phrase_occurrence = pd.DataFrame(
        [
            {
                "occurrence_id": "occ-1",
                "phrase_id": "phrase-1",
                "document_id": "mac:article:prior-00",
                "publish_ts": "2023-03-14T10:00:00",
                "source_span_ids_json": '["span-prior-0"]',
                "is_canonical_occurrence": True,
            }
        ]
    )
    phrase_asset = pd.DataFrame(
        [
            {
                "phrase_id": "phrase-1",
                "pit_normalized_phrase": "核心矛盾",
                "phrase_type": "jargon",
                "meaning_in_context": "当前主导约束",
                "use_when": "比较市场力量",
                "do_not_use_when": "普通分歧",
                "available_after_ts": "2023-03-14T10:00:00",
                "cold_start_eligible": True,
                "visibility_rule": ("all_source_occurrences_native AND available_after_ts < target_publish_ts"),
            }
        ]
    )
    pd.DataFrame(original_rows).to_parquet(root / "original_documents.parquet")
    pd.DataFrame(chunk_rows).to_parquet(root / "retrieval_chunks.parquet")
    pd.DataFrame(span_rows).to_parquet(root / "source_spans.parquet")
    phrase_occurrence.to_parquet(root / "phrase_occurrences_pit.parquet")
    phrase_asset.to_parquet(root / "phrase_assets_pit.parquet")
    pd.DataFrame(
        [
            {
                "document_id": target_id,
                "status": "valid",
            }
        ]
    ).to_parquet(root / "feature_packs.parquet")
    return target_id


def test_bm25_prefers_query_overlap() -> None:
    scores = _bm25_scores(
        ["宏观环境与资产配置核心矛盾", "无关的行政通知"],
        "宏观资产配置核心矛盾",
    )
    assert scores[0] > scores[1]


def test_conclusion_refs_reject_edges_and_report_all_allowed_chain_ids() -> None:
    section_key = EXPECTED_SECTIONS[5]
    payload = {
        "schema_version": SECTION_SCHEMA_VERSION,
        "document_id": "generated:target:control",
        "section_key": section_key,
        "section": {
            "conclusions": [
                {
                    "conclusion_id": "conclusion-1",
                    "claim": "测试结论",
                    "horizon": "short_term",
                    "confidence": "low",
                    "evidence_refs": ["evidence-1"],
                    "causal_chain_refs": ["edge-1", "edge-2"],
                    "conflict_refs": ["conflict-1"],
                    "source_span_ids": ["span-1"],
                }
            ],
            "asset_mapping": [],
            "direction_and_magnitude": [],
            "priority_order": [],
            "actionability": [],
            "non_conclusions": [],
        },
    }
    upstream = {
        EXPECTED_SECTIONS[2]: {"evidence_items": [{"evidence_id": "evidence-1"}]},
        EXPECTED_SECTIONS[4]: {
            "causal_edges": [
                {"edge_id": "edge-1"},
                {"edge_id": "edge-2"},
            ],
            "complete_chains": [
                {"chain_id": "chain-1"},
                {"chain_id": "chain-2"},
            ],
        },
        EXPECTED_SECTIONS[3]: {"conflict_cards": [{"conflict_id": "conflict-1"}]},
    }

    errors = _validate_section(
        payload,
        document_id="generated:target:control",
        section_key=section_key,
        known_span_ids={"span-1"},
        upstream=upstream,
    )

    assert len(errors) == 1
    assert "悬空=['edge-1', 'edge-2']" in errors[0]
    assert "允许=['chain-1', 'chain-2']" in errors[0]


def test_upstream_catalog_keeps_semantics_and_ids_without_duplicate_spans() -> None:
    upstream = {
        EXPECTED_SECTIONS[0]: {"report_objective": "判断市场"},
        EXPECTED_SECTIONS[1]: {"market_regime": {"growth": "weak"}},
        EXPECTED_SECTIONS[2]: {
            "evidence_items": [
                {
                    "evidence_id": "evidence-1",
                    "surface_text": "社融回升",
                    "standardized_concept": "信用扩张",
                    "source_span_ids": ["span-1"],
                }
            ],
            "evidence_conflicts": [],
            "missing_data": [],
        },
        EXPECTED_SECTIONS[3]: {
            "conflict_cards": [
                {
                    "conflict_id": "conflict-1",
                    "force_a": "信用扩张",
                    "force_b": "盈利下行",
                    "source_span_ids": ["span-1"],
                }
            ],
            "primary_conflict_id": "conflict-1",
            "conflict_hierarchy": [],
            "unresolved_conflicts": [],
        },
        EXPECTED_SECTIONS[4]: {
            "causal_edges": [
                {
                    "edge_id": "edge-1",
                    "source_node": "信用扩张",
                    "target_node": "风险偏好",
                    "source_span_ids": ["span-1"],
                }
            ],
            "complete_chains": [
                {
                    "chain_id": "chain-1",
                    "path": ["edge-1"],
                    "source_span_ids": ["span-1"],
                }
            ],
            "alternatives_considered": [],
            "logic_gaps": [],
        },
        EXPECTED_SECTIONS[5]: {
            "conclusions": [
                {
                    "conclusion_id": "conclusion-1",
                    "claim": "风险偏好改善",
                    "causal_chain_refs": ["chain-1"],
                    "conflict_refs": ["conflict-1"],
                    "source_span_ids": ["span-1"],
                }
            ]
        },
    }

    projected = _project_upstream_for_prompt(EXPECTED_SECTIONS[7], upstream)
    serialized = json.dumps(projected, ensure_ascii=False)

    assert "span-1" not in serialized
    assert "evidence-1" in serialized
    assert "edge-1" in serialized
    assert "chain-1" in serialized
    assert "conflict-1" in serialized
    assert "conclusion-1" in serialized

    causal_projected = _project_upstream_for_prompt(EXPECTED_SECTIONS[4], upstream)
    causal_serialized = json.dumps(causal_projected, ensure_ascii=False)
    assert set(causal_projected) == {EXPECTED_SECTIONS[2]}
    assert "evidence-1" in causal_serialized
    assert "span-1" not in causal_serialized


def test_segmented_extractor_retries_timeout_with_same_frozen_task() -> None:
    document_id = "generated:mac:article:target:control_no_context"
    task = SectionTask(
        document={
            "document_id": document_id,
            "clean_content_hash": "hash",
            "title": "测试报告",
            "publish_ts": "2023-04-13T10:00:00",
            "report_types_json": "[]",
            "uploader": "tester",
        },
        spans=[
            {
                "span_id": "span_000000000000000000000001",
                "token_start": 0,
                "text": "测试正文",
            }
        ],
        section_key=EXPECTED_SECTIONS[0],
        upstream={},
    )

    class TimeoutThenSuccessClient:
        config = QoderConfig(attempts=2, workers=1)

        def __init__(self) -> None:
            self.calls = 0

        def invoke(self, attachment_text: str, *, repair: bool) -> str:
            self.calls += 1
            if self.calls == 1:
                raise subprocess.TimeoutExpired("qodercli", 600)
            assert repair
            payload = {
                "schema_version": SECTION_SCHEMA_VERSION,
                "document_id": document_id,
                "section_key": EXPECTED_SECTIONS[0],
                "section": {
                    "report_objective": "测试",
                    "decision_context": "测试",
                    "scope": ["A股"],
                    "as_of_boundary": "2023-04-13",
                    "horizons": ["季度"],
                    "explicit_questions": ["测试"],
                    "implicit_questions": [],
                },
            }
            return (
                "<analysis>第二次成功</analysis>"
                "<report_feature_section>" + json.dumps(payload, ensure_ascii=False) + "</report_feature_section>"
            )

    client = TimeoutThenSuccessClient()
    row = _extract_one_section(task, client)  # type: ignore[arg-type]

    assert client.calls == 2
    assert row["status"] == "valid"
    assert row["attempts"] == 2


def test_keyword_baseline_is_pit_and_near_duplicate_safe(tmp_path: Path) -> None:
    feature_root = tmp_path / "features"
    output_root = tmp_path / "output"
    target_id = _write_feature_fixture(feature_root)

    result = build_keyword_baseline(
        feature_root=feature_root,
        output_root=output_root,
        target_document_id=target_id,
        question="二季度宏观环境与A股债券商品资产配置核心矛盾传导链风险情景",
    )

    context = pd.read_parquet(output_root / "retrieval_context.parquet")
    phrases = pd.read_parquet(output_root / "visible_phrase_assets.parquet")
    assert result["hard_gate_pass"]
    assert result["context_count"] == 12
    assert result["gate_counts"] == {
        "future_or_same_time_chunks": 0,
        "target_document_chunks": 0,
        "target_near_cluster_documents": 0,
        "target_source_span_overlap": 0,
        "phrase_availability_violations": 0,
    }
    assert "mac:article:near-copy" not in set(context["document_id"])
    assert "mac:article:future" not in set(context["document_id"])
    assert phrases["phrase_id"].tolist() == ["phrase-1"]
    assert "[[cache/panyue_corpus_agent_market_research_training_features/meta|" in (output_root / "meta.md").read_text(
        encoding="utf-8"
    )


def test_no_memory_generation_uses_same_question_and_grounded_context(
    tmp_path: Path,
) -> None:
    feature_root = tmp_path / "features"
    retrieval_root = tmp_path / "retrieval"
    generation_root = tmp_path / "generation"
    target_id = _write_feature_fixture(feature_root)
    build_keyword_baseline(
        feature_root=feature_root,
        output_root=retrieval_root,
        target_document_id=target_id,
        question="二季度宏观环境与A股债券商品资产配置核心矛盾传导链风险情景",
    )

    class FakeGenerator:
        config = GenerationConfig(attempts=2, workers=2)

        def invoke(self, attachment_text: str, *, repair: bool) -> str:
            assert not repair
            body = "宏观环境、核心矛盾、因果传导、资产映射与风险情景。" * 20
            if '"arm": "keyword_context_no_memory"' in attachment_text:
                chunk_id = next(
                    line[1:].split("]", 1)[0] for line in attachment_text.splitlines() if line.startswith("[chunk")
                )
                body += f" 历史证据支持该判断 [{chunk_id}]。"
            return f"<generated_report>{body}</generated_report>"

    result = generate_baseline_reports(
        retrieval_root=retrieval_root,
        output_root=generation_root,
        config=FakeGenerator.config,
        client=FakeGenerator(),  # type: ignore[arg-type]
    )

    reports = pd.read_parquet(generation_root / "generated_reports.parquet")
    assert result["valid"] == 2
    assert set(reports["memory_snapshot"]) == {"none"}
    control = reports.loc[reports["arm"].eq("control_no_context")].iloc[0]
    context = reports.loc[reports["arm"].eq("keyword_context_no_memory")].iloc[0]
    assert control["citation_count"] == 0
    assert context["citation_count"] == 1
    assert context["retrieval_snapshot"] != "none"


def test_segmented_feature_extraction_closes_dependencies_and_reuses_checkpoint(
    tmp_path: Path,
) -> None:
    feature_root = tmp_path / "features"
    retrieval_root = tmp_path / "retrieval"
    generation_root = tmp_path / "generation"
    extraction_root = tmp_path / "segmented"
    target_id = _write_feature_fixture(feature_root)
    build_keyword_baseline(
        feature_root=feature_root,
        output_root=retrieval_root,
        target_document_id=target_id,
        question="二季度宏观环境与A股债券商品资产配置核心矛盾传导链风险情景",
    )

    class FakeGenerator:
        config = GenerationConfig(attempts=2, workers=2)

        def invoke(self, attachment_text: str, *, repair: bool) -> str:
            assert not repair
            body = "宏观环境、核心矛盾、因果传导、资产映射与风险情景。" * 20
            if '"arm": "keyword_context_no_memory"' in attachment_text:
                chunk_id = next(
                    line[1:].split("]", 1)[0] for line in attachment_text.splitlines() if line.startswith("[chunk")
                )
                body += f" 历史证据支持该判断 [{chunk_id}]。"
            return f"<generated_report>{body}</generated_report>"

    generate_baseline_reports(
        retrieval_root=retrieval_root,
        output_root=generation_root,
        config=FakeGenerator.config,
        client=FakeGenerator(),  # type: ignore[arg-type]
    )

    class FakeSectionClient:
        config = QoderConfig(attempts=2, workers=4)

        def __init__(self) -> None:
            self.calls = 0
            self.repairs = 0

        def invoke(self, attachment_text: str, *, repair: bool) -> str:
            self.calls += 1
            self.repairs += int(repair)
            section_key = next(key for key in EXPECTED_SECTIONS if f'"section_key": "{key}"' in attachment_text)
            document_id = next(
                value for value in re.findall(r'"document_id": "([^"]+)"', attachment_text) if value != "..."
            )
            span_id = re.search(r"\[(span_[0-9a-f]{24})\]", attachment_text).group(1)
            section: dict[str, object] = {field: [] for field in SECTION_FIELDS[section_key]}
            if section_key == EXPECTED_SECTIONS[0]:
                section.update(
                    {
                        "report_objective": "研判二季度资产配置",
                        "decision_context": "资产配置委员会",
                        "scope": ["A股", "债券", "商品"],
                        "as_of_boundary": "2023-04-13",
                        "horizons": ["季度"],
                        "explicit_questions": ["如何配置资产"],
                        "implicit_questions": [],
                    }
                )
            elif section_key == EXPECTED_SECTIONS[1]:
                section.update(
                    {
                        "concepts": ["增长", "流动性"],
                        "market_regime": ["弱复苏"],
                        "regime_evidence_refs": [span_id],
                        "historical_comparisons": [],
                        "assumptions": [],
                    }
                )
            elif section_key == EXPECTED_SECTIONS[2]:
                section.update(
                    {
                        "evidence_items": [
                            {
                                "evidence_id": "e1",
                                "surface_text": "弱复苏",
                                "standardized_concept": "增长",
                                "entity_scope": "宏观",
                                "indicator": "增长",
                                "source": "生成报告",
                                "time_range": "2023Q2",
                                "frequency": "季",
                                "value_or_direction": "偏弱",
                                "comparison_basis": "环比",
                                "evidence_role": "驱动",
                                "source_span_ids": [span_id],
                                "confidence": 0.8,
                            }
                        ],
                        "data_coverage_map": {"宏观": "covered"},
                        "evidence_conflicts": [],
                        "missing_data": [],
                    }
                )
            elif section_key == EXPECTED_SECTIONS[4]:
                section.update(
                    {
                        "causal_nodes": ["弱复苏", "权益承压"],
                        "causal_edges": [
                            {
                                "edge_id": "edge1",
                                "source_node": "弱复苏",
                                "relation": "抑制",
                                "target_node": "权益表现",
                                "sign": "negative",
                                "lag": "当季",
                                "conditions": [],
                                "failure_conditions": [],
                                "evidence_refs": ["e1"],
                                "source_span_ids": [span_id],
                            }
                        ],
                        "complete_chains": [
                            {
                                "chain_id": "chain1",
                                "path": ["edge1"],
                                "conditions": [],
                                "failure_conditions": [],
                                "source_span_ids": [span_id],
                            }
                        ],
                        "alternatives_considered": [],
                        "problem_solving_process": "比较增长与流动性",
                        "logic_gaps": [],
                    }
                )
            elif section_key == EXPECTED_SECTIONS[3]:
                section.update(
                    {
                        "conflict_cards": [
                            {
                                "conflict_id": "conflict1",
                                "force_a": "弱增长",
                                "force_b": "宽流动性",
                                "binding_constraint": "盈利",
                                "dominant_force": "弱增长",
                                "transmission_path": ["edge1"],
                                "time_horizon": "季度",
                                "resolution": "等待盈利验证",
                                "reversal_signals": ["盈利改善"],
                                "evidence_refs": ["e1"],
                                "source_span_ids": [span_id],
                            }
                        ],
                        "primary_conflict_id": "conflict1",
                        "conflict_hierarchy": [],
                        "unresolved_conflicts": [],
                    }
                )
            elif section_key == EXPECTED_SECTIONS[5]:
                section.update(
                    {
                        "conclusions": [
                            {
                                "conclusion_id": "conclusion1",
                                "claim": "组合保持均衡",
                                "horizon": "季度",
                                "confidence": 0.7,
                                "evidence_refs": ["e1"],
                                "causal_chain_refs": ["chain1"],
                                "conflict_refs": ["conflict1"],
                                "source_span_ids": [span_id],
                            }
                        ],
                        "asset_mapping": {"A股": "中性"},
                        "direction_and_magnitude": [],
                        "priority_order": ["conclusion1"],
                        "actionability": ["跟踪盈利"],
                        "non_conclusions": [],
                    }
                )
            elif section_key == EXPECTED_SECTIONS[6]:
                section.update(
                    {
                        "corrections": [],
                        "disputed_claims": [],
                        "invalidation_conditions": ["盈利超预期"],
                        "reversal_signals": ["盈利改善"],
                        "pending_questions": ["盈利何时企稳"],
                        "all_material_claims": ["conclusion1"],
                    }
                )
            elif section_key == EXPECTED_SECTIONS[7]:
                section.update(
                    {
                        "current_dominant_view": "弱增长约束风险资产",
                        "current_working_model": "增长→盈利→资产表现",
                        "provenance": {
                            "document_id": document_id,
                            "extractor_version": "test",
                        },
                        "source_span_index": [span_id],
                        "compression_coverage": {
                            "covered_claim_count": 1,
                            "total_material_claim_count": 1,
                            "uncovered_claim_ids": [],
                        },
                        "uncertainty_register": [],
                        "next_step": "跟踪盈利",
                    }
                )
            payload = {
                "schema_version": SECTION_SCHEMA_VERSION,
                "document_id": document_id,
                "section_key": section_key,
                "section": section,
            }
            return (
                "<analysis>覆盖完整</analysis>"
                "<report_feature_section>" + json.dumps(payload, ensure_ascii=False) + "</report_feature_section>"
            )

    first_client = FakeSectionClient()
    first = extract_segmented_baseline_features(
        generation_root=generation_root,
        retrieval_root=retrieval_root,
        output_root=extraction_root,
        qoder_config=first_client.config,
        client=first_client,  # type: ignore[arg-type]
    )
    assert first_client.calls == 16
    assert first["feature_pack_valid"] == 2
    assert first["sections_valid"] == 16
    assert pd.read_parquet(extraction_root / "evidence_items.parquet").shape[0] == 2
    assert pd.read_parquet(extraction_root / "causal_edges.parquet").shape[0] == 2
    assert pd.read_parquet(extraction_root / "conflict_cards.parquet").shape[0] == 2

    second_client = FakeSectionClient()
    second = extract_segmented_baseline_features(
        generation_root=generation_root,
        retrieval_root=retrieval_root,
        output_root=extraction_root,
        qoder_config=second_client.config,
        client=second_client,  # type: ignore[arg-type]
    )
    assert second_client.calls == 0
    assert second["feature_pack_valid"] == 2

    target_root = tmp_path / "target-segmented"
    source_document_id = str(pd.read_parquet(extraction_root / "original_documents.parquet").iloc[0]["document_id"])
    target_client = FakeSectionClient()
    target = extract_segmented_baseline_features(
        output_root=target_root,
        qoder_config=target_client.config,
        client=target_client,  # type: ignore[arg-type]
        source_feature_root=extraction_root,
        source_document_id=source_document_id,
    )
    assert target_client.calls == 8
    assert target["input_mode"] == "prepared_feature_source"
    assert target["feature_pack_valid"] == 1
    target_pack = pd.read_parquet(target_root / "feature_packs.parquet").iloc[0]
    assert target_pack["document_id"] == source_document_id
    assert target_pack["status"] == "valid"


def test_semantic_pair_parser_requires_exact_pair_coverage() -> None:
    parsed = _parse_judgment_tsv(
        "pair_1|same_metric|4|4|4|4|4|no|来源不同但指标一致",
        expected_pair_ids={"pair_1"},
        domain="evidence",
    )
    assert parsed[0]["score_a"] == 4
    assert parsed[0]["contradiction"] is False
    with pytest.raises(ValueError, match="遗漏pair_id"):
        _parse_judgment_tsv(
            "",
            expected_pair_ids={"pair_1"},
            domain="evidence",
        )


def test_semantic_candidate_recall_adds_exact_concept_without_using_score() -> None:
    target = [
        {
            "item_id": "target-1",
            "payload": {"standardized_concept": "信用扩张", "surface_text": "社融"},
            "text": "社融",
        }
    ]
    answer = [
        {
            "item_id": "answer-1",
            "payload": {"standardized_concept": "其他", "surface_text": "社融"},
            "text": "社融",
        },
        {
            "item_id": "answer-2",
            "payload": {
                "standardized_concept": "信用扩张",
                "surface_text": "融资需求恢复",
            },
            "text": "融资需求恢复",
        },
    ]
    rows = _candidate_pairs(
        arm="arm",
        domain="evidence",
        target_items=target,
        answer_items=answer,
        top_k=1,
        reverse_top_k=1,
    )
    exact = next(row for row in rows if row["answer_id"] == "answer-2")
    assert "exact_standardized_concept" in exact["candidate_method"]


def test_semantic_matching_is_one_to_one_and_uses_f2_for_data() -> None:
    target_items = [
        {"item_id": "t1"},
        {"item_id": "t2"},
        {"item_id": "t3"},
    ]
    answer_items = [{"item_id": "a1"}, {"item_id": "a2"}]
    candidates = pd.DataFrame(
        [
            {"pair_id": "p11", "target_id": "t1", "answer_id": "a1"},
            {"pair_id": "p21", "target_id": "t2", "answer_id": "a1"},
            {"pair_id": "p32", "target_id": "t3", "answer_id": "a2"},
        ]
    )
    judgments = pd.DataFrame(
        [
            {
                "pair_id": "p11",
                "status": "valid",
                "verdict": "same_metric",
                "score_a": 4,
                "score_b": 4,
                "score_c": 4,
                "score_d": 4,
                "score_e": 4,
                "contradiction": False,
            },
            {
                "pair_id": "p21",
                "status": "valid",
                "verdict": "same_metric",
                "score_a": 4,
                "score_b": 4,
                "score_c": 4,
                "score_d": 4,
                "score_e": 4,
                "contradiction": False,
            },
            {
                "pair_id": "p32",
                "status": "valid",
                "verdict": "valid_proxy",
                "score_a": 4,
                "score_b": 4,
                "score_c": 4,
                "score_d": 4,
                "score_e": 4,
                "contradiction": False,
            },
        ]
    )
    score, matched, unmatched = _match_domain(
        arm="arm",
        domain="evidence",
        target_items=target_items,
        answer_items=answer_items,
        candidates=candidates,
        judgments=judgments,
    )
    assert score["matched_score_sum"] == pytest.approx(1.4)
    assert score["precision"] == pytest.approx(0.7)
    assert score["recall"] == pytest.approx(1.4 / 3)
    assert score["score"] == pytest.approx(0.5)
    assert len(matched) == 2
    assert len([row for row in unmatched if row["side"] == "target"]) == 1


def test_conflict_score_penalizes_missing_constraint_and_dominance() -> None:
    pair_score, components = _pair_components(
        {
            "verdict": "partial",
            "score_a": 4,
            "score_b": 1,
            "score_c": 0,
            "score_d": 1,
            "score_e": 4,
            "contradiction": False,
        },
        "conflict",
    )
    assert components["a"] == 1.0
    assert pair_score == pytest.approx(0.4125)
    assert pair_score < 0.5


def test_groundedness_blocks_sensitive_evidence_without_allowed_chunk(
    tmp_path: Path,
) -> None:
    answer_root = tmp_path / "answer"
    answer_root.mkdir()
    document_id = "generated:mac:article:target:keyword_context_no_memory"
    pd.DataFrame(
        [
            {
                "span_id": "span-1",
                "document_id": document_id,
                "token_start": 0,
                "token_end": 20,
                "text": "社融显著回升 [chunk_allowed]",
            },
            {
                "span_id": "span-2",
                "document_id": document_id,
                "token_start": 100,
                "token_end": 120,
                "text": "利率明显下行",
            },
        ]
    ).to_parquet(answer_root / "source_spans.parquet")
    reports = pd.DataFrame(
        [
            {
                "arm": "keyword_context_no_memory",
                "citation_chunk_ids_json": '["chunk_allowed"]',
            }
        ]
    )
    arm_items = {
        "keyword_context_no_memory": {
            "evidence": [
                {
                    "item_id": "evidence-grounded",
                    "payload": {
                        "surface_text": "社融显著回升",
                        "source_span_ids": ["span-1"],
                    },
                },
                {
                    "item_id": "evidence-unsupported",
                    "payload": {
                        "surface_text": "利率明显下行",
                        "source_span_ids": ["span-2"],
                    },
                },
            ]
        }
    }

    audit, blocked = _groundedness_audit(
        answer_root=answer_root,
        reports=reports,
        arm_items=arm_items,
    )

    assert blocked["keyword_context_no_memory"] == {"evidence-unsupported"}
    statuses = audit.set_index("evidence_id")["status"].to_dict()
    assert statuses["evidence-grounded"] == "grounded"
    assert statuses["evidence-unsupported"] == "unsupported"


def test_semantic_evaluator_end_to_end_with_deterministic_fake_judge(
    tmp_path: Path,
) -> None:
    target_root = tmp_path / "target"
    answer_root = tmp_path / "answer"
    retrieval_root = tmp_path / "retrieval"
    generation_root = tmp_path / "generation"
    output_root = tmp_path / "evaluation"
    for root in (target_root, answer_root, retrieval_root, generation_root):
        root.mkdir()
    for root in (target_root, answer_root):
        (root / "meta.md").write_text(
            "- 代码哈希: " + ("a" * 64) + "\n",
            encoding="utf-8",
        )
    target_id = "mac:article:target"
    arm = "keyword_context_no_memory"
    answer_id = f"generated:{target_id}:{arm}"
    pd.DataFrame([{"document_id": target_id, "status": "valid"}]).to_parquet(target_root / "feature_packs.parquet")
    pd.DataFrame([{"document_id": answer_id, "status": "valid"}]).to_parquet(answer_root / "feature_packs.parquet")

    table_specs = {
        "evidence_items": (
            "evidence_id",
            "e1",
            {
                "evidence_id": "e1",
                "standardized_concept": "信用扩张",
                "indicator": "社融",
            },
        ),
        "causal_edges": (
            "edge_id",
            "edge1",
            {
                "edge_id": "edge1",
                "source_node": "信用扩张",
                "relation": "推动",
                "target_node": "风险偏好",
                "conditions": ["融资需求恢复"],
                "failure_conditions": ["信用收缩"],
            },
        ),
        "causal_chains": (
            "chain_id",
            "chain1",
            {
                "chain_id": "chain1",
                "path": ["edge1"],
                "conditions": ["融资需求恢复"],
                "failure_conditions": ["信用收缩"],
            },
        ),
        "conflict_cards": (
            "conflict_id",
            "conflict1",
            {
                "conflict_id": "conflict1",
                "force_a": "信用扩张",
                "force_b": "盈利下行",
                "binding_constraint": "融资需求",
                "dominant_force": "信用扩张",
                "reversal_signals": ["信用收缩"],
            },
        ),
    }
    for table_name, (id_column, item_id, payload) in table_specs.items():
        target_row = {
            "document_id": target_id,
            id_column: item_id,
            "payload_json": json.dumps(payload, ensure_ascii=False),
            "conditions_json": json.dumps(payload.get("conditions", []), ensure_ascii=False),
            "failure_conditions_json": json.dumps(payload.get("failure_conditions", []), ensure_ascii=False),
        }
        answer_payload = dict(payload)
        answer_payload[id_column] = f"answer-{item_id}"
        answer_row = {
            "document_id": answer_id,
            id_column: f"answer-{item_id}",
            "payload_json": json.dumps(answer_payload, ensure_ascii=False),
            "conditions_json": target_row["conditions_json"],
            "failure_conditions_json": target_row["failure_conditions_json"],
        }
        pd.DataFrame([target_row]).to_parquet(target_root / f"{table_name}.parquet")
        pd.DataFrame([answer_row]).to_parquet(answer_root / f"{table_name}.parquet")

    pd.DataFrame(
        [
            {
                "target_document_id": target_id,
                "retrieval_snapshot": "snapshot",
                "hard_gate_pass": True,
            }
        ]
    ).to_parquet(retrieval_root / "run_manifest.parquet")
    pd.DataFrame([{"arm": arm, "status": "valid", "report": "报告"}]).to_parquet(
        generation_root / "generated_reports.parquet"
    )

    class FakeJudge:
        config = JudgeConfig(
            model="fake",
            attempts=1,
            workers=1,
            batch_size=30,
        )

        def __init__(self) -> None:
            self.calls = 0

        def invoke(self, prompt: str) -> str:
            self.calls += 1
            rows = [json.loads(line) for line in prompt.splitlines() if line.startswith('{"answer":')]
            output = []
            for row in rows:
                verdict = "same_metric" if row["domain"] == "evidence" else "aligned"
                output.append(f"{row['pair_id']}|{verdict}|4|4|4|4|4|no|完全一致")
            return "\n".join(output)

    first_judge = FakeJudge()
    result = evaluate_baseline_feature_packs(
        target_root=target_root,
        answer_root=answer_root,
        retrieval_root=retrieval_root,
        generation_root=generation_root,
        output_root=output_root,
        judge_config=FakeJudge.config,
        client=first_judge,  # type: ignore[arg-type]
    )
    assert result["failed_judgments"] == 0
    assert first_judge.calls > 0
    scorecard = pd.read_parquet(output_root / "scorecards.parquet").iloc[0]
    assert scorecard["hard_gate_pass"]
    assert scorecard["s_data"] == pytest.approx(1.0)
    assert scorecard["s_logic"] == pytest.approx(1.0)
    assert scorecard["s_conflict"] == pytest.approx(1.0)
    assert scorecard["s_total"] == pytest.approx(1.0)

    first_batches = pd.read_parquet(output_root / "judge_batches.parquet")
    second_judge = FakeJudge()
    second = evaluate_baseline_feature_packs(
        target_root=target_root,
        answer_root=answer_root,
        retrieval_root=retrieval_root,
        generation_root=generation_root,
        output_root=output_root,
        judge_config=FakeJudge.config,
        client=second_judge,  # type: ignore[arg-type]
    )
    second_batches = pd.read_parquet(output_root / "judge_batches.parquet")
    assert second["failed_judgments"] == 0
    assert second_judge.calls == 0
    assert len(second_batches) == len(first_batches)
