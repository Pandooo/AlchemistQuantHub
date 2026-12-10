#!/usr/bin/env python3
"""ReportFeaturePack 的结构语义配对与确定性 30/50/20 评分。"""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from sklearn.feature_extraction.text import TfidfVectorizer

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime.cache_dir import resolve as resolve_cache_dir

try:
    from .baseline_generation import DEFAULT_OUTPUT_ROOT as DEFAULT_GENERATION_ROOT
    from .baseline_retrieval import DEFAULT_OUTPUT_ROOT as DEFAULT_RETRIEVAL_ROOT
    from .codex_text_runtime import (
        CODEX_TEXT_INPUT_PROTOCOL,
        DEFAULT_TRAINING_LLM_EXECUTOR,
        DEFAULT_TRAINING_LLM_MODEL,
        DEFAULT_TRAINING_LLM_REASONING_EFFORT,
        invoke_codex_text,
    )
except ImportError:  # 允许从 exploration/ 目录直接执行 CLI。
    from baseline_generation import DEFAULT_OUTPUT_ROOT as DEFAULT_GENERATION_ROOT
    from baseline_retrieval import DEFAULT_OUTPUT_ROOT as DEFAULT_RETRIEVAL_ROOT
    from codex_text_runtime import (
        CODEX_TEXT_INPUT_PROTOCOL,
        DEFAULT_TRAINING_LLM_EXECUTOR,
        DEFAULT_TRAINING_LLM_MODEL,
        DEFAULT_TRAINING_LLM_REASONING_EFFORT,
        invoke_codex_text,
    )

DEFAULT_TARGET_ROOT = resolve_cache_dir(
    "panyue",
    "agent",
    "market_research_training_r1_target_features_segmented_stdin_v1",
)
DEFAULT_ANSWER_ROOT = resolve_cache_dir(
    "panyue",
    "agent",
    "market_research_training_r1_answer_features_segmented_stdin_v1",
)
DEFAULT_OUTPUT_ROOT = resolve_cache_dir("panyue", "agent", "market_research_training_r1_semantic_evaluation")
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "semantic_pair_judge.v1.txt"
SYSTEM_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "semantic_pair_judge.system.v1.txt"

EVALUATOR_VERSION = "semantic_structural_evaluator.v1"
JUDGE_PROMPT_VERSION = "semantic_pair_judge.v1"
JUDGE_SYSTEM_PROMPT_VERSION = "semantic_pair_judge.system.v1"
INPUT_PROTOCOL = CODEX_TEXT_INPUT_PROTOCOL
CALIBRATION_STATUS = "machine_proxy_uncalibrated"
GROUNDING_WINDOW_TOKENS = 40
FULL_CARTESIAN_DOMAINS = {"chain", "conflict"}
DATA_VERDICT_WEIGHTS = {
    "same_metric": 1.0,
    "same_concept_different_measure": 0.70,
    "valid_proxy": 0.40,
    "unrelated": 0.0,
    "contradictory_scope": 0.0,
}
OTHER_VERDICTS = {"aligned", "partial", "unrelated", "contradictory"}
DOMAIN_TABLES = {
    "evidence": ("evidence_items", "evidence_id"),
    "edge": ("causal_edges", "edge_id"),
    "chain": ("causal_chains", "chain_id"),
    "conflict": ("conflict_cards", "conflict_id"),
}
CITATION_PATTERN = re.compile(r"\[(chunk_[A-Za-z0-9]+)\]")
NUMERIC_OR_DATE_PATTERN = re.compile(r"(?:\d|[一二三四五六七八九十]+(?:年|月|日|季度))")
DIRECTION_PATTERN = re.compile(
    r"(?:上升|下降|回升|回落|增加|减少|增长|收缩|扩张|走强|走弱|"
    r"偏多|偏空|超预期|不及预期|高于|低于|改善|恶化|流入|流出|"
    r"增持|减持|宽松|收紧|上行|下行|抬升|下滑|修复|承压|企稳|"
    r"加息|降息)"
)


@dataclass(frozen=True)
class JudgeConfig:
    executable: str = DEFAULT_TRAINING_LLM_EXECUTOR
    model: str = DEFAULT_TRAINING_LLM_MODEL
    reasoning_effort: str = DEFAULT_TRAINING_LLM_REASONING_EFFORT
    timeout_seconds: int = 450
    attempts: int = 2
    workers: int = 3
    batch_size: int = 30
    max_output_tokens: int = 8_192
    candidate_top_k: int = 5
    candidate_reverse_top_k: int = 2


