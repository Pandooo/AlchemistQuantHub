#!/usr/bin/env python3
"""CP2 no-memory 两臂报告生成与引用硬门。"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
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

PROJECT_ROOT = Path(__file__).resolve().parents[4]
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "report_generation.no_memory.v2.txt"
DEFAULT_RETRIEVAL_ROOT = resolve_cache_dir("panyue", "agent", "market_research_training_r1_keyword_baseline")
DEFAULT_OUTPUT_ROOT = resolve_cache_dir("panyue", "agent", "market_research_training_r1_generation")
GENERATOR_VERSION = "report_generation.no_memory.codex.v2"
GENERATION_ARMS = ("control_no_context", "keyword_context_no_memory")
CHUNK_CITATION_RE = re.compile(r"\[((?:chunk_|chunk-)[A-Za-z0-9_-]+)\]")


@dataclass(frozen=True)
class GenerationConfig:
    executable: str = DEFAULT_TRAINING_LLM_EXECUTOR
    model: str = DEFAULT_TRAINING_LLM_MODEL
    reasoning_effort: str = DEFAULT_TRAINING_LLM_REASONING_EFFORT
    max_output_tokens: int = 8_192
    timeout_seconds: int = 600
    attempts: int = 2
    workers: int = 2


class BaselineGeneratorClient:
    def __init__(self, config: GenerationConfig, *, cwd: Path = PROJECT_ROOT) -> None:
        self.config = config
        self.cwd = cwd

    def invoke(self, attachment_text: str, *, repair: bool) -> tuple[str, dict[str, Any]]:
        query = "阅读下方已内联输入，严格按报告生成规范完成研究任务。不要调用工具，只返回一个 <generated_report>。"
        if repair:
            query = (
                "阅读下方已内联的相同任务、证据、上次输出和确定性错误。"
                "只修复错误，不要调用工具，仍只返回一个 <generated_report>。"
            )
        prompt = (
            "你是隔离运行的非交互金融研究报告生成器。禁止调用任何工具、命令、"
            "文件或网络；全部任务、PIT证据与约束都已内联在当前消息中。"
            f"\n\n{query}\n\n# 已内联的完整输入\n\n{attachment_text}"
        )
        result = invoke_codex_text(
            prompt,
            executable=self.config.executable,
            model=self.config.model,
            reasoning_effort=self.config.reasoning_effort,
            timeout_seconds=self.config.timeout_seconds,
        )
        return result.text, result.audit


def _extract_report(model_text: str) -> str:
    match = re.search(
        r"<generated_report>\s*(.*?)\s*</generated_report>",
        model_text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if not match:
        raise ValueError("模型结果缺少唯一 <generated_report> 包裹")
    report = match.group(1).strip()
    if len(report) < 200:
        raise ValueError(f"生成报告过短: {len(report)} chars")
    return report


def _render_attachment(
    *,
    arm: str,
    manifest: pd.Series,
    context: pd.DataFrame,
    phrases: pd.DataFrame,
    previous_output: str = "",
    errors: list[str] | None = None,
) -> str:
    parts = [
        "# 固定生成规范",
        PROMPT_PATH.read_text(encoding="utf-8"),
        "# 运行边界",
        json.dumps(
            {
                "generator_version": GENERATOR_VERSION,
                "arm": arm,
                "as_of": manifest["target_publish_ts"],
                "question": manifest["question"],
                "memory_snapshot": "none",
                "retrieval_snapshot": (
                    manifest["retrieval_snapshot"] if arm == "keyword_context_no_memory" else "none"
                ),
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
        "# 研究任务",
        str(manifest["question"]),
    ]
    if arm == "keyword_context_no_memory":
        parts.append("# PIT 可见检索证据")
        for row in context.sort_values("context_rank").to_dict(orient="records"):
            parts.append(
                "\n".join(
                    [
                        (f"[{row['chunk_id']}] publish_ts={row['publish_ts']} source={row['context_prefix']}"),
                        str(row["text"]),
                    ]
                )
            )
        parts.append("# PIT 可见专业短语（可选，不得强行使用）")
        if phrases.empty:
            parts.append("无")
        else:
            for row in phrases.to_dict(orient="records"):
                parts.append(
                    json.dumps(
                        {
                            "phrase": row["normalized_phrase"],
                            "type": row["phrase_type"],
                            "meaning": row["meaning_in_context"],
                            "use_when": row["use_when"],
                            "do_not_use_when": row["do_not_use_when"],
                            "available_after_ts": row["available_after_ts"],
                            "evidence_chunk_ids": json.loads(row["retrieval_chunk_ids_json"]),
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                )
    else:
        parts.extend(
            [
                "# 外部证据",
                "本 control arm 不提供历史检索证据或专业短语。不得伪造来源。",
            ]
        )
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


def _validate_report(report: str, *, arm: str, known_chunk_ids: set[str]) -> list[str]:
    citations = set(CHUNK_CITATION_RE.findall(report))
    errors: list[str] = []
    if arm == "keyword_context_no_memory" and not citations:
        errors.append("context arm 至少需要一个 [chunk_id] 引用")
    dangling = sorted(citations - known_chunk_ids)
    if dangling:
        errors.append(f"存在悬空 chunk 引用: {dangling}")
    if arm == "control_no_context" and citations:
        errors.append("control arm 不得引用未提供的 chunk")
    return errors


def _generate_one(
    *,
    arm: str,
    manifest: pd.Series,
    context: pd.DataFrame,
    phrases: pd.DataFrame,
    client: BaselineGeneratorClient,
) -> dict[str, Any]:
    known_chunk_ids = set(context["chunk_id"].astype(str))
    base_attachment = _render_attachment(
        arm=arm,
        manifest=manifest,
        context=context,
        phrases=phrases,
    )
    input_hash = hashlib.sha256(
        (
            base_attachment + f"\n{client.config.executable}|{client.config.model}|"
            f"{client.config.reasoning_effort}|{CODEX_TEXT_INPUT_PROTOCOL}"
        ).encode("utf-8")
    ).hexdigest()
    raw_response = ""
    report = ""
    errors: list[str] = []
    attempt_audits: list[dict[str, Any]] = []
    attempts = 0
    for attempt in range(1, client.config.attempts + 1):
        attempts = attempt
        attachment = (
            base_attachment
            if attempt == 1
            else _render_attachment(
                arm=arm,
                manifest=manifest,
                context=context,
                phrases=phrases,
                previous_output=raw_response,
                errors=errors,
            )
        )
        try:
            invocation = client.invoke(attachment, repair=attempt > 1)
            if isinstance(invocation, tuple):
                raw_response, invocation_audit = invocation
            elif not isinstance(client, BaselineGeneratorClient):
                raw_response = invocation
                invocation_audit = {
                    "audit_source": "injected_test_double",
                    "context_contaminated": False,
                    "tool_item_types": [],
                }
            else:
                raise RuntimeError("Codex生成器没有返回调用审计")
            attempt_audits.append(invocation_audit)
            report = _extract_report(raw_response)
            errors = _validate_report(
                report,
                arm=arm,
                known_chunk_ids=known_chunk_ids,
            )
        except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as exc:
            errors = [f"{type(exc).__name__}: {exc}"]
            if isinstance(exc, (OSError, RuntimeError, subprocess.TimeoutExpired)):
                break
        if not errors:
            break
    valid = not errors and bool(report)
    citations = sorted(set(CHUNK_CITATION_RE.findall(report))) if report else []
    return {
        "arm": arm,
        "generator_version": GENERATOR_VERSION,
        "qoder_model": client.config.model or "default",
        "llm_executor": client.config.executable,
        "llm_model": client.config.model,
        "llm_reasoning_effort": client.config.reasoning_effort,
        "llm_input_protocol": CODEX_TEXT_INPUT_PROTOCOL,
        "status": "valid" if valid else "failed",
        "attempts": attempts,
        "generation_input_hash": input_hash,
        "retrieval_snapshot": (str(manifest["retrieval_snapshot"]) if arm == "keyword_context_no_memory" else "none"),
        "memory_snapshot": "none",
        "report": report,
        "report_hash": (hashlib.sha256(report.encode("utf-8")).hexdigest() if report else ""),
        "citation_chunk_ids_json": json.dumps(citations),
        "citation_count": len(citations),
        "llm_audit_json": json.dumps(
            attempt_audits[-1] if attempt_audits else {},
            ensure_ascii=False,
            sort_keys=True,
        ),
        "llm_attempt_audits_json": json.dumps(
            attempt_audits,
            ensure_ascii=False,
            sort_keys=True,
        ),
        "raw_response": raw_response,
        "error": "" if valid else " | ".join(errors),
        "generated_at": datetime.now(UTC).isoformat(),
    }


def generate_baseline_reports(
    *,
    retrieval_root: Path = DEFAULT_RETRIEVAL_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    config: GenerationConfig | None = None,
    client: BaselineGeneratorClient | None = None,
    force: bool = False,
) -> dict[str, Any]:
    manifest = pd.read_parquet(retrieval_root / "run_manifest.parquet")
    context = pd.read_parquet(retrieval_root / "retrieval_context.parquet")
    phrase_path = retrieval_root / "visible_phrase_assets.parquet"
    phrases = pd.read_parquet(phrase_path) if phrase_path.exists() else pd.DataFrame()
    leakage = pd.read_parquet(retrieval_root / "leakage_audit.parquet")
    if len(manifest) != 1 or not bool(manifest.iloc[0]["hard_gate_pass"]):
        raise RuntimeError("retrieval run manifest 未通过 hard gate")
    if not leakage["status"].eq("pass").all():
        raise RuntimeError("retrieval leakage audit 存在 fail")
    manifest_row = manifest.iloc[0]
    config = config or GenerationConfig()
    client = client or BaselineGeneratorClient(config)

    existing_path = output_root / "generated_reports.parquet"
    existing_by_arm: dict[str, dict[str, Any]] = {}
    if existing_path.exists() and not force:
        existing = pd.read_parquet(existing_path)
        existing_by_arm = {str(row["arm"]): row for row in existing.to_dict(orient="records")}
    rows_by_arm: dict[str, dict[str, Any]] = {}
    tasks: list[str] = []
    for arm in GENERATION_ARMS:
        attachment = _render_attachment(
            arm=arm,
            manifest=manifest_row,
            context=context,
            phrases=phrases,
        )
        input_hash = hashlib.sha256(
            (
                attachment + f"\n{config.executable}|{config.model}|"
                f"{config.reasoning_effort}|{CODEX_TEXT_INPUT_PROTOCOL}"
            ).encode("utf-8")
        ).hexdigest()
        previous = existing_by_arm.get(arm)
        if (
            previous
            and previous.get("status") == "valid"
            and previous.get("generation_input_hash") == input_hash
            and previous.get("generator_version") == GENERATOR_VERSION
            and previous.get("llm_executor") == config.executable
            and previous.get("llm_model") == config.model
            and previous.get("llm_reasoning_effort") == config.reasoning_effort
            and bool(previous.get("llm_audit_json"))
        ):
            rows_by_arm[arm] = previous
        else:
            tasks.append(arm)

    if tasks:
        with ThreadPoolExecutor(max_workers=min(config.workers, len(tasks))) as executor:
            futures = {
                executor.submit(
                    _generate_one,
                    arm=arm,
                    manifest=manifest_row,
                    context=context,
                    phrases=phrases,
                    client=client,
                ): arm
                for arm in tasks
            }
            for future in as_completed(futures):
                arm = futures[future]
                try:
                    rows_by_arm[arm] = future.result()
                except Exception as exc:  # noqa: BLE001
                    rows_by_arm[arm] = {
                        "arm": arm,
                        "generator_version": GENERATOR_VERSION,
                        "qoder_model": config.model or "default",
                        "llm_executor": config.executable,
                        "llm_model": config.model,
                        "llm_reasoning_effort": config.reasoning_effort,
                        "llm_input_protocol": CODEX_TEXT_INPUT_PROTOCOL,
                        "status": "failed",
                        "attempts": config.attempts,
                        "generation_input_hash": "",
                        "retrieval_snapshot": (
                            str(manifest_row["retrieval_snapshot"]) if arm == "keyword_context_no_memory" else "none"
                        ),
                        "memory_snapshot": "none",
                        "report": "",
                        "report_hash": "",
                        "citation_chunk_ids_json": "[]",
                        "citation_count": 0,
                        "llm_audit_json": "{}",
                        "llm_attempt_audits_json": "[]",
                        "raw_response": "",
                        "error": f"{type(exc).__name__}: {exc}",
                        "generated_at": datetime.now(UTC).isoformat(),
                    }

    generated = pd.DataFrame([rows_by_arm[arm] for arm in GENERATION_ARMS])
    writer = CacheWriter(
        "panyue",
        "agent",
        "market_research_training_r1_generation",
        root=output_root,
    )
    writer.write_indicator("generated_reports", generated)
    code_hash = hashlib.sha256(Path(__file__).read_bytes() + PROMPT_PATH.read_bytes()).hexdigest()
    valid_count = int(generated["status"].eq("valid").sum())
    meta_path = writer.finalize(
        version=GENERATOR_VERSION,
        code_hash=code_hash,
        extra={
            "target_document_id": manifest_row["target_document_id"],
            "retrieval_snapshot": manifest_row["retrieval_snapshot"],
            "arms": list(GENERATION_ARMS),
            "valid": valid_count,
        },
    )
    navigation = (
        "> 导航: "
        "[[cache/panyue_agent_market_research_training_r1_keyword_baseline/meta|"
        "← PIT检索包]] · "
        "[[cache/panyue_corpus_agent_market_research_training_features/meta|"
        "目标特征集（生成阶段不可读）]]\n\n"
    )
    meta_path.write_text(navigation + meta_path.read_text(encoding="utf-8"), encoding="utf-8")
    return {
        "output_root": output_root,
        "arms": len(generated),
        "valid": valid_count,
        "failed": int(generated["status"].eq("failed").sum()),
        "status_by_arm": dict(zip(generated["arm"], generated["status"], strict=True)),
        "attempts_by_arm": dict(zip(generated["arm"], generated["attempts"].astype(int), strict=True)),
        "citations_by_arm": dict(
            zip(
                generated["arm"],
                generated["citation_count"].astype(int),
                strict=True,
            )
        ),
    }
