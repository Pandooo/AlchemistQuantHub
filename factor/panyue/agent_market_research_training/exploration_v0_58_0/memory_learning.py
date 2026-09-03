#!/usr/bin/env python3
"""把冻结训练样本的结构误差编译为可审计 L1 memory 候选。"""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime.cache_dir import resolve as resolve_cache_dir

try:
    from .codex_text_runtime import (
        CODEX_TEXT_INPUT_PROTOCOL,
        DEFAULT_TRAINING_LLM_EXECUTOR,
        DEFAULT_TRAINING_LLM_MODEL,
        DEFAULT_TRAINING_LLM_REASONING_EFFORT,
        invoke_codex_text,
    )
except ImportError:  # 允许从 exploration/ 目录直接执行 CLI。
    from codex_text_runtime import (
        CODEX_TEXT_INPUT_PROTOCOL,
        DEFAULT_TRAINING_LLM_EXECUTOR,
        DEFAULT_TRAINING_LLM_MODEL,
        DEFAULT_TRAINING_LLM_REASONING_EFFORT,
        invoke_codex_text,
    )

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
SYSTEM_PROMPT_PATH = PROMPT_DIR / "training_memory_candidates.system.v1.txt"
PROMPT_PATH = PROMPT_DIR / "training_memory_candidates.v1.txt"
MEMORY_LEARNER_VERSION = "training_memory_learner.codex.v1"
MEMORY_SCHEMA_VERSION = "training_memory.v1"
MEMORY_CANDIDATE_SCHEMA_VERSION = "training_memory_candidates.v1"
MEMORY_PROMPT_VERSION = "training_memory_candidates.v1"
MEMORY_SYSTEM_PROMPT_VERSION = "training_memory_candidates.system.v1"
DEFAULT_ERROR_ARM = "keyword_context_no_memory"
LOW_FIDELITY_THRESHOLD = 0.60
ERROR_CAP_PER_DOMAIN_TYPE = 8
INITIAL_HALF_LIFE_DAYS = 180
MIN_MEMORY_CANDIDATES = 3
MAX_MEMORY_CANDIDATES = 8

DEFAULT_EVALUATION_ROOT = resolve_cache_dir(
    "panyue",
    "agent",
    "market_research_training_r1_train_2021_codex_sol_xhigh_semantic_evaluation_v2",
)
DEFAULT_OUTPUT_ROOT = resolve_cache_dir(
    "panyue",
    "agent",
    "market_research_training_r1_train_2021_codex_sol_xhigh_l1_memory_v1",
)

ERROR_CARD_COLUMNS = [
    "error_id",
    "arm",
    "domain",
    "error_type",
    "side",
    "target_id",
    "answer_id",
    "severity",
    "pair_score",
    "component_scores_json",
    "target_payload_json",
    "answer_payload_json",
    "diagnostic",
]

MEMORY_COLUMNS = [
    "memory_id",
    "schema_version",
    "statement",
    "trigger_pattern",
    "recommended_action",
    "anti_pattern",
    "evidence_refs_json",
    "error_domains_json",
    "provenance_scope",
    "lifecycle_state",
    "created_at",
    "last_validated_at",
    "half_life_days",
    "activation_score",
    "success_count",
    "failure_count",
    "validation_folds_json",
    "conflicts_with_json",
    "validation_injection_eligible",
    "llm_executor",
    "llm_model",
    "llm_reasoning_effort",
    "llm_input_protocol",
    "prompt_version",
    "system_prompt_version",
    "llm_audit_json",
]

DROP_PAYLOAD_KEYS = frozenset(
    {
        "source_span_ids",
        "source_span_id",
        "source_span_index",
        "evidence_refs",
        "causal_chain_refs",
        "conflict_refs",
        "transmission_path",
        "provenance",
        "source",
    }
)


@dataclass(frozen=True)
class MemoryLearnerConfig:
    executable: str = DEFAULT_TRAINING_LLM_EXECUTOR
    model: str = DEFAULT_TRAINING_LLM_MODEL
    reasoning_effort: str = DEFAULT_TRAINING_LLM_REASONING_EFFORT
    timeout_seconds: int = 600
    attempts: int = 2