class SemanticJudgeClient:
    def __init__(
        self,
        config: JudgeConfig,
        *,
        cwd: Path | None = None,
    ) -> None:
        self.config = config
        self.cwd = cwd or Path(__file__).resolve().parents[3]

    def invoke(self, prompt: str) -> tuple[str, dict[str, Any]]:
        full_prompt = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8") + "\n\n# 已内联的完整候选对输入\n\n" + prompt
        result = invoke_codex_text(
            full_prompt,
            executable=self.config.executable,
            model=self.config.model,
            reasoning_effort=self.config.reasoning_effort,
            timeout_seconds=self.config.timeout_seconds,
        )
        return result.text, result.audit


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _normalized_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _decode_json(value: Any, default: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    text = _normalized_text(value)
    if not text:
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return default


def _cache_code_hash(root: Path) -> str:
    meta_path = root / "meta.md"
    if not meta_path.exists():
        return ""
    match = re.search(
        r"^- 代码哈希:\s*([0-9a-f]{64})\s*$",
        meta_path.read_text(encoding="utf-8"),
        flags=re.MULTILINE,
    )
    return match.group(1) if match else ""


def _payload_from_row(row: Mapping[str, Any]) -> dict[str, Any]:
    payload = _decode_json(row.get("payload_json"), {})
    if isinstance(payload, dict) and payload:
        return payload
    ignored = {"document_id", "payload_json"}
    return {
        key: value
        for key, value in row.items()
        if key not in ignored and not (isinstance(value, float) and math.isnan(value))
    }


def _item_text(payload: Mapping[str, Any]) -> str:
    return _json(payload)


def _read_document_items(
    root: Path,
    *,
    document_id: str,
) -> dict[str, list[dict[str, Any]]]:
    raw: dict[str, list[dict[str, Any]]] = {}
    edge_payloads: dict[str, dict[str, Any]] = {}
    source_frames: dict[str, pd.DataFrame] = {}
    for domain, (table_name, id_column) in DOMAIN_TABLES.items():
        frame = pd.read_parquet(root / f"{table_name}.parquet")
        frame = frame.loc[frame["document_id"].astype(str).eq(document_id)].copy()
        source_frames[domain] = frame
        items: list[dict[str, Any]] = []
        for row in frame.to_dict(orient="records"):
            item_id = _normalized_text(row.get(id_column))
            payload = _payload_from_row(row)
            if domain == "edge":
                edge_payloads[item_id] = payload
            items.append(
                {
                    "item_id": item_id,
                    "payload": payload,
                    "text": _item_text(payload),
                }
            )
        raw[domain] = items

    for item in raw["chain"]:
        payload = dict(item["payload"])
        path = payload.get("path") or payload.get("edge_refs") or payload.get("causal_edge_ids") or []
        path_values = path if isinstance(path, list) else [path]
        payload["path_semantics"] = [
            edge_payloads.get(str(value), {"unresolved_path_item": value}) for value in path_values
        ]
        item["payload"] = payload
        item["text"] = _item_text(payload)

    condition_items: list[dict[str, Any]] = []
    for domain in ("edge", "chain"):
        id_column = DOMAIN_TABLES[domain][1]
        for row in source_frames[domain].to_dict(orient="records"):
            source_item_id = _normalized_text(row.get(id_column))
            for key, kind in (
                ("conditions_json", "condition"),
                ("failure_conditions_json", "failure_condition"),
            ):
                values = _decode_json(row.get(key), [])
                if not isinstance(values, list):
                    values = [values]
                for ordinal, value in enumerate(values):
                    text = _normalized_text(_json(value) if isinstance(value, (dict, list)) else value)
                    if not text:
                        continue
                    item_id = (
                        "condition_"
                        + _sha256_text(f"{document_id}|{domain}|{source_item_id}|{kind}|{ordinal}|{text}")[:24]
                    )
                    payload = {
                        "condition_kind": kind,
                        "condition_text": text,
                        "source_domain": domain,
                    }
                    condition_items.append(
                        {
                            "item_id": item_id,
                            "payload": payload,
                            "text": _item_text(payload),
                        }
                    )
    raw["condition"] = condition_items
    return raw


def _claim_sensitivity(payload: Mapping[str, Any]) -> tuple[str, list[str]]:
    text = " ".join(
        _normalized_text(payload.get(key))
        for key in (
            "surface_text",
            "indicator",
            "time_range",
            "value_or_direction",
            "comparison_basis",
        )
    )
    kinds: list[str] = []
    if NUMERIC_OR_DATE_PATTERN.search(text):
        kinds.append("numeric_or_date")
    if DIRECTION_PATTERN.search(text):
        kinds.append("direction")
    return text, kinds


def _groundedness_audit(
    *,
    answer_root: Path,
    reports: pd.DataFrame,
    arm_items: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]],
) -> tuple[pd.DataFrame, dict[str, set[str]]]:
    spans_path = answer_root / "source_spans.parquet"
    spans = (
        pd.read_parquet(spans_path)
        if spans_path.exists()
        else pd.DataFrame(
            columns=[
                "span_id",
                "document_id",
                "token_start",
                "token_end",
                "text",
            ]
        )
    )
    rows: list[dict[str, Any]] = []
    blocked: dict[str, set[str]] = {}
    for report in reports.to_dict(orient="records"):
        arm = str(report["arm"])
        if arm not in arm_items:
            continue
        document_id = f"generated:{report.get('target_document_id', '')}:{arm}"
        matching_documents = spans.loc[spans["document_id"].astype(str).str.endswith(f":{arm}")]
        matching_document_ids = sorted(set(matching_documents["document_id"].astype(str)))
        if len(matching_document_ids) > 1:
            raise ValueError(f"groundedness arm={arm}命中多个answer document: {matching_document_ids}")
        if matching_document_ids:
            document_id = matching_document_ids[0]
        document_spans = spans.loc[spans["document_id"].astype(str).eq(document_id)].copy()
        document_spans["token_start"] = pd.to_numeric(document_spans["token_start"], errors="coerce")
        document_spans["token_end"] = pd.to_numeric(document_spans["token_end"], errors="coerce")
        span_by_id = {str(row["span_id"]): row for row in document_spans.to_dict(orient="records")}
        decoded_citations = _decode_json(report.get("citation_chunk_ids_json"), [])
        if not isinstance(decoded_citations, list):
            decoded_citations = []
        allowed_citations = {str(value) for value in decoded_citations}
        arm_blocked: set[str] = set()
        for item in arm_items[arm]["evidence"]:
            item_id = str(item["item_id"])
            payload = item["payload"]
            claim_text, sensitivity = _claim_sensitivity(payload)
            source_span_ids = payload.get("source_span_ids", [])
            if not isinstance(source_span_ids, list):
                source_span_ids = [source_span_ids]
            window_texts: list[str] = []
            for span_id in source_span_ids:
                anchor = span_by_id.get(str(span_id))
                if anchor is None:
                    continue
                start = float(anchor["token_start"]) - GROUNDING_WINDOW_TOKENS
                end = float(anchor["token_end"]) + GROUNDING_WINDOW_TOKENS
                neighbors = document_spans.loc[
                    document_spans["token_start"].lt(end) & document_spans["token_end"].gt(start)
                ].sort_values(["token_start", "span_id"])
                window_texts.extend(neighbors["text"].astype(str).tolist())
            citation_ids = sorted(set(CITATION_PATTERN.findall(" ".join(window_texts))))
            accepted = sorted(set(citation_ids) & allowed_citations)
            required = bool(sensitivity)
            grounded = not required or bool(accepted)
            if required and not grounded:
                arm_blocked.add(item_id)
            rows.append(
                {
                    "arm": arm,
                    "document_id": document_id,
                    "evidence_id": item_id,
                    "claim_text": claim_text,
                    "sensitivity_types_json": _json(sensitivity),
                    "citation_required": required,
                    "source_span_ids_json": _json(source_span_ids),
                    "citation_ids_json": _json(citation_ids),
                    "accepted_citation_ids_json": _json(accepted),
                    "allowed_citation_count": len(allowed_citations),
                    "status": ("not_required" if not required else ("grounded" if grounded else "unsupported")),
                    "pair_score_blocked": required and not grounded,
                }
            )
        blocked[arm] = arm_blocked
    return pd.DataFrame(rows), blocked


