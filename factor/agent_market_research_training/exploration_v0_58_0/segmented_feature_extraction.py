#!/usr/bin/env python3
"""按依赖图分段抽取八段 FeaturePack，并确定性合并。"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime.cache_dir import resolve as resolve_cache_dir

try:
    from .baseline_extraction import (
        DEFAULT_GENERATION_ROOT,
        DEFAULT_RETRIEVAL_ROOT,
        _generated_documents,
    )
    from .codex_text_runtime import CODEX_TEXT_INPUT_PROTOCOL, invoke_codex_text
    from .training_features import (
        EXPECTED_SECTIONS,
        FEATURE_PACK_COLUMNS,
        FEATURE_SCHEMA_VERSION,
        PROMPT_VERSION,
        PipelineConfig,
        QoderConfig,
        _collect_source_span_refs,
        flatten_feature_packs,
        prepare_corpus,
    )
except ImportError:  # 允许从 exploration/ 目录直接执行 CLI。
    from baseline_extraction import (
        DEFAULT_GENERATION_ROOT,
        DEFAULT_RETRIEVAL_ROOT,
        _generated_documents,
    )
    from codex_text_runtime import CODEX_TEXT_INPUT_PROTOCOL, invoke_codex_text
    from training_features import (
        EXPECTED_SECTIONS,
        FEATURE_PACK_COLUMNS,
        FEATURE_SCHEMA_VERSION,
        PROMPT_VERSION,
        PipelineConfig,
        QoderConfig,
        _collect_source_span_refs,
        flatten_feature_packs,
        prepare_corpus,
    )

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SECTION_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "report_feature_section.v2.txt"
SECTION_SYSTEM_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "report_feature_section.system.v2.txt"
DEFAULT_OUTPUT_ROOT = resolve_cache_dir("panyue", "agent", "market_research_training_r1_answer_features_segmented")
DEFAULT_SOURCE_FEATURE_ROOT = resolve_cache_dir("panyue", "corpus", "agent_market_research_training_features")
DEFAULT_TARGET_OUTPUT_ROOT = resolve_cache_dir(
    "panyue",
    "agent",
    "market_research_training_r1_target_features_segmented_stdin_v1",
)
SECTION_SCHEMA_VERSION = "report_feature_section.v1"
SECTION_PROMPT_VERSION = "report_feature_section.v2"
SECTION_SYSTEM_PROMPT_VERSION = "report_feature_section.system.v2"
SECTION_INPUT_PROTOCOL = CODEX_TEXT_INPUT_PROTOCOL
SECTION_UPSTREAM_PROJECTION = "section_upstream_catalog.v2"
SEGMENTED_EXTRACTOR_VERSION = "codex_feature_section_extractor.v1"

SECTION_FIELDS: dict[str, tuple[str, ...]] = {
    EXPECTED_SECTIONS[0]: (
        "report_objective",
        "decision_context",
        "scope",
        "as_of_boundary",
        "horizons",
        "explicit_questions",
        "implicit_questions",
    ),
    EXPECTED_SECTIONS[1]: (
        "concepts",
        "market_regime",
        "regime_evidence_refs",
        "historical_comparisons",
        "assumptions",
    ),
    EXPECTED_SECTIONS[2]: (
        "evidence_items",
        "data_coverage_map",
        "evidence_conflicts",
        "missing_data",
    ),
    EXPECTED_SECTIONS[3]: (
        "conflict_cards",
        "primary_conflict_id",
        "conflict_hierarchy",
        "unresolved_conflicts",
    ),
    EXPECTED_SECTIONS[4]: (
        "causal_nodes",
        "causal_edges",
        "complete_chains",
        "alternatives_considered",
        "problem_solving_process",
        "logic_gaps",
    ),
    EXPECTED_SECTIONS[5]: (
        "conclusions",
        "asset_mapping",
        "direction_and_magnitude",
        "priority_order",
        "actionability",
        "non_conclusions",
    ),
    EXPECTED_SECTIONS[6]: (
        "corrections",
        "disputed_claims",
        "invalidation_conditions",
        "reversal_signals",
        "pending_questions",
        "all_material_claims",
    ),
    EXPECTED_SECTIONS[7]: (
        "current_dominant_view",
        "current_working_model",
        "provenance",
        "source_span_index",
        "compression_coverage",
        "uncertainty_register",
        "next_step",
    ),
}

SECTION_DETAILS: dict[str, str] = {
    EXPECTED_SECTIONS[0]: ("抽取研究目标、决策场景、范围、as-of、时间尺度及显式/隐含问题。"),
    EXPECTED_SECTIONS[1]: ("抽取概念、增长/通胀/流动性/政策/盈利/风险偏好状态、状态证据、历史比较和假设。"),
    EXPECTED_SECTIONS[2]: (
        "evidence_items逐项包含evidence_id,surface_text,standardized_concept,"
        "entity_scope,indicator,source,time_range,frequency,value_or_direction,"
        "comparison_basis,evidence_role,source_span_ids,confidence；另输出"
        "data_coverage_map,evidence_conflicts,missing_data。"
    ),
    EXPECTED_SECTIONS[3]: (
        "conflict_cards逐项包含conflict_id,force_a,force_b,binding_constraint,"
        "dominant_force,transmission_path,time_horizon,resolution,reversal_signals,"
        "evidence_refs,source_span_ids；只能有一个primary_conflict_id。"
        "transmission_path只能是上游causal_edges[].edge_id字符串数组，禁止引用"
        "complete_chains[].chain_id、causal_nodes或自由文本。"
    ),
    EXPECTED_SECTIONS[4]: (
        "causal_edges逐项包含edge_id,source_node,relation,target_node,sign,lag,"
        "conditions,failure_conditions,evidence_refs,source_span_ids；完整链必须有"
        "chain_id和路径；另保留替代解释、求解过程与logic_gaps。"
    ),
    EXPECTED_SECTIONS[5]: (
        "conclusions逐项包含conclusion_id,claim,horizon,confidence,"
        "evidence_refs,causal_chain_refs,conflict_refs,source_span_ids；另输出"
        "asset_mapping,direction_and_magnitude,priority_order,actionability,"
        "non_conclusions。causal_chain_refs只能是上游"
        "complete_chains[].chain_id字符串数组，禁止引用causal_edges[].edge_id、"
        "causal_nodes或自由文本；没有对应完整链时输出空数组。conflict_refs只能"
        "是上游conflict_cards[].conflict_id字符串数组。"
    ),
    EXPECTED_SECTIONS[6]: (
        "抽取corrections,disputed_claims,invalidation_conditions,"
        "reversal_signals,pending_questions和all_material_claims覆盖账本。"
    ),
    EXPECTED_SECTIONS[7]: (
        "输出current_dominant_view,current_working_model,provenance,"
        "source_span_index,compression_coverage,uncertainty_register,next_step。"
    ),
}

SECTION_STAGES: tuple[tuple[str, ...], ...] = (
    (EXPECTED_SECTIONS[0], EXPECTED_SECTIONS[1], EXPECTED_SECTIONS[2]),
    (EXPECTED_SECTIONS[4],),
    (EXPECTED_SECTIONS[3],),
    (EXPECTED_SECTIONS[5],),
    (EXPECTED_SECTIONS[6], EXPECTED_SECTIONS[7]),
)

UPSTREAM_BY_SECTION: dict[str, tuple[str, ...]] = {
    EXPECTED_SECTIONS[0]: (),
    EXPECTED_SECTIONS[1]: (),
    EXPECTED_SECTIONS[2]: (),
    EXPECTED_SECTIONS[4]: (EXPECTED_SECTIONS[2],),
    EXPECTED_SECTIONS[3]: (EXPECTED_SECTIONS[2], EXPECTED_SECTIONS[4]),
    EXPECTED_SECTIONS[5]: (
        EXPECTED_SECTIONS[2],
        EXPECTED_SECTIONS[4],
        EXPECTED_SECTIONS[3],
    ),
    EXPECTED_SECTIONS[6]: EXPECTED_SECTIONS[:6],
    EXPECTED_SECTIONS[7]: EXPECTED_SECTIONS[:6],
}

SECTION_RESULT_COLUMNS = [
    "document_id",
    "document_hash",
    "section_key",
    "section_schema_version",
    "section_prompt_version",
    "section_system_prompt_version",
    "section_input_protocol",
    "extractor_version",
    "qoder_model",
    "llm_executor",
    "llm_model",
    "llm_reasoning_effort",
    "llm_input_protocol",
    "status",
    "attempts",
    "section_input_hash",
    "upstream_hash",
    "analysis",
    "section_json",
    "llm_audit_json",
    "llm_attempt_audits_json",
    "raw_response",
    "error",
    "labeled_at",
]


@dataclass(frozen=True)
class SectionTask:
    document: dict[str, Any]
    spans: list[dict[str, Any]]
    section_key: str
    upstream: dict[str, Any]


class SectionQoderClient:
    def __init__(self, config: QoderConfig, *, cwd: Path = PROJECT_ROOT) -> None:
        self.config = config
        self.cwd = cwd

    def invoke(self, attachment_text: str, *, repair: bool) -> tuple[str, dict[str, Any]]:
        query = (
            "阅读下方已内联输入，只抽取指定 section。不要调用工具，只返回一个 "
            "<analysis> 和一个 <report_feature_section>。"
        )
        if repair:
            query = (
                "阅读下方已内联的相同原文、上游JSON、上次输出和确定性错误，"
                "只修复指定section。不要调用工具，仍只返回<analysis>和"
                "<report_feature_section>。"
            )
        prompt = (
            SECTION_SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")
            + f"\n\n{query}\n\n# 已内联的完整输入\n\n{attachment_text}"
        )
        result = invoke_codex_text(
            prompt,
            executable=self.config.executable,
            model=self.config.model,
            reasoning_effort=self.config.reasoning_effort,
            timeout_seconds=self.config.timeout_seconds,
        )
        return result.text, result.audit


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _parse_section(model_text: str) -> tuple[dict[str, Any], str]:
    analysis_match = re.search(
        r"<analysis>\s*(.*?)\s*</analysis>",
        model_text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    analysis = analysis_match.group(1).strip() if analysis_match else ""
    match = re.search(
        r"<report_feature_section>\s*(.*?)\s*</report_feature_section>",
        model_text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    candidate = match.group(1).strip() if match else model_text.strip()
    candidate = re.sub(r"^```(?:json)?\s*", "", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"\s*```$", "", candidate)
    start = candidate.find("{")
    if start < 0:
        raise ValueError("section 结果不含 JSON object")
    try:
        value, _ = json.JSONDecoder().raw_decode(candidate[start:])
    except json.JSONDecodeError as exc:
        raise ValueError(f"section JSON 解析失败: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("section 顶层必须是 object")
    return value, analysis


def _values_for_key(value: Any, target_key: str) -> list[str]:
    values: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key == target_key:
                if isinstance(child, list):
                    values.extend(str(item) for item in child if str(item))
                elif child is not None and str(child):
                    values.append(str(child))
            values.extend(_values_for_key(child, target_key))
    elif isinstance(value, list):
        for child in value:
            values.extend(_values_for_key(child, target_key))
    return values


def _ids(section: Mapping[str, Any], list_key: str, id_key: str) -> set[str]:
    raw = section.get(list_key, [])
    if not isinstance(raw, list):
        return set()
    return {str(item[id_key]) for item in raw if isinstance(item, dict) and item.get(id_key)}


def _validate_section(
    payload: Mapping[str, Any],
    *,
    document_id: str,
    section_key: str,
    known_span_ids: set[str],
    upstream: Mapping[str, Any],
) -> list[str]:
    errors: list[str] = []
    if payload.get("schema_version") != SECTION_SCHEMA_VERSION:
        errors.append(f"schema_version != {SECTION_SCHEMA_VERSION}")
    if str(payload.get("document_id", "")) != document_id:
        errors.append("document_id 不匹配")
    if payload.get("section_key") != section_key:
        errors.append("section_key 不匹配")
    section = payload.get("section")
    if not isinstance(section, dict):
        return errors + ["section 必须是 object"]
    expected = set(SECTION_FIELDS[section_key])
    missing = sorted(expected - set(section))
    extra = sorted(set(section) - expected)
    if missing:
        errors.append(f"section 缺字段: {missing}")
    if extra:
        errors.append(f"section 多字段: {extra}")
    dangling_spans = sorted(set(_collect_source_span_refs(section)) - known_span_ids)
    if dangling_spans:
        errors.append(f"悬空 source_span_id: {dangling_spans[:20]}")

    evidence_ids = _ids(upstream.get(EXPECTED_SECTIONS[2], {}), "evidence_items", "evidence_id")
    causal_edge_ids = _ids(upstream.get(EXPECTED_SECTIONS[4], {}), "causal_edges", "edge_id")
    causal_chain_ids = _ids(upstream.get(EXPECTED_SECTIONS[4], {}), "complete_chains", "chain_id")
    conflict_ids = _ids(upstream.get(EXPECTED_SECTIONS[3], {}), "conflict_cards", "conflict_id")
    reference_checks: list[tuple[str, set[str]]] = []
    if section_key in {
        EXPECTED_SECTIONS[3],
        EXPECTED_SECTIONS[4],
        EXPECTED_SECTIONS[5],
    }:
        reference_checks.append(("evidence_refs", evidence_ids))
    if section_key == EXPECTED_SECTIONS[3]:
        reference_checks.append(("transmission_path", causal_edge_ids))
    if section_key == EXPECTED_SECTIONS[5]:
        reference_checks.extend(
            [
                ("causal_chain_refs", causal_chain_ids),
                ("conflict_refs", conflict_ids),
            ]
        )
    for key, allowed in reference_checks:
        refs = set(_values_for_key(section, key))
        dangling = sorted(refs - allowed)
        if dangling:
            if key == "transmission_path":
                errors.append(
                    f"transmission_path只能引用上游causal_edges[].edge_id；悬空={dangling}；允许={sorted(allowed)}"
                )
            elif key == "causal_chain_refs":
                errors.append(
                    "causal_chain_refs只能引用上游complete_chains[].chain_id；"
                    "禁止引用causal_edges[].edge_id、causal_nodes或自由文本；"
                    f"悬空={dangling}；允许={sorted(allowed)}"
                )
            elif key == "conflict_refs":
                errors.append(
                    f"conflict_refs只能引用上游conflict_cards[].conflict_id；悬空={dangling}；允许={sorted(allowed)}"
                )
            else:
                errors.append(f"{key} 悬空引用: {dangling}；允许={sorted(allowed)}")
    return errors


def _project_items(
    section: Mapping[str, Any],
    list_key: str,
    fields: Sequence[str],
) -> list[dict[str, Any]]:
    items = section.get(list_key, [])
    if not isinstance(items, list):
        return []
    return [{field: item[field] for field in fields if field in item} for item in items if isinstance(item, dict)]


def _project_upstream_for_prompt(
    section_key: str,
    upstream: Mapping[str, Any],
) -> dict[str, Any]:
    if section_key not in {
        EXPECTED_SECTIONS[4],
        EXPECTED_SECTIONS[5],
        EXPECTED_SECTIONS[6],
        EXPECTED_SECTIONS[7],
    }:
        return dict(upstream)

    evidence = upstream.get(EXPECTED_SECTIONS[2], {})
    causal = upstream.get(EXPECTED_SECTIONS[4], {})
    conflicts = upstream.get(EXPECTED_SECTIONS[3], {})
    evidence_catalog = {
        "evidence_items": _project_items(
            evidence,
            "evidence_items",
            (
                "evidence_id",
                "surface_text",
                "standardized_concept",
                "entity_scope",
                "indicator",
                "time_range",
                "value_or_direction",
                "comparison_basis",
                "evidence_role",
            ),
        ),
        "evidence_conflicts": evidence.get("evidence_conflicts", []),
        "missing_data": evidence.get("missing_data", []),
    }
    causal_catalog = {
        "causal_edges": _project_items(
            causal,
            "causal_edges",
            (
                "edge_id",
                "source_node",
                "relation",
                "target_node",
                "sign",
                "lag",
                "conditions",
                "failure_conditions",
            ),
        ),
        "complete_chains": _project_items(
            causal,
            "complete_chains",
            (
                "chain_id",
                "name",
                "node_path",
                "path",
                "conditions",
                "failure_conditions",
            ),
        ),
    }
    conflict_catalog = {
        "conflict_cards": _project_items(
            conflicts,
            "conflict_cards",
            (
                "conflict_id",
                "force_a",
                "force_b",
                "binding_constraint",
                "dominant_force",
                "transmission_path",
                "time_horizon",
                "resolution",
                "reversal_signals",
            ),
        ),
        "primary_conflict_id": conflicts.get("primary_conflict_id"),
        "conflict_hierarchy": conflicts.get("conflict_hierarchy", []),
        "unresolved_conflicts": conflicts.get("unresolved_conflicts", []),
    }
    projected = {
        EXPECTED_SECTIONS[2]: evidence_catalog,
        EXPECTED_SECTIONS[4]: causal_catalog,
        EXPECTED_SECTIONS[3]: conflict_catalog,
    }
    if section_key == EXPECTED_SECTIONS[4]:
        return {
            EXPECTED_SECTIONS[2]: {
                "evidence_items": _project_items(
                    evidence,
                    "evidence_items",
                    (
                        "evidence_id",
                        "standardized_concept",
                        "indicator",
                        "time_range",
                        "value_or_direction",
                        "comparison_basis",
                        "evidence_role",
                    ),
                )
            }
        }
    if section_key == EXPECTED_SECTIONS[5]:
        return projected

    conclusions = upstream.get(EXPECTED_SECTIONS[5], {})
    primary = upstream.get(EXPECTED_SECTIONS[0], {})
    regime = upstream.get(EXPECTED_SECTIONS[1], {})
    projected.update(
        {
            EXPECTED_SECTIONS[0]: {
                key: primary.get(key)
                for key in (
                    "report_objective",
                    "decision_context",
                    "horizons",
                    "explicit_questions",
                )
            },
            EXPECTED_SECTIONS[1]: {
                key: regime.get(key)
                for key in (
                    "market_regime",
                    "historical_comparisons",
                    "assumptions",
                )
            },
            EXPECTED_SECTIONS[2]: {
                "evidence_items": _project_items(
                    evidence,
                    "evidence_items",
                    (
                        "evidence_id",
                        "standardized_concept",
                        "indicator",
                        "value_or_direction",
                    ),
                ),
                "evidence_conflicts": evidence.get("evidence_conflicts", []),
                "missing_data": evidence.get("missing_data", []),
            },
            EXPECTED_SECTIONS[4]: {
                "complete_chains": causal_catalog["complete_chains"],
                "alternatives_considered": causal.get("alternatives_considered", []),
                "logic_gaps": causal.get("logic_gaps", []),
            },
            EXPECTED_SECTIONS[5]: {
                "conclusions": _project_items(
                    conclusions,
                    "conclusions",
                    (
                        "conclusion_id",
                        "claim",
                        "horizon",
                        "confidence",
                        "causal_chain_refs",
                        "conflict_refs",
                    ),
                ),
                "asset_mapping": conclusions.get("asset_mapping", {}),
                "direction_and_magnitude": conclusions.get("direction_and_magnitude", {}),
                "priority_order": conclusions.get("priority_order", []),
                "actionability": conclusions.get("actionability", {}),
                "non_conclusions": conclusions.get("non_conclusions", []),
            },
        }
    )
    return {key: projected[key] for key in EXPECTED_SECTIONS[:6] if key in projected}


def _render_attachment(
    task: SectionTask,
    *,
    previous_output: str = "",
    errors: Sequence[str] | None = None,
) -> str:
    document = task.document
    ordered_spans = sorted(task.spans, key=lambda row: (int(row["token_start"]), row["span_id"]))
    source_map = "\n\n".join(f"[{row['span_id']}] {row['text']}" for row in ordered_spans)
    parts = [
        "# 窄Schema规范",
        SECTION_PROMPT_PATH.read_text(encoding="utf-8"),
        "# 本次唯一section",
        _json(
            {
                "section_key": task.section_key,
                "required_fields": SECTION_FIELDS[task.section_key],
                "detail": SECTION_DETAILS[task.section_key],
            }
        ),
        "# 报告元数据",
        _json(
            {
                "document_id": document["document_id"],
                "title": document["title"],
                "publish_ts": document["publish_ts"],
                "report_type": json.loads(str(document["report_types_json"])),
                "authors_or_institution": document["uploader"],
                "final_schema_version": FEATURE_SCHEMA_VERSION,
                "final_prompt_version": PROMPT_VERSION,
            }
        ),
        (
            f"# 上游已验证sections的确定性目录（{SECTION_UPSTREAM_PROJECTION}；ID只能引用，不得改写）"
            if task.section_key
            in {
                EXPECTED_SECTIONS[5],
                EXPECTED_SECTIONS[6],
                EXPECTED_SECTIONS[7],
            }
            else "# 上游已验证sections（ID只能引用，不得改写）"
        ),
        _json(_project_upstream_for_prompt(task.section_key, task.upstream)),
        "# 带source_span_id的完整报告",
        source_map,
    ]
    if errors:
        parts.extend(
            [
                "# 上次输出",
                previous_output,
                "# 确定性校验错误",
                "\n".join(f"- {error}" for error in errors),
            ]
        )
    return "\n\n".join(parts)


def _pending_section_row(task: SectionTask, client: SectionQoderClient) -> dict[str, Any]:
    upstream_hash = hashlib.sha256(
        _json(_project_upstream_for_prompt(task.section_key, task.upstream)).encode("utf-8")
    ).hexdigest()
    attachment = _render_attachment(task)
    return {
        "document_id": task.document["document_id"],
        "document_hash": task.document["clean_content_hash"],
        "section_key": task.section_key,
        "section_schema_version": SECTION_SCHEMA_VERSION,
        "section_prompt_version": SECTION_PROMPT_VERSION,
        "section_system_prompt_version": SECTION_SYSTEM_PROMPT_VERSION,
        "section_input_protocol": SECTION_INPUT_PROTOCOL,
        "extractor_version": SEGMENTED_EXTRACTOR_VERSION,
        "qoder_model": client.config.model or "default",
        "llm_executor": client.config.executable,
        "llm_model": client.config.model,
        "llm_reasoning_effort": client.config.reasoning_effort,
        "llm_input_protocol": SECTION_INPUT_PROTOCOL,
        "status": "pending",
        "attempts": 0,
        "section_input_hash": hashlib.sha256(
            (
                attachment + f"\n{client.config.executable}|{client.config.model}|"
                f"{client.config.reasoning_effort}|{SECTION_INPUT_PROTOCOL}"
            ).encode("utf-8")
        ).hexdigest(),
        "upstream_hash": upstream_hash,
        "analysis": "",
        "section_json": "",
        "llm_audit_json": "{}",
        "llm_attempt_audits_json": "[]",
        "raw_response": "",
        "error": "",
        "labeled_at": "",
    }


def _extract_one_section(task: SectionTask, client: SectionQoderClient) -> dict[str, Any]:
    row = _pending_section_row(task, client)
    known_span_ids = {str(span["span_id"]) for span in task.spans}
    raw_response = ""
    analysis = ""
    section_payload: dict[str, Any] | None = None
    errors: list[str] = []
    attempt_audits: list[dict[str, Any]] = []
    attempts = 0
    for attempt in range(1, client.config.attempts + 1):
        attempts = attempt
        attachment = _render_attachment(
            task,
            previous_output=raw_response,
            errors=errors if attempt > 1 else None,
        )
        try:
            invocation = client.invoke(attachment, repair=attempt > 1)
            if isinstance(invocation, tuple):
                raw_response, invocation_audit = invocation
            elif not isinstance(client, SectionQoderClient):
                raw_response = invocation
                invocation_audit = {
                    "audit_source": "injected_test_double",
                    "context_contaminated": False,
                    "tool_item_types": [],
                }
            else:
                raise RuntimeError("Codex分段抽取器没有返回调用审计")
            attempt_audits.append(invocation_audit)
            section_payload, analysis = _parse_section(raw_response)
            errors = _validate_section(
                section_payload,
                document_id=str(task.document["document_id"]),
                section_key=task.section_key,
                known_span_ids=known_span_ids,
                upstream=task.upstream,
            )
        except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as exc:
            errors = [f"{type(exc).__name__}: {exc}"]
            section_payload = None
            if (
                isinstance(exc, (OSError, RuntimeError, subprocess.TimeoutExpired))
                and attempt >= client.config.attempts
            ):
                break
        if not errors and section_payload is not None:
            break
    valid = not errors and section_payload is not None
    row.update(
        {
            "status": "valid" if valid else "failed",
            "attempts": attempts,
            "analysis": analysis,
            "section_json": _json(section_payload) if section_payload else "",
            "llm_audit_json": _json(attempt_audits[-1] if attempt_audits else {}),
            "llm_attempt_audits_json": _json(attempt_audits),
            "raw_response": raw_response,
            "error": "" if valid else " | ".join(errors),
            "labeled_at": datetime.now(UTC).isoformat(),
        }
    )
    return row


def _upstream_for(
    document_id: str,
    section_key: str,
    valid_sections: Mapping[tuple[str, str], dict[str, Any]],
) -> dict[str, Any]:
    return {
        upstream_key: valid_sections[(document_id, upstream_key)]
        for upstream_key in UPSTREAM_BY_SECTION[section_key]
        if (document_id, upstream_key) in valid_sections
    }


def _row_payload(row: Mapping[str, Any]) -> dict[str, Any] | None:
    if row.get("status") != "valid":
        return None
    try:
        payload = json.loads(str(row.get("section_json", "")))
    except json.JSONDecodeError:
        return None
    section = payload.get("section") if isinstance(payload, dict) else None
    return section if isinstance(section, dict) else None


def _feature_pack_rows(
    originals: pd.DataFrame,
    section_rows: pd.DataFrame,
    *,
    qoder_model: str,
    llm_executor: str,
    llm_reasoning_effort: str,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    grouped = {str(document_id): frame for document_id, frame in section_rows.groupby("document_id", sort=False)}
    for document in originals.to_dict(orient="records"):
        document_id = str(document["document_id"])
        sections_frame = grouped.get(document_id, pd.DataFrame())
        sections: dict[str, Any] = {}
        errors: list[str] = []
        attempts = 0
        analyses: list[str] = []
        for section_key in EXPECTED_SECTIONS:
            matching = sections_frame.loc[sections_frame["section_key"].astype(str).eq(section_key)]
            if len(matching) != 1:
                errors.append(f"{section_key}:missing")
                continue
            row = matching.iloc[0].to_dict()
            attempts += int(row.get("attempts") or 0)
            if row.get("analysis"):
                analyses.append(f"{section_key}: {row['analysis']}")
            payload = _row_payload(row)
            if payload is None:
                errors.append(f"{section_key}:{row.get('error') or 'invalid'}")
            else:
                sections[section_key] = payload
        valid = not errors and len(sections) == len(EXPECTED_SECTIONS)
        pack = (
            {
                "schema_version": FEATURE_SCHEMA_VERSION,
                "document_id": document_id,
                "sections": sections,
            }
            if valid
            else None
        )
        rows.append(
            {
                "document_id": document_id,
                "document_hash": document["clean_content_hash"],
                "prompt_version": PROMPT_VERSION,
                "extractor_version": SEGMENTED_EXTRACTOR_VERSION,
                "qoder_model": qoder_model,
                "llm_executor": llm_executor,
                "llm_model": qoder_model,
                "llm_reasoning_effort": llm_reasoning_effort,
                "llm_input_protocol": SECTION_INPUT_PROTOCOL,
                "status": "valid" if valid else "failed",
                "attempts": attempts,
                "analysis": "\n".join(analyses),
                "feature_pack_json": _json(pack) if pack else "",
                "raw_response": "",
                "error": "" if valid else " | ".join(errors),
                "labeled_at": datetime.now(UTC).isoformat(),
            }
        )
    return pd.DataFrame(rows, columns=FEATURE_PACK_COLUMNS)


def extract_segmented_baseline_features(
    *,
    generation_root: Path = DEFAULT_GENERATION_ROOT,
    retrieval_root: Path = DEFAULT_RETRIEVAL_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    qoder_config: QoderConfig | None = None,
    client: SectionQoderClient | None = None,
    force: bool = False,
    source_feature_root: Path | None = None,
    source_document_id: str | None = None,
) -> dict[str, Any]:
    if (source_feature_root is None) != (source_document_id is None):
        raise ValueError("source_feature_root与source_document_id必须同时提供或同时省略")
    if source_feature_root is not None and source_document_id is not None:
        input_mode = "prepared_feature_source"
        target_document_id = str(source_document_id)

        def read_document_frame(name: str) -> pd.DataFrame:
            path = source_feature_root / f"{name}.parquet"
            frame = pd.read_parquet(path)
            if "document_id" not in frame:
                raise ValueError(f"{name}缺少document_id")
            return frame.loc[frame["document_id"].astype(str).eq(target_document_id)].copy()

        originals = read_document_frame("original_documents")
        spans = read_document_frame("source_spans")
        chunks = read_document_frame("retrieval_chunks")
        dedup = read_document_frame("dedup_clusters")
        audit_path = source_feature_root / "feature_audit.parquet"
        prepare_audit = (
            read_document_frame("feature_audit")
            if audit_path.exists()
            else pd.DataFrame(
                columns=[
                    "severity",
                    "stage",
                    "event_type",
                    "document_id",
                    "detail",
                ]
            )
        )
        if len(originals) != 1:
            raise ValueError(f"source_document_id必须唯一命中OriginalDocument，实际{len(originals)}")
        if spans.empty:
            raise ValueError("source_document_id没有source span，拒绝抽取")
    else:
        input_mode = "generated_reports"
        reports = pd.read_parquet(generation_root / "generated_reports.parquet")
        manifest = pd.read_parquet(retrieval_root / "run_manifest.parquet")
        if len(manifest) != 1:
            raise ValueError("retrieval run_manifest 必须只有一行")
        target_document_id = str(manifest.iloc[0]["target_document_id"])
        documents = _generated_documents(reports, manifest.iloc[0])
        blocks = pd.DataFrame(
            columns=[
                "block_id",
                "document_id",
                "order_path",
                "block_type",
                "title",
                "text_plain",
                "payload_json",
            ]
        )
        originals, spans, chunks, dedup, prepare_audit = prepare_corpus(documents, blocks, config=PipelineConfig())
    spans_by_document = {
        str(document_id): frame.to_dict(orient="records")
        for document_id, frame in spans.groupby("document_id", sort=False)
    }
    documents_by_id = {str(row["document_id"]): row for row in originals.to_dict(orient="records")}
    qoder_config = qoder_config or QoderConfig(max_output_tokens=8_192, workers=4)
    client = client or SectionQoderClient(qoder_config)
    writer = CacheWriter(
        "panyue",
        "agent",
        (
            "market_research_training_r1_target_features_segmented"
            if input_mode == "prepared_feature_source"
            else "market_research_training_r1_answer_features_segmented"
        ),
        root=output_root,
    )
    writer.write_indicator("original_documents", originals)
    writer.write_indicator("source_spans", spans)
    writer.write_indicator("retrieval_chunks", chunks)
    writer.write_indicator("dedup_clusters", dedup)

    existing_path = output_root / "section_packs.parquet"
    existing_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    if existing_path.exists() and not force:
        existing = pd.read_parquet(existing_path)
        existing_by_key = {
            (str(row["document_id"]), str(row["section_key"])): row for row in existing.to_dict(orient="records")
        }
    rows_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    valid_sections: dict[tuple[str, str], dict[str, Any]] = {}

    for stage in SECTION_STAGES:
        tasks: list[SectionTask] = []
        for document_id, document in documents_by_id.items():
            for section_key in stage:
                upstream_keys = UPSTREAM_BY_SECTION[section_key]
                if any((document_id, upstream_key) not in valid_sections for upstream_key in upstream_keys):
                    task = SectionTask(
                        document=document,
                        spans=spans_by_document[document_id],
                        section_key=section_key,
                        upstream={},
                    )
                    row = _pending_section_row(task, client)
                    row.update(
                        {
                            "status": "blocked",
                            "error": "upstream_section_failed",
                            "labeled_at": datetime.now(UTC).isoformat(),
                        }
                    )
                    rows_by_key[(document_id, section_key)] = row
                    continue
                upstream = _upstream_for(document_id, section_key, valid_sections)
                task = SectionTask(
                    document=document,
                    spans=spans_by_document[document_id],
                    section_key=section_key,
                    upstream=upstream,
                )
                pending = _pending_section_row(task, client)
                previous = existing_by_key.get((document_id, section_key))
                if (
                    previous
                    and previous.get("status") == "valid"
                    and previous.get("document_hash") == pending["document_hash"]
                    and previous.get("section_input_hash") == pending["section_input_hash"]
                    and previous.get("extractor_version") == SEGMENTED_EXTRACTOR_VERSION
                    and bool(previous.get("llm_audit_json"))
                ):
                    rows_by_key[(document_id, section_key)] = previous
                    payload = _row_payload(previous)
                    if payload is not None:
                        valid_sections[(document_id, section_key)] = payload
                else:
                    rows_by_key[(document_id, section_key)] = previous if previous is not None else pending
                    tasks.append(task)
        writer.write_indicator(
            "section_packs",
            pd.DataFrame(rows_by_key.values(), columns=SECTION_RESULT_COLUMNS),
        )
        if tasks:
            with ThreadPoolExecutor(max_workers=min(qoder_config.workers, len(tasks))) as executor:
                futures = {executor.submit(_extract_one_section, task, client): task for task in tasks}
                for future in as_completed(futures):
                    task = futures[future]
                    key = (
                        str(task.document["document_id"]),
                        task.section_key,
                    )
                    try:
                        row = future.result()
                    except Exception as exc:  # noqa: BLE001
                        row = _pending_section_row(task, client)
                        row.update(
                            {
                                "status": "failed",
                                "attempts": qoder_config.attempts,
                                "error": f"{type(exc).__name__}: {exc}",
                                "labeled_at": datetime.now(UTC).isoformat(),
                            }
                        )
                    rows_by_key[key] = row
                    payload = _row_payload(row)
                    if payload is not None:
                        valid_sections[key] = payload
                    writer.write_indicator(
                        "section_packs",
                        pd.DataFrame(
                            rows_by_key.values(),
                            columns=SECTION_RESULT_COLUMNS,
                        ),
                    )

    section_rows = pd.DataFrame(rows_by_key.values(), columns=SECTION_RESULT_COLUMNS).sort_values(
        ["document_id", "section_key"]
    )
    feature_packs = _feature_pack_rows(
        originals,
        section_rows,
        qoder_model=qoder_config.model or "default",
        llm_executor=qoder_config.executable,
        llm_reasoning_effort=qoder_config.reasoning_effort,
    )
    writer.write_indicator("section_packs", section_rows)
    writer.write_indicator("feature_packs", feature_packs)
    feature_tables = flatten_feature_packs(feature_packs, originals)
    for name, frame in feature_tables.items():
        writer.write_indicator(name, frame)
    section_failures = section_rows.loc[~section_rows["status"].eq("valid")]
    section_audit = section_failures[["document_id", "section_key", "status", "attempts", "error"]].copy()
    writer.write_indicator("section_audit", section_audit)
    writer.write_indicator("feature_audit", prepare_audit)
    valid_count = int(feature_packs["status"].eq("valid").sum())
    code_hash = hashlib.sha256(
        Path(__file__).read_bytes() + SECTION_PROMPT_PATH.read_bytes() + SECTION_SYSTEM_PROMPT_PATH.read_bytes()
    ).hexdigest()
    meta_path = writer.finalize(
        version=SEGMENTED_EXTRACTOR_VERSION,
        code_hash=code_hash,
        extra={
            "target_document_id": target_document_id,
            "input_mode": input_mode,
            "documents": len(originals),
            "sections_valid": int(section_rows["status"].eq("valid").sum()),
            "sections_total": len(section_rows),
            "feature_pack_valid": valid_count,
        },
    )
    if input_mode == "prepared_feature_source":
        navigation = (
            "> 导航: "
            "[[cache/panyue_corpus_agent_market_research_training_features/meta|"
            "← Article PIT特征]] · "
            "[[cache/panyue_agent_market_research_training_r1_semantic_evaluation/meta|"
            "结构语义评价 →]]\n\n"
        )
    else:
        navigation = (
            "> 导航: "
            "[[cache/panyue_agent_market_research_training_r1_generation/meta|"
            "← 生成报告]] · "
            "[[cache/panyue_agent_market_research_training_r1_answer_features/meta|"
            "一次性抽取失败证据]] · "
            "[[cache/panyue_agent_market_research_training_r1_semantic_evaluation/meta|"
            "结构语义评价 →]]\n\n"
        )
    meta_path.write_text(navigation + meta_path.read_text(encoding="utf-8"), encoding="utf-8")
    return {
        "output_root": output_root,
        "input_mode": input_mode,
        "documents": len(originals),
        "sections_valid": int(section_rows["status"].eq("valid").sum()),
        "sections_failed": int(section_rows["status"].eq("failed").sum()),
        "sections_blocked": int(section_rows["status"].eq("blocked").sum()),
        "feature_pack_valid": valid_count,
        "feature_pack_failed": int(feature_packs["status"].eq("failed").sum()),
        "section_status_counts": section_rows["status"].value_counts().to_dict(),
    }