class MemoryLearnerClient:
    def __init__(self, config: MemoryLearnerConfig) -> None:
        self.config = config

    def invoke(self, prompt: str) -> tuple[str, dict[str, Any]]:
        result = invoke_codex_text(
            prompt,
            executable=self.config.executable,
            model=self.config.model,
            reasoning_effort=self.config.reasoning_effort,
            timeout_seconds=self.config.timeout_seconds,
        )
        return result.text, result.audit


def _json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _compact_payload(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _compact_payload(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
            if str(key) not in DROP_PAYLOAD_KEYS and not str(key).endswith("_span_ids")
        }
    if isinstance(value, list):
        return [_compact_payload(item) for item in value[:12]]
    if isinstance(value, str):
        return value[:600]
    return value


def _parse_payload(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        parsed = dict(value)
    else:
        try:
            parsed = json.loads(str(value))
        except (TypeError, json.JSONDecodeError):
            parsed = {"text": str(value)}
    compact = _compact_payload(parsed)
    return compact if isinstance(compact, dict) else {"value": compact}


def _error_id(payload: Mapping[str, Any]) -> str:
    stable = {key: value for key, value in payload.items() if key not in {"error_id", "severity", "diagnostic"}}
    return "error_" + _sha256_text(_json(stable))[:24]


def _payload_maps(
    candidates: pd.DataFrame,
) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]:
    target_map: dict[tuple[str, str], dict[str, Any]] = {}
    answer_map: dict[tuple[str, str], dict[str, Any]] = {}
    for row in candidates.to_dict(orient="records"):
        domain = str(row["domain"])
        target_map.setdefault(
            (domain, str(row["target_id"])),
            _parse_payload(row["target_payload_json"]),
        )
        answer_map.setdefault(
            (domain, str(row["answer_id"])),
            _parse_payload(row["answer_payload_json"]),
        )
    return target_map, answer_map


def _card(
    *,
    arm: str,
    domain: str,
    error_type: str,
    side: str,
    target_id: str = "",
    answer_id: str = "",
    severity: float,
    pair_score: float | None = None,
    component_scores: Mapping[str, Any] | None = None,
    target_payload: Mapping[str, Any] | None = None,
    answer_payload: Mapping[str, Any] | None = None,
    diagnostic: str,
) -> dict[str, Any]:
    row = {
        "arm": arm,
        "domain": domain,
        "error_type": error_type,
        "side": side,
        "target_id": target_id,
        "answer_id": answer_id,
        "severity": round(float(severity), 8),
        "pair_score": (round(float(pair_score), 8) if pair_score is not None else None),
        "component_scores_json": _json(component_scores or {}),
        "target_payload_json": _json(target_payload or {}),
        "answer_payload_json": _json(answer_payload or {}),
        "diagnostic": diagnostic,
    }
    row["error_id"] = _error_id(row)
    return row


def compile_error_cards(
    evaluation_root: Path,
    *,
    arm: str = DEFAULT_ERROR_ARM,
    low_fidelity_threshold: float = LOW_FIDELITY_THRESHOLD,
    cap_per_domain_type: int = ERROR_CAP_PER_DOMAIN_TYPE,
) -> pd.DataFrame:
    if not 0 < low_fidelity_threshold <= 1:
        raise ValueError("low_fidelity_threshold 必须位于 (0, 1]")
    if cap_per_domain_type <= 0:
        raise ValueError("cap_per_domain_type 必须 > 0")

    candidates = pd.read_parquet(evaluation_root / "evaluation_candidates.parquet")
    matched = pd.read_parquet(evaluation_root / "matched_pairs.parquet")
    unmatched = pd.read_parquet(evaluation_root / "unmatched_items.parquet")
    groundedness = pd.read_parquet(evaluation_root / "groundedness_audit.parquet")
    scorecards = pd.read_parquet(evaluation_root / "scorecards.parquet")
    scorecard = scorecards.loc[scorecards["arm"].astype(str).eq(arm)]
    if len(scorecard) != 1 or not bool(scorecard.iloc[0]["hard_gate_pass"]):
        raise RuntimeError(f"{arm} ScoreCard 未唯一通过 hard gate")

    candidates = candidates.loc[candidates["arm"].astype(str).eq(arm)]
    matched = matched.loc[matched["arm"].astype(str).eq(arm)]
    unmatched = unmatched.loc[unmatched["arm"].astype(str).eq(arm)]
    groundedness = groundedness.loc[groundedness["arm"].astype(str).eq(arm)]
    if candidates.empty:
        raise ValueError(f"{arm} 没有 evaluation candidates")
    target_map, answer_map = _payload_maps(candidates)

    rows: list[dict[str, Any]] = []
    for item in unmatched.to_dict(orient="records"):
        domain = str(item["domain"])
        side = str(item["side"])
        item_id = str(item["item_id"])
        if side == "target":
            rows.append(
                _card(
                    arm=arm,
                    domain=domain,
                    error_type="missing_target",
                    side=side,
                    target_id=item_id,
                    severity=1.0,
                    target_payload=target_map.get((domain, item_id), {}),
                    diagnostic="目标结构项未被答案覆盖",
                )
            )
        elif side == "answer":
            rows.append(
                _card(
                    arm=arm,
                    domain=domain,
                    error_type="extra_answer",
                    side=side,
                    answer_id=item_id,
                    severity=0.60,
                    answer_payload=answer_map.get((domain, item_id), {}),
                    diagnostic="答案结构项没有可匹配目标，存在冗余或偏题",
                )
            )
        else:
            raise ValueError(f"未知 unmatched side: {side}")

    component_columns = [
        "component_a",
        "component_b",
        "component_c",
        "component_d",
        "component_e",
    ]
    for item in matched.to_dict(orient="records"):
        pair_score = float(item["pair_score"])
        if pair_score >= low_fidelity_threshold:
            continue
        domain = str(item["domain"])
        target_id = str(item["target_id"])
        answer_id = str(item["answer_id"])
        rows.append(
            _card(
                arm=arm,
                domain=domain,
                error_type="low_fidelity",
                side="matched_pair",
                target_id=target_id,
                answer_id=answer_id,
                severity=1.0 - pair_score,
                pair_score=pair_score,
                component_scores={key.removeprefix("component_"): item.get(key) for key in component_columns},
                target_payload=target_map.get((domain, target_id), {}),
                answer_payload=answer_map.get((domain, answer_id), {}),
                diagnostic="答案命中相近结构项，但语义或关系保真不足",
            )
        )

    for item in groundedness.to_dict(orient="records"):
        if not bool(item.get("pair_score_blocked")):
            continue
        answer_id = str(item["evidence_id"])
        rows.append(
            _card(
                arm=arm,
                domain="evidence",
                error_type="ungrounded_evidence",
                side="answer",
                answer_id=answer_id,
                severity=1.0,
                answer_payload=answer_map.get(("evidence", answer_id), {}),
                diagnostic=("数字、日期或方向性证据缺少允许的检索chunk引用，配对被封锁"),
            )
        )

    cards = pd.DataFrame(rows, columns=ERROR_CARD_COLUMNS)
    if cards.empty:
        raise ValueError("没有可用于训练的ErrorCard")
    cards = cards.drop_duplicates("error_id")
    cards = cards.sort_values(
        ["domain", "error_type", "severity", "error_id"],
        ascending=[True, True, False, True],
        kind="mergesort",
    )
    cards = cards.groupby(["domain", "error_type"], sort=True, group_keys=False).head(cap_per_domain_type)
    return cards.sort_values(
        ["severity", "domain", "error_type", "error_id"],
        ascending=[False, True, True, True],
        kind="mergesort",
    ).reset_index(drop=True)


def _scorecard_projection(evaluation_root: Path, *, arm: str) -> dict[str, Any]:
    scorecards = pd.read_parquet(evaluation_root / "scorecards.parquet")
    row = scorecards.loc[scorecards["arm"].astype(str).eq(arm)]
    if len(row) != 1:
        raise ValueError(f"{arm} ScoreCard 必须唯一")
    fields = [
        "s_data",
        "s_logic",
        "s_edge",
        "s_chain",
        "s_condition",
        "s_conflict",
        "s_total",
        "loss",
        "citation_grounded_rate",
    ]
    return {field: float(row.iloc[0][field]) for field in fields}


def render_memory_prompt(
    *,
    error_cards: pd.DataFrame,
    scorecard: Mapping[str, Any],
    previous_output: str = "",
    errors: Sequence[str] | None = None,
) -> str:
    card_fields = [
        "error_id",
        "domain",
        "error_type",
        "side",
        "severity",
        "pair_score",
        "component_scores_json",
        "target_payload_json",
        "answer_payload_json",
        "diagnostic",
    ]
    payload = {
        "scorecard": dict(scorecard),
        "error_cards": error_cards[card_fields].to_dict(orient="records"),
    }
    parts = [
        SYSTEM_PROMPT_PATH.read_text(encoding="utf-8"),
        PROMPT_PATH.read_text(encoding="utf-8"),
        "# 冻结训练输入",
        _json(payload),
    ]
    if errors:
        parts.extend(
            [
                "# 上次输出",
                previous_output,
                "# 确定性校验错误",
                "\n".join(f"- {error}" for error in errors),
                "# 修复要求",
                "只修复上述错误，仍返回完整的3–8条候选。",
            ]
        )
    return "\n\n".join(parts)


def parse_memory_candidates(model_text: str) -> list[dict[str, Any]]:
    match = re.search(
        r"<memory_candidates>\s*(.*?)\s*</memory_candidates>",
        model_text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if not match:
        raise ValueError("模型结果缺少 <memory_candidates> 包裹")
    try:
        payload = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        raise ValueError(f"memory candidates JSON非法: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("memory candidates 外层必须是object")
    if payload.get("schema_version") != MEMORY_CANDIDATE_SCHEMA_VERSION:
        raise ValueError("memory candidates schema_version不匹配")
    candidates = payload.get("candidates")
    if not isinstance(candidates, list):
        raise ValueError("memory candidates.candidates必须是array")
    return [dict(item) if isinstance(item, Mapping) else {} for item in candidates]


def validate_memory_candidates(
    candidates: Sequence[Mapping[str, Any]],
    *,
    error_cards: pd.DataFrame,
) -> list[str]:
    errors: list[str] = []
    if not MIN_MEMORY_CANDIDATES <= len(candidates) <= MAX_MEMORY_CANDIDATES:
        errors.append(f"候选数量必须为{MIN_MEMORY_CANDIDATES}–{MAX_MEMORY_CANDIDATES}")
    known_ids = set(error_cards["error_id"].astype(str))
    domain_by_error = dict(
        zip(
            error_cards["error_id"].astype(str),
            error_cards["domain"].astype(str),
            strict=True,
        )
    )
    required_keys = {
        "statement",
        "trigger_pattern",
        "recommended_action",
        "anti_pattern",
        "evidence_refs",
    }
    covered_domains: set[str] = set()
    normalized_statements: list[str] = []
    for index, candidate in enumerate(candidates):
        prefix = f"candidate[{index}]"
        missing = sorted(required_keys - set(candidate))
        extra = sorted(set(candidate) - required_keys)
        if missing:
            errors.append(f"{prefix}缺字段: {missing}")
        if extra:
            errors.append(f"{prefix}多余字段: {extra}")
        semantic_parts: list[str] = []
        for key in (
            "statement",
            "trigger_pattern",
            "recommended_action",
            "anti_pattern",
        ):
            value = candidate.get(key)
            if not isinstance(value, str) or not 8 <= len(value.strip()) <= 260:
                errors.append(f"{prefix}.{key}必须是8–260字的非空字符串")
                continue
            value = value.strip()
            semantic_parts.append(value)
            if re.search(r"\d", value):
                errors.append(f"{prefix}.{key}不得包含样本专有数字")
            if "mac:" in value.lower() or "document_id" in value.lower():
                errors.append(f"{prefix}.{key}不得包含样本标识")
        refs = candidate.get("evidence_refs")
        if not isinstance(refs, list) or not refs:
            errors.append(f"{prefix}.evidence_refs必须是非空array")
        else:
            normalized_refs = [str(ref) for ref in refs]
            if len(normalized_refs) != len(set(normalized_refs)):
                errors.append(f"{prefix}.evidence_refs不得重复")
            unknown = sorted(set(normalized_refs) - known_ids)
            if unknown:
                errors.append(f"{prefix}.evidence_refs包含未知ID: {unknown}")
            covered_domains.update(domain_by_error[ref] for ref in normalized_refs if ref in domain_by_error)
        if semantic_parts:
            normalized_statements.append(re.sub(r"\s+", "", "|".join(semantic_parts)))
    expected_domains = set(error_cards["domain"].astype(str))
    missing_domains = sorted(expected_domains - covered_domains)
    if missing_domains:
        errors.append(f"候选集合未覆盖ErrorCard domain: {missing_domains}")
    for index, left in enumerate(normalized_statements):
        for right in normalized_statements[index + 1 :]:
            if SequenceMatcher(None, left, right).ratio() >= 0.86:
                errors.append("候选经验语义高度重复，必须合并")
                break
    return sorted(set(errors))


def _memory_rows(
    candidates: Sequence[Mapping[str, Any]],
    *,
    error_cards: pd.DataFrame,
    config: MemoryLearnerConfig,
    llm_audit: Mapping[str, Any],
    created_at: str,
) -> pd.DataFrame:
    severity_by_error = dict(
        zip(
            error_cards["error_id"].astype(str),
            error_cards["severity"].astype(float),
            strict=True,
        )
    )
    domain_by_error = dict(
        zip(
            error_cards["error_id"].astype(str),
            error_cards["domain"].astype(str),
            strict=True,
        )
    )
    rows: list[dict[str, Any]] = []
    for candidate in candidates:
        refs = sorted(set(str(ref) for ref in candidate["evidence_refs"]))
        semantics = {
            key: str(candidate[key]).strip()
            for key in (
                "statement",
                "trigger_pattern",
                "recommended_action",
                "anti_pattern",
            )
        }
        memory_id = "memory_" + _sha256_text(_json(semantics))[:24]
        mean_severity = sum(severity_by_error[ref] for ref in refs) / len(refs)
        evidence_quality = min(1.0, math.log2(1.0 + len(refs)) / 3.0)
        activation = min(
            1.0,
            0.60 * mean_severity + 0.40 * evidence_quality,
        )
        rows.append(
            {
                "memory_id": memory_id,
                "schema_version": MEMORY_SCHEMA_VERSION,
                **semantics,
                "evidence_refs_json": _json(refs),
                "error_domains_json": _json(sorted({domain_by_error[ref] for ref in refs})),
                "provenance_scope": "training",
                "lifecycle_state": "L1",
                "created_at": created_at,
                "last_validated_at": "",
                "half_life_days": INITIAL_HALF_LIFE_DAYS,
                "activation_score": round(activation, 8),
                "success_count": 0,
                "failure_count": 0,
                "validation_folds_json": "[]",
                "conflicts_with_json": "[]",
                "validation_injection_eligible": True,
                "llm_executor": config.executable,
                "llm_model": config.model,
                "llm_reasoning_effort": config.reasoning_effort,
                "llm_input_protocol": CODEX_TEXT_INPUT_PROTOCOL,
                "prompt_version": MEMORY_PROMPT_VERSION,
                "system_prompt_version": MEMORY_SYSTEM_PROMPT_VERSION,
                "llm_audit_json": _json(llm_audit),
            }
        )
    frame = pd.DataFrame(rows, columns=MEMORY_COLUMNS)
    if frame["memory_id"].duplicated().any():
        raise ValueError("memory语义重复导致稳定memory_id冲突")
    return frame.sort_values(
        ["activation_score", "memory_id"],
        ascending=[False, True],
        kind="mergesort",
    ).reset_index(drop=True)


def _snapshot_hash(memories: pd.DataFrame) -> str:
    stable_columns = [
        "memory_id",
        "schema_version",
        "statement",
        "trigger_pattern",
        "recommended_action",
        "anti_pattern",
        "evidence_refs_json",
        "error_domains_json",
        "provenance_scope",
        "lifecycle_state",
        "half_life_days",
        "activation_score",
        "success_count",
        "failure_count",
        "validation_folds_json",
        "conflicts_with_json",
        "validation_injection_eligible",
        "llm_executor",
        "llm_model",
        "llm_reasoning_effort",
        "llm_input_protocol",
        "prompt_version",
        "system_prompt_version",
    ]
    return _sha256_text(_json(memories[stable_columns].to_dict(orient="records")))


def learn_l1_memories(
    *,
    evaluation_root: Path = DEFAULT_EVALUATION_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    config: MemoryLearnerConfig | None = None,
    client: MemoryLearnerClient | None = None,
    arm: str = DEFAULT_ERROR_ARM,
    force: bool = False,
) -> dict[str, Any]:
    config = config or MemoryLearnerConfig()
    client = client or MemoryLearnerClient(config)
    error_cards = compile_error_cards(evaluation_root, arm=arm)
    scorecard = _scorecard_projection(evaluation_root, arm=arm)
    base_prompt = render_memory_prompt(
        error_cards=error_cards,
        scorecard=scorecard,
    )
    source_files = [
        "scorecards.parquet",
        "matched_pairs.parquet",
        "unmatched_items.parquet",
        "groundedness_audit.parquet",
        "evaluation_candidates.parquet",
    ]
    source_hashes = {name: _file_sha256(evaluation_root / name) for name in source_files}
    input_hash = _sha256_text(
        base_prompt
        + _json(source_hashes)
        + f"|{config.executable}|{config.model}|{config.reasoning_effort}|"
        + CODEX_TEXT_INPUT_PROTOCOL
    )
    existing_manifest_path = output_root / "memory_snapshot_manifest.parquet"
    if existing_manifest_path.exists() and not force:
        existing_manifest = pd.read_parquet(existing_manifest_path)
        existing_memories = pd.read_parquet(output_root / "training_memories.parquet")
        if (
            len(existing_manifest) == 1
            and str(existing_manifest.iloc[0]["input_hash"]) == input_hash
            and str(existing_manifest.iloc[0]["status"]) == "valid"
        ):
            return {
                "output_root": output_root,
                "status": "valid",
                "reused": True,
                "error_cards": len(error_cards),
                "memories": len(existing_memories),
                "snapshot_hash": existing_manifest.iloc[0]["snapshot_hash"],
            }

    raw_response = ""
    validation_errors: list[str] = []
    candidates: list[dict[str, Any]] = []
    attempt_audits: list[dict[str, Any]] = []
    attempts = 0
    for attempt in range(1, config.attempts + 1):
        attempts = attempt
        prompt = render_memory_prompt(
            error_cards=error_cards,
            scorecard=scorecard,
            previous_output=raw_response,
            errors=validation_errors if attempt > 1 else None,
        )
        try:
            invocation = client.invoke(prompt)
            if isinstance(invocation, tuple):
                raw_response, invocation_audit = invocation
            elif not isinstance(client, MemoryLearnerClient):
                raw_response = invocation
                invocation_audit = {
                    "audit_source": "injected_test_double",
                    "context_contaminated": False,
                    "tool_item_types": [],
                }
            else:
                raise RuntimeError("Codex MemoryLearner没有返回调用审计")
            attempt_audits.append(invocation_audit)
            candidates = parse_memory_candidates(raw_response)
            validation_errors = validate_memory_candidates(
                candidates,
                error_cards=error_cards,
            )
        except (
            OSError,
            RuntimeError,
            subprocess.TimeoutExpired,
            ValueError,
        ) as exc:
            validation_errors = [f"{type(exc).__name__}: {exc}"]
            candidates = []
        if not validation_errors and candidates:
            break

    valid = bool(candidates) and not validation_errors
    created_at = datetime.now(UTC).isoformat()
    if valid:
        memories = _memory_rows(
            candidates,
            error_cards=error_cards,
            config=config,
            llm_audit=attempt_audits[-1],
            created_at=created_at,
        )
        snapshot_hash = _snapshot_hash(memories)
    else:
        memories = pd.DataFrame(columns=MEMORY_COLUMNS)
        snapshot_hash = ""

    run_row = {
        "learner_version": MEMORY_LEARNER_VERSION,
        "status": "valid" if valid else "failed",
        "attempts": attempts,
        "input_hash": input_hash,
        "source_hashes_json": _json(source_hashes),
        "raw_response": raw_response,
        "error": "" if valid else " | ".join(validation_errors),
        "llm_executor": config.executable,
        "llm_model": config.model,
        "llm_reasoning_effort": config.reasoning_effort,
        "llm_input_protocol": CODEX_TEXT_INPUT_PROTOCOL,
        "llm_audit_json": _json(attempt_audits[-1] if attempt_audits else {}),
        "llm_attempt_audits_json": _json(attempt_audits),
        "created_at": created_at,
    }
    manifest = pd.DataFrame(
        [
            {
                "snapshot_hash": snapshot_hash,
                "status": "valid" if valid else "failed",
                "input_hash": input_hash,
                "source_evaluation_root": str(evaluation_root),
                "source_arm": arm,
                "memory_count": len(memories),
                "lifecycle_state": "L1",
                "injection_mode": "l1_validation_candidate",
                "production_cold_start_eligible": False,
                "llm_executor": config.executable,
                "llm_model": config.model,
                "llm_reasoning_effort": config.reasoning_effort,
                "llm_input_protocol": CODEX_TEXT_INPUT_PROTOCOL,
                "learner_version": MEMORY_LEARNER_VERSION,
                "created_at": created_at,
            }
        ]
    )

    writer = CacheWriter(
        "panyue",
        "agent",
        "market_research_training_r1_train_2021_l1_memory_v1",
        root=output_root,
    )
    writer.write_indicator("memory_error_cards", error_cards)
    writer.write_indicator("training_memories", memories)
    writer.write_indicator("memory_snapshot_manifest", manifest)
    writer.write_indicator("memory_run", pd.DataFrame([run_row]))
    code_hash = hashlib.sha256(
        Path(__file__).read_bytes() + SYSTEM_PROMPT_PATH.read_bytes() + PROMPT_PATH.read_bytes()
    ).hexdigest()
    meta_path = writer.finalize(
        version=MEMORY_LEARNER_VERSION,
        code_hash=code_hash,
        extra={
            "source_arm": arm,
            "error_cards": len(error_cards),
            "memories": len(memories),
            "snapshot_hash": snapshot_hash,
            "status": "valid" if valid else "failed",
        },
    )
    navigation = (
        "> 导航: "
        "[[cache/panyue_agent_market_research_training_r1_train_2021_"
        "codex_sol_xhigh_semantic_evaluation_v2/meta|← 2021结构评价]] · "
        "[[cache/panyue_agent_market_research_training_r1_validation_"
        "2023_codex_sol_xhigh_generation/meta|2023冻结消融 →]]\n\n"
    )
    meta_text = meta_path.read_text(encoding="utf-8")
    if not meta_text.startswith("> 导航:"):
        meta_path.write_text(navigation + meta_text, encoding="utf-8")

    return {
        "output_root": output_root,
        "status": "valid" if valid else "failed",
        "reused": False,
        "error_cards": len(error_cards),
        "memories": len(memories),
        "snapshot_hash": snapshot_hash,
        "attempts": attempts,
        "error": "" if valid else " | ".join(validation_errors),
    }


__all__ = [
    "DEFAULT_ERROR_ARM",
    "DEFAULT_EVALUATION_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "ERROR_CAP_PER_DOMAIN_TYPE",
    "INITIAL_HALF_LIFE_DAYS",
    "LOW_FIDELITY_THRESHOLD",
    "MEMORY_CANDIDATE_SCHEMA_VERSION",
    "MEMORY_COLUMNS",
    "MEMORY_LEARNER_VERSION",
    "MemoryLearnerClient",
    "MemoryLearnerConfig",
    "compile_error_cards",
    "learn_l1_memories",
    "parse_memory_candidates",
    "render_memory_prompt",
    "validate_memory_candidates",
]