def _tfidf_similarity(
    target_items: Sequence[Mapping[str, Any]],
    answer_items: Sequence[Mapping[str, Any]],
) -> np.ndarray:
    if not target_items or not answer_items:
        return np.zeros((len(target_items), len(answer_items)), dtype=float)
    texts = [str(item["text"]) for item in target_items] + [str(item["text"]) for item in answer_items]
    try:
        matrix = TfidfVectorizer(
            analyzer="char",
            ngram_range=(2, 4),
            lowercase=True,
            norm="l2",
        ).fit_transform(texts)
    except ValueError:
        return np.zeros((len(target_items), len(answer_items)), dtype=float)
    return (matrix[: len(target_items)] @ matrix[len(target_items) :].T).toarray()


def _candidate_pairs(
    *,
    arm: str,
    domain: str,
    target_items: Sequence[Mapping[str, Any]],
    answer_items: Sequence[Mapping[str, Any]],
    top_k: int,
    reverse_top_k: int,
) -> list[dict[str, Any]]:
    if not target_items or not answer_items:
        return []
    similarity = _tfidf_similarity(target_items, answer_items)
    selected: dict[tuple[int, int], set[str]] = {}

    def add(target_index: int, answer_index: int, method: str) -> None:
        selected.setdefault((target_index, answer_index), set()).add(method)

    if domain in FULL_CARTESIAN_DOMAINS:
        for target_index in range(len(target_items)):
            for answer_index in range(len(answer_items)):
                add(target_index, answer_index, "full_cartesian")
    else:
        for target_index in range(len(target_items)):
            order = np.argsort(-similarity[target_index], kind="stable")[: min(top_k, len(answer_items))]
            for answer_index in order:
                add(target_index, int(answer_index), "target_topk_tfidf")
        for answer_index in range(len(answer_items)):
            order = np.argsort(-similarity[:, answer_index], kind="stable")[: min(reverse_top_k, len(target_items))]
            for target_index in order:
                add(int(target_index), answer_index, "answer_reverse_topk_tfidf")

    if domain == "evidence":
        target_concepts: dict[str, list[int]] = {}
        answer_concepts: dict[str, list[int]] = {}
        for index, item in enumerate(target_items):
            concept = _normalized_text(
                item["payload"].get("standardized_concept") or item["payload"].get("economic_concept")
            ).casefold()
            if concept:
                target_concepts.setdefault(concept, []).append(index)
        for index, item in enumerate(answer_items):
            concept = _normalized_text(
                item["payload"].get("standardized_concept") or item["payload"].get("economic_concept")
            ).casefold()
            if concept:
                answer_concepts.setdefault(concept, []).append(index)
        for concept in sorted(set(target_concepts) & set(answer_concepts)):
            for target_index in target_concepts[concept]:
                for answer_index in answer_concepts[concept]:
                    add(target_index, answer_index, "exact_standardized_concept")

    rows: list[dict[str, Any]] = []
    for target_index, answer_index in sorted(selected):
        target = target_items[target_index]
        answer = answer_items[answer_index]
        target_json = _json(target["payload"])
        answer_json = _json(answer["payload"])
        pair_id = (
            "pair_"
            + _sha256_text(
                "|".join(
                    [
                        EVALUATOR_VERSION,
                        domain,
                        str(target["item_id"]),
                        str(answer["item_id"]),
                        _sha256_text(target_json),
                        _sha256_text(answer_json),
                    ]
                )
            )[:24]
        )
        input_hash = _sha256_text(
            "|".join(
                [
                    JUDGE_PROMPT_VERSION,
                    JUDGE_SYSTEM_PROMPT_VERSION,
                    domain,
                    pair_id,
                    target_json,
                    answer_json,
                ]
            )
        )
        rows.append(
            {
                "arm": arm,
                "domain": domain,
                "pair_id": pair_id,
                "target_id": target["item_id"],
                "answer_id": answer["item_id"],
                "target_payload_json": target_json,
                "answer_payload_json": answer_json,
                "candidate_method": ",".join(sorted(selected[(target_index, answer_index)])),
                "candidate_similarity": float(similarity[target_index, answer_index]),
                "input_hash": input_hash,
            }
        )
    return rows


def _parse_judgment_tsv(
    text: str,
    *,
    expected_pair_ids: set[str],
    domain: str,
) -> list[dict[str, Any]]:
    cleaned = re.sub(r"^```(?:text|tsv)?\s*", "", text.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in cleaned.splitlines():
        line = line.strip().strip("`")
        if not line:
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 9:
            raise ValueError(f"TSV列数应为9，实际{len(parts)}: {line[:200]}")
        pair_id, verdict, *tail = parts
        if pair_id not in expected_pair_ids:
            raise ValueError(f"未知pair_id: {pair_id}")
        if pair_id in seen:
            raise ValueError(f"重复pair_id: {pair_id}")
        seen.add(pair_id)
        allowed = set(DATA_VERDICT_WEIGHTS) if domain == "evidence" else OTHER_VERDICTS
        if verdict not in allowed:
            raise ValueError(f"{pair_id} verdict非法: {verdict}")
        scores: list[int] = []
        for raw in tail[:5]:
            try:
                score = int(raw)
            except ValueError as exc:
                raise ValueError(f"{pair_id} score非整数: {raw}") from exc
            if score not in {0, 1, 2, 3, 4}:
                raise ValueError(f"{pair_id} score越界: {score}")
            scores.append(score)
        contradiction = tail[5].casefold()
        if contradiction not in {"yes", "no"}:
            raise ValueError(f"{pair_id} contradiction非法: {contradiction}")
        rows.append(
            {
                "pair_id": pair_id,
                "verdict": verdict,
                "score_a": scores[0],
                "score_b": scores[1],
                "score_c": scores[2],
                "score_d": scores[3],
                "score_e": scores[4],
                "contradiction": contradiction == "yes",
                "rationale": tail[6][:200],
            }
        )
    missing = sorted(expected_pair_ids - seen)
    if missing:
        raise ValueError(f"遗漏pair_id: {missing[:20]}")
    return rows


def _batch_prompt(
    candidates: Sequence[Mapping[str, Any]],
    *,
    domain: str,
    previous_output: str = "",
    previous_error: str = "",
) -> str:
    lines = []
    for row in candidates:
        lines.append(
            _json(
                {
                    "pair_id": row["pair_id"],
                    "domain": domain,
                    "target": json.loads(str(row["target_payload_json"])),
                    "answer": json.loads(str(row["answer_payload_json"])),
                }
            )
        )
    parts = [
        PROMPT_PATH.read_text(encoding="utf-8"),
        f"# 本批domain\n{domain}",
        "# 候选对JSONL",
        "\n".join(lines),
    ]
    if previous_error:
        parts.extend(
            [
                "# 上次输出",
                previous_output,
                "# 确定性校验错误",
                previous_error,
                "# 修复要求",
                "只修复格式或遗漏，仍逐个返回本批全部pair_id。",
            ]
        )
    return "\n\n".join(parts)


def _judge_batch(
    candidates: Sequence[Mapping[str, Any]],
    *,
    domain: str,
    client: SemanticJudgeClient,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pair_ids = {str(row["pair_id"]) for row in candidates}
    previous_output = ""
    error = ""
    attempts = 0
    attempt_audits: list[dict[str, Any]] = []
    parsed: list[dict[str, Any]] | None = None
    for attempt in range(1, client.config.attempts + 1):
        attempts = attempt
        try:
            invocation = client.invoke(
                _batch_prompt(
                    candidates,
                    domain=domain,
                    previous_output=previous_output,
                    previous_error=error,
                )
            )
            if isinstance(invocation, tuple):
                previous_output, invocation_audit = invocation
            elif not isinstance(client, SemanticJudgeClient):
                previous_output = invocation
                invocation_audit = {
                    "audit_source": "injected_test_double",
                    "context_contaminated": False,
                    "tool_item_types": [],
                }
            else:
                raise RuntimeError("Codex语义judge没有返回调用审计")
            attempt_audits.append(invocation_audit)
            parsed = _parse_judgment_tsv(
                previous_output,
                expected_pair_ids=pair_ids,
                domain=domain,
            )
            error = ""
            break
        except (
            OSError,
            RuntimeError,
            subprocess.TimeoutExpired,
            ValueError,
        ) as exc:
            error = f"{type(exc).__name__}: {exc}"
    batch_id = "judge_batch_" + _sha256_text("|".join(sorted(pair_ids)))[:24]
    batch_row = {
        "batch_id": batch_id,
        "domain": domain,
        "pair_ids_json": _json(sorted(pair_ids)),
        "status": "valid" if parsed is not None else "failed",
        "attempts": attempts,
        "judge_model": client.config.model,
        "judge_executor": client.config.executable,
        "judge_reasoning_effort": client.config.reasoning_effort,
        "input_protocol": INPUT_PROTOCOL,
        "llm_audit_json": _json(attempt_audits[-1] if attempt_audits else {}),
        "llm_attempt_audits_json": _json(attempt_audits),
        "raw_response": previous_output,
        "error": error,
        "judged_at": datetime.now(UTC).isoformat(),
    }
    if parsed is None:
        parsed = [
            {
                "pair_id": pair_id,
                "verdict": "",
                "score_a": np.nan,
                "score_b": np.nan,
                "score_c": np.nan,
                "score_d": np.nan,
                "score_e": np.nan,
                "contradiction": False,
                "rationale": "",
            }
            for pair_id in sorted(pair_ids)
        ]
    for row in parsed:
        row.update(
            {
                "status": batch_row["status"],
                "attempts": attempts,
                "batch_id": batch_id,
                "judge_model": client.config.model,
                "judge_executor": client.config.executable,
                "judge_reasoning_effort": client.config.reasoning_effort,
                "judge_prompt_version": JUDGE_PROMPT_VERSION,
                "judge_system_prompt_version": JUDGE_SYSTEM_PROMPT_VERSION,
                "input_protocol": INPUT_PROTOCOL,
                "llm_audit_json": batch_row["llm_audit_json"],
                "llm_attempt_audits_json": batch_row["llm_attempt_audits_json"],
                "error": error,
                "judged_at": batch_row["judged_at"],
            }
        )
    return parsed, batch_row


def _pair_components(row: Mapping[str, Any], domain: str) -> tuple[float, dict[str, float]]:
    scores = [float(row[f"score_{key}"]) / 4.0 for key in "abcde"]
    if bool(row.get("contradiction")):
        return 0.0, {key: 0.0 for key in "abcde"}
    components = dict(zip("abcde", scores, strict=True))
    if domain == "evidence":
        base = DATA_VERDICT_WEIGHTS.get(str(row.get("verdict")), 0.0)
        return base * sum(scores[:4]) / 4.0, components
    if domain == "edge":
        weights = (0.25, 0.25, 0.20, 0.15, 0.15)
    elif domain == "chain":
        weights = (0.20, 0.50, 0.20, 0.10, 0.0)
    elif domain == "condition":
        weights = (0.80, 0.20, 0.0, 0.0, 0.0)
    elif domain == "conflict":
        weights = (0.30, 0.30, 0.25, 0.15, 0.0)
    else:
        raise ValueError(f"未知domain: {domain}")
    return sum(weight * score for weight, score in zip(weights, scores, strict=True)), components


def _match_domain(
    *,
    arm: str,
    domain: str,
    target_items: Sequence[Mapping[str, Any]],
    answer_items: Sequence[Mapping[str, Any]],
    candidates: pd.DataFrame,
    judgments: pd.DataFrame,
    blocked_answer_ids: set[str] | None = None,
) -> tuple[dict[str, float], list[dict[str, Any]], list[dict[str, Any]]]:
    blocked_answer_ids = blocked_answer_ids or set()
    target_ids = [str(item["item_id"]) for item in target_items]
    answer_ids = [str(item["item_id"]) for item in answer_items]
    if not target_ids and not answer_ids:
        base = {
            "score": 1.0,
            "precision": 1.0,
            "recall": 1.0,
            "matched_score_sum": 0.0,
        }
        if domain == "conflict":
            base.update({key: 1.0 for key in ("forces", "constraint", "dominance", "reversal")})
        return base, [], []
    if not target_ids or not answer_ids:
        base = {
            "score": 0.0,
            "precision": 0.0 if answer_ids else 1.0,
            "recall": 0.0 if target_ids else 1.0,
            "matched_score_sum": 0.0,
        }
        if domain == "conflict":
            base.update({key: 0.0 for key in ("forces", "constraint", "dominance", "reversal")})
        unmatched = [
            {
                "arm": arm,
                "domain": domain,
                "side": "target",
                "item_id": item_id,
            }
            for item_id in target_ids
        ] + [
            {
                "arm": arm,
                "domain": domain,
                "side": "answer",
                "item_id": item_id,
            }
            for item_id in answer_ids
        ]
        return base, [], unmatched

    target_position = {value: index for index, value in enumerate(target_ids)}
    answer_position = {value: index for index, value in enumerate(answer_ids)}
    score_matrix = np.zeros((len(target_ids), len(answer_ids)), dtype=float)
    component_matrices = {key: np.zeros_like(score_matrix) for key in "abcde"}
    candidate_lookup = candidates.set_index("pair_id", drop=False)
    judgment_lookup = judgments.set_index("pair_id", drop=False)
    for pair_id in sorted(set(candidate_lookup.index) & set(judgment_lookup.index)):
        candidate = candidate_lookup.loc[pair_id]
        judgment = judgment_lookup.loc[pair_id]
        if isinstance(candidate, pd.DataFrame) or isinstance(judgment, pd.DataFrame):
            raise ValueError(f"pair_id不唯一: {pair_id}")
        if judgment["status"] != "valid":
            continue
        target_index = target_position[str(candidate["target_id"])]
        answer_index = answer_position[str(candidate["answer_id"])]
        if str(candidate["answer_id"]) in blocked_answer_ids:
            continue
        pair_score, components = _pair_components(judgment, domain)
        score_matrix[target_index, answer_index] = pair_score
        for key, value in components.items():
            component_matrices[key][target_index, answer_index] = value

    target_indices, answer_indices = linear_sum_assignment(-score_matrix)
    matched_rows: list[dict[str, Any]] = []
    matched_targets: set[str] = set()
    matched_answers: set[str] = set()
    pair_score_sum = 0.0
    component_sums = {key: 0.0 for key in "abcde"}
    for target_index, answer_index in zip(target_indices, answer_indices, strict=True):
        pair_score = float(score_matrix[target_index, answer_index])
        if pair_score <= 0:
            continue
        target_id = target_ids[target_index]
        answer_id = answer_ids[answer_index]
        pair_score_sum += pair_score
        matched_targets.add(target_id)
        matched_answers.add(answer_id)
        row = {
            "arm": arm,
            "domain": domain,
            "target_id": target_id,
            "answer_id": answer_id,
            "pair_score": pair_score,
        }
        for key in "abcde":
            value = float(component_matrices[key][target_index, answer_index])
            component_sums[key] += value
            row[f"component_{key}"] = value
        matched_rows.append(row)

    precision = pair_score_sum / len(answer_ids)
    recall = pair_score_sum / len(target_ids)
    if domain == "evidence":
        denominator = 4.0 * precision + recall
        score = 5.0 * precision * recall / denominator if denominator else 0.0
    else:
        score = 2.0 * pair_score_sum / (len(target_ids) + len(answer_ids))
    result = {
        "score": float(score),
        "precision": float(precision),
        "recall": float(recall),
        "matched_score_sum": float(pair_score_sum),
    }
    if domain == "conflict":
        denominator = len(target_ids) + len(answer_ids)
        result.update(
            {
                "forces": 2.0 * component_sums["a"] / denominator,
                "constraint": 2.0 * component_sums["b"] / denominator,
                "dominance": 2.0 * component_sums["c"] / denominator,
                "reversal": 2.0 * component_sums["d"] / denominator,
            }
        )
        result["score"] = (
            0.30 * result["forces"]
            + 0.30 * result["constraint"]
            + 0.25 * result["dominance"]
            + 0.15 * result["reversal"]
        )
    unmatched = [
        {
            "arm": arm,
            "domain": domain,
            "side": "target",
            "item_id": item_id,
        }
        for item_id in target_ids
        if item_id not in matched_targets
    ] + [
        {
            "arm": arm,
            "domain": domain,
            "side": "answer",
            "item_id": item_id,
        }
        for item_id in answer_ids
        if item_id not in matched_answers
    ]
    return result, matched_rows, unmatched


def _iter_batches(
    rows: Sequence[Mapping[str, Any]],
    size: int,
) -> Iterable[list[Mapping[str, Any]]]:
    for start in range(0, len(rows), size):
        yield list(rows[start : start + size])


def evaluate_baseline_feature_packs(
    *,
    target_root: Path = DEFAULT_TARGET_ROOT,
    answer_root: Path = DEFAULT_ANSWER_ROOT,
    retrieval_root: Path = DEFAULT_RETRIEVAL_ROOT,
    generation_root: Path = DEFAULT_GENERATION_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    judge_config: JudgeConfig | None = None,
    client: SemanticJudgeClient | None = None,
    force: bool = False,
) -> dict[str, Any]:
    judge_config = judge_config or JudgeConfig()
    client = client or SemanticJudgeClient(judge_config)
    manifest = pd.read_parquet(retrieval_root / "run_manifest.parquet")
    if len(manifest) != 1:
        raise ValueError("retrieval run_manifest必须只有一行")
    manifest_row = manifest.iloc[0]
    target_document_id = str(manifest_row["target_document_id"])
    reports = pd.read_parquet(generation_root / "generated_reports.parquet")
    target_packs = pd.read_parquet(target_root / "feature_packs.parquet")
    answer_packs = pd.read_parquet(answer_root / "feature_packs.parquet")
    target_pack = target_packs.loc[target_packs["document_id"].astype(str).eq(target_document_id)]
    if len(target_pack) != 1 or target_pack.iloc[0]["status"] != "valid":
        raise ValueError("目标FeaturePack不是唯一valid记录")
    protocol_columns = (
        "prompt_version",
        "extractor_version",
        "qoder_model",
        "llm_executor",
        "llm_model",
        "llm_reasoning_effort",
        "llm_input_protocol",
    )
    target_protocol = tuple(str(target_pack.iloc[0].get(column, "")) for column in protocol_columns)
    target_code_hash = _cache_code_hash(target_root)
    answer_code_hash = _cache_code_hash(answer_root)
    if not target_code_hash or not answer_code_hash or target_code_hash != answer_code_hash:
        raise ValueError(
            "target/answer分段抽取代码哈希不一致或缺失，拒绝启动评价: "
            f"target={target_code_hash or 'missing'}, "
            f"answer={answer_code_hash or 'missing'}"
        )

    target_items = _read_document_items(target_root, document_id=target_document_id)
    arm_items: dict[str, dict[str, list[dict[str, Any]]]] = {}
    hard_gate_by_arm: dict[str, list[str]] = {}
    for report in reports.to_dict(orient="records"):
        arm = str(report["arm"])
        answer_document_id = f"generated:{target_document_id}:{arm}"
        answer_pack = answer_packs.loc[answer_packs["document_id"].astype(str).eq(answer_document_id)]
        errors: list[str] = []
        if not bool(manifest_row["hard_gate_pass"]):
            errors.append("retrieval_hard_gate_failed")
        if report.get("status") != "valid":
            errors.append("generation_failed")
        if len(answer_pack) != 1 or answer_pack.iloc[0]["status"] != "valid":
            errors.append("answer_feature_pack_failed")
        elif tuple(str(answer_pack.iloc[0].get(column, "")) for column in protocol_columns) != target_protocol:
            errors.append("extractor_protocol_mismatch")
        elif str(report.get("llm_executor", "")) and (
            str(report.get("llm_executor", "")) != str(answer_pack.iloc[0].get("llm_executor", ""))
            or str(report.get("llm_model", "")) != str(answer_pack.iloc[0].get("llm_model", ""))
            or str(report.get("llm_reasoning_effort", "")) != str(answer_pack.iloc[0].get("llm_reasoning_effort", ""))
        ):
            errors.append("generation_extractor_protocol_mismatch")
        hard_gate_by_arm[arm] = errors
        if not errors:
            arm_items[arm] = _read_document_items(answer_root, document_id=answer_document_id)

    protocol_errors = sorted(
        {error for errors in hard_gate_by_arm.values() for error in errors if error == "extractor_protocol_mismatch"}
    )
    if protocol_errors:
        raise ValueError("target/answer FeaturePack抽取协议不一致，拒绝启动评价")

    groundedness, blocked_evidence_by_arm = _groundedness_audit(
        answer_root=answer_root,
        reports=reports,
        arm_items=arm_items,
    )

    candidate_rows: list[dict[str, Any]] = []
    for arm, answer_items in arm_items.items():
        for domain in ("evidence", "edge", "chain", "condition", "conflict"):
            candidate_rows.extend(
                _candidate_pairs(
                    arm=arm,
                    domain=domain,
                    target_items=target_items[domain],
                    answer_items=answer_items[domain],
                    top_k=judge_config.candidate_top_k,
                    reverse_top_k=judge_config.candidate_reverse_top_k,
                )
            )
    candidates = pd.DataFrame(candidate_rows)
    if candidates.empty:
        raise ValueError("没有可评价候选对")

    writer = CacheWriter(
        "panyue",
        "agent",
        "market_research_training_r1_semantic_evaluation",
        root=output_root,
    )
    writer.write_indicator("evaluation_candidates", candidates)
    writer.write_indicator("groundedness_audit", groundedness)

    existing_path = output_root / "pair_judgments.parquet"
    existing_by_id: dict[str, dict[str, Any]] = {}
    if existing_path.exists() and not force:
        existing = pd.read_parquet(existing_path)
        existing_by_id = {str(row["pair_id"]): row for row in existing.to_dict(orient="records")}
    judgment_by_id: dict[str, dict[str, Any]] = {}
    pending_by_group: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for candidate in candidates.to_dict(orient="records"):
        previous = existing_by_id.get(str(candidate["pair_id"]))
        if (
            previous
            and previous.get("status") == "valid"
            and previous.get("input_hash") == candidate["input_hash"]
            and previous.get("judge_model") == judge_config.model
            and previous.get("judge_executor") == judge_config.executable
            and previous.get("judge_reasoning_effort") == judge_config.reasoning_effort
            and previous.get("judge_prompt_version") == JUDGE_PROMPT_VERSION
            and bool(previous.get("llm_audit_json"))
        ):
            judgment_by_id[str(candidate["pair_id"])] = previous
        else:
            pending_by_group.setdefault((str(candidate["arm"]), str(candidate["domain"])), []).append(candidate)

    existing_batch_path = output_root / "judge_batches.parquet"
    batch_rows: list[dict[str, Any]] = []
    if existing_batch_path.exists() and not force:
        batch_rows = pd.read_parquet(existing_batch_path).to_dict(orient="records")
    jobs: list[tuple[str, str, list[Mapping[str, Any]]]] = []
    for (arm, domain), rows in sorted(pending_by_group.items()):
        for batch in _iter_batches(
            sorted(rows, key=lambda row: str(row["pair_id"])),
            judge_config.batch_size,
        ):
            jobs.append((arm, domain, batch))

    def checkpoint() -> None:
        rows = []
        candidate_by_id = {str(row["pair_id"]): row for row in candidates.to_dict(orient="records")}
        for pair_id, judgment in judgment_by_id.items():
            rows.append(
                {
                    **candidate_by_id[pair_id],
                    **judgment,
                }
            )
        writer.write_indicator("pair_judgments", pd.DataFrame(rows))
        writer.write_indicator("judge_batches", pd.DataFrame(batch_rows))

    if jobs:
        with ThreadPoolExecutor(max_workers=min(judge_config.workers, len(jobs))) as executor:
            futures = {
                executor.submit(
                    _judge_batch,
                    batch,
                    domain=domain,
                    client=client,
                ): (arm, domain, batch)
                for arm, domain, batch in jobs
            }
            for future in as_completed(futures):
                arm, domain, batch = futures[future]
                try:
                    parsed, batch_row = future.result()
                except Exception as exc:  # noqa: BLE001
                    parsed = [
                        {
                            "pair_id": row["pair_id"],
                            "verdict": "",
                            "score_a": np.nan,
                            "score_b": np.nan,
                            "score_c": np.nan,
                            "score_d": np.nan,
                            "score_e": np.nan,
                            "contradiction": False,
                            "rationale": "",
                            "status": "failed",
                            "attempts": judge_config.attempts,
                            "batch_id": "",
                            "judge_model": judge_config.model,
                            "judge_prompt_version": JUDGE_PROMPT_VERSION,
                            "judge_system_prompt_version": JUDGE_SYSTEM_PROMPT_VERSION,
                            "input_protocol": INPUT_PROTOCOL,
                            "llm_audit_json": "{}",
                            "llm_attempt_audits_json": "[]",
                            "error": f"{type(exc).__name__}: {exc}",
                            "judged_at": datetime.now(UTC).isoformat(),
                        }
                        for row in batch
                    ]
                    batch_row = {
                        "batch_id": "",
                        "domain": domain,
                        "pair_ids_json": _json([row["pair_id"] for row in batch]),
                        "status": "failed",
                        "attempts": judge_config.attempts,
                        "judge_model": judge_config.model,
                        "judge_executor": judge_config.executable,
                        "judge_reasoning_effort": (judge_config.reasoning_effort),
                        "input_protocol": INPUT_PROTOCOL,
                        "llm_audit_json": "{}",
                        "llm_attempt_audits_json": "[]",
                        "raw_response": "",
                        "error": f"{type(exc).__name__}: {exc}",
                        "judged_at": datetime.now(UTC).isoformat(),
                    }
                batch_row["arm"] = arm
                batch_rows.append(batch_row)
                for judgment in parsed:
                    judgment_by_id[str(judgment["pair_id"])] = judgment
                checkpoint()

    candidate_by_id = {str(row["pair_id"]): row for row in candidates.to_dict(orient="records")}
    judgment_rows = [{**candidate_by_id[pair_id], **judgment} for pair_id, judgment in sorted(judgment_by_id.items())]
    judgments = pd.DataFrame(judgment_rows)
    writer.write_indicator("pair_judgments", judgments)
    writer.write_indicator("judge_batches", pd.DataFrame(batch_rows))

    scorecard_rows: list[dict[str, Any]] = []
    matched_rows: list[dict[str, Any]] = []
    unmatched_rows: list[dict[str, Any]] = []
    for report in reports.to_dict(orient="records"):
        arm = str(report["arm"])
        hard_gate_errors = list(hard_gate_by_arm.get(arm, []))
        if arm not in arm_items:
            scorecard_rows.append(
                {
                    "arm": arm,
                    "status": "invalid",
                    "hard_gate_pass": False,
                    "hard_gate_errors_json": _json(hard_gate_errors),
                    "s_data": 0.0,
                    "s_logic": 0.0,
                    "s_conflict": 0.0,
                    "s_total": 0.0,
                    "loss": 1.0,
                    "calibration_status": CALIBRATION_STATUS,
                }
            )
            continue
        arm_candidates = candidates.loc[candidates["arm"].eq(arm)]
        arm_judgments = judgments.loc[judgments["arm"].eq(arm)]
        if len(arm_judgments) != len(arm_candidates) or not arm_judgments["status"].eq("valid").all():
            hard_gate_errors.append("semantic_judge_incomplete")
        domain_scores: dict[str, dict[str, float]] = {}
        for domain in ("evidence", "edge", "chain", "condition", "conflict"):
            score, matched, unmatched = _match_domain(
                arm=arm,
                domain=domain,
                target_items=target_items[domain],
                answer_items=arm_items[arm][domain],
                candidates=arm_candidates.loc[arm_candidates["domain"].eq(domain)],
                judgments=arm_judgments.loc[arm_judgments["domain"].eq(domain)],
                blocked_answer_ids=(blocked_evidence_by_arm.get(arm, set()) if domain == "evidence" else set()),
            )
            domain_scores[domain] = score
            matched_rows.extend(matched)
            unmatched_rows.extend(unmatched)
        s_data = domain_scores["evidence"]["score"]
        s_edge = domain_scores["edge"]["score"]
        s_chain = domain_scores["chain"]["score"]
        s_condition = domain_scores["condition"]["score"]
        s_logic = 0.50 * s_edge + 0.30 * s_chain + 0.20 * s_condition
        conflict = domain_scores["conflict"]
        s_conflict = conflict["score"]
        s_total = 0.30 * s_logic + 0.50 * s_conflict + 0.20 * s_data
        hard_gate_pass = not hard_gate_errors
        arm_grounding = groundedness.loc[groundedness["arm"].eq(arm)]
        required_grounding = arm_grounding.loc[
            arm_grounding["citation_required"].eq(True)  # noqa: E712
        ]
        grounded_required = required_grounding.loc[required_grounding["status"].eq("grounded")]
        grounded_rate = len(grounded_required) / len(required_grounding) if len(required_grounding) else 1.0
        scorecard_rows.append(
            {
                "arm": arm,
                "status": "valid" if hard_gate_pass else "invalid",
                "hard_gate_pass": hard_gate_pass,
                "hard_gate_errors_json": _json(hard_gate_errors),
                "s_data": s_data if hard_gate_pass else 0.0,
                "s_data_precision": domain_scores["evidence"]["precision"],
                "s_data_recall": domain_scores["evidence"]["recall"],
                "s_edge": s_edge,
                "s_chain": s_chain,
                "s_condition": s_condition,
                "s_logic": s_logic if hard_gate_pass else 0.0,
                "s_conflict_forces": conflict["forces"],
                "s_conflict_constraint": conflict["constraint"],
                "s_conflict_dominance": conflict["dominance"],
                "s_conflict_reversal": conflict["reversal"],
                "s_conflict": s_conflict if hard_gate_pass else 0.0,
                "s_total": s_total if hard_gate_pass else 0.0,
                "loss": 1.0 - s_total if hard_gate_pass else 1.0,
                "target_evidence_count": len(target_items["evidence"]),
                "answer_evidence_count": len(arm_items[arm]["evidence"]),
                "citation_required_evidence_count": len(required_grounding),
                "citation_grounded_evidence_count": len(grounded_required),
                "citation_unsupported_evidence_count": int(required_grounding["status"].eq("unsupported").sum()),
                "citation_grounded_rate": grounded_rate,
                "target_edge_count": len(target_items["edge"]),
                "answer_edge_count": len(arm_items[arm]["edge"]),
                "target_chain_count": len(target_items["chain"]),
                "answer_chain_count": len(arm_items[arm]["chain"]),
                "target_condition_count": len(target_items["condition"]),
                "answer_condition_count": len(arm_items[arm]["condition"]),
                "target_conflict_count": len(target_items["conflict"]),
                "answer_conflict_count": len(arm_items[arm]["conflict"]),
                "calibration_status": CALIBRATION_STATUS,
                "evaluator_version": EVALUATOR_VERSION,
                "judge_model": judge_config.model,
                "retrieval_snapshot": manifest_row["retrieval_snapshot"],
                "evaluated_at": datetime.now(UTC).isoformat(),
            }
        )

    scorecards = pd.DataFrame(scorecard_rows)
    matched = pd.DataFrame(matched_rows)
    unmatched = pd.DataFrame(unmatched_rows)
    writer.write_indicator("matched_pairs", matched)
    writer.write_indicator("unmatched_items", unmatched)
    writer.write_indicator("scorecards", scorecards)
    audit = pd.DataFrame(
        [
            {
                "audit_type": "calibration",
                "severity": "warning",
                "message": (
                    "目标FeaturePack与pair judge尚未经过100份人工gold校准；当前得分仅为同一协议下的machine proxy。"
                ),
            },
            {
                "audit_type": "candidate_similarity",
                "severity": "info",
                "message": "char-TFIDF只用于候选召回，不进入pair score或总分。",
            },
            {
                "audit_type": "groundedness",
                "severity": "info",
                "message": (
                    "数值、日期和方向性EvidenceItem必须在source span前后40 token"
                    "命中generation manifest允许的chunk引用；否则其pair得分为0。"
                ),
            },
        ]
    )
    writer.write_indicator("evaluation_audit", audit)
    code_hash = hashlib.sha256(
        Path(__file__).read_bytes() + PROMPT_PATH.read_bytes() + SYSTEM_PROMPT_PATH.read_bytes()
    ).hexdigest()
    meta_path = writer.finalize(
        version=EVALUATOR_VERSION,
        code_hash=code_hash,
        extra={
            "target_document_id": target_document_id,
            "arms": len(reports),
            "candidate_pairs": len(candidates),
            "valid_judgments": int(judgments["status"].eq("valid").sum()),
            "calibration_status": CALIBRATION_STATUS,
        },
    )
    navigation = (
        "> 导航: "
        "[[cache/panyue_agent_market_research_training_r1_answer_features_segmented_stdin_v1/meta|"
        "← 同协议FeaturePack]] · "
        "[[cache/panyue_agent_market_research_training_r1_keyword_baseline/meta|"
        "PIT检索包]] · "
        "[[cache/panyue_agent_market_research_training_r1_target_features_segmented_stdin_v1/meta|"
        "同协议目标FeaturePack]]\n\n"
    )
    meta_path.write_text(
        navigation + meta_path.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return {
        "output_root": output_root,
        "target_document_id": target_document_id,
        "candidate_pairs": len(candidates),
        "valid_judgments": int(judgments["status"].eq("valid").sum()),
        "failed_judgments": int(judgments["status"].eq("failed").sum()),
        "scorecards": scorecards.to_dict(orient="records"),
    }
