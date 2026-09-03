#!/usr/bin/env python3
"""冻结 PIT 检索与 L1 候选 memory 的配对生成消融。"""

from __future__ import annotations

import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime.cache_dir import resolve as resolve_cache_dir

try:
    from .baseline_generation import (
        CHUNK_CITATION_RE,
        PROMPT_PATH,
        BaselineGeneratorClient,
        GenerationConfig,
        _extract_report,
        _validate_report,
    )
    from .codex_text_runtime import CODEX_TEXT_INPUT_PROTOCOL
    from .training_features import lexical_tokens
except ImportError:  # 允许从 exploration/ 目录直接执行 CLI。
    from baseline_generation import (
        CHUNK_CITATION_RE,
        PROMPT_PATH,
        BaselineGeneratorClient,
        GenerationConfig,
        _extract_report,
        _validate_report,
    )
    from codex_text_runtime import CODEX_TEXT_INPUT_PROTOCOL
    from training_features import lexical_tokens

VALIDATION_GENERATOR_VERSION = "report_generation.l1_validation.codex.v1"
VALIDATION_ARMS = (
    "keyword_context_no_memory",
    "keyword_context_l1_validation",
)
MEMORY_ARM = "keyword_context_l1_validation"
MEMORY_INJECTION_MODE = "l1_validation_candidate"
MEMORY_TOKEN_BUDGET = 1_200
DEFAULT_RETRIEVAL_ROOT = resolve_cache_dir("panyue", "agent", "market_research_training_r1_keyword_baseline")
DEFAULT_MEMORY_ROOT = resolve_cache_dir(
    "panyue",
    "agent",
    "market_research_training_r1_train_2021_codex_sol_xhigh_l1_memory_v1",
)
DEFAULT_OUTPUT_ROOT = resolve_cache_dir(
    "panyue",
    "agent",
    "market_research_training_r1_validation_2023_codex_sol_xhigh_generation",
)


def _json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _load_validation_memories(
    memory_root: Path,
    *,
    config: GenerationConfig,
    token_budget: int = MEMORY_TOKEN_BUDGET,
) -> tuple[pd.DataFrame, pd.Series, str, int]:
    if token_budget <= 0:
        raise ValueError("memory token_budget 必须 > 0")
    memories = pd.read_parquet(memory_root / "training_memories.parquet")
    manifest = pd.read_parquet(memory_root / "memory_snapshot_manifest.parquet")
    if len(manifest) != 1 or manifest.iloc[0]["status"] != "valid":
        raise ValueError("memory snapshot manifest不是唯一valid记录")
    manifest_row = manifest.iloc[0]
    if str(manifest_row["injection_mode"]) != MEMORY_INJECTION_MODE:
        raise ValueError("memory snapshot不是L1 validation候选模式")
    if bool(manifest_row["production_cold_start_eligible"]):
        raise ValueError("L1 validation snapshot不得标记生产冷启动可用")
    required = memories.loc[
        memories["lifecycle_state"].astype(str).eq("L1") & memories["validation_injection_eligible"].astype(bool)
    ].copy()
    if required.empty:
        raise ValueError("memory snapshot没有可做validation消融的L1候选")
    protocol = (
        required[
            [
                "llm_executor",
                "llm_model",
                "llm_reasoning_effort",
                "llm_input_protocol",
            ]
        ]
        .drop_duplicates()
        .to_dict(orient="records")
    )
    expected_protocol = {
        "llm_executor": config.executable,
        "llm_model": config.model,
        "llm_reasoning_effort": config.reasoning_effort,
        "llm_input_protocol": CODEX_TEXT_INPUT_PROTOCOL,
    }
    if protocol != [expected_protocol]:
        raise ValueError(f"memory与generator模型协议不一致: memory={protocol}, generator={expected_protocol}")
    required = required.sort_values(
        ["activation_score", "memory_id"],
        ascending=[False, True],
        kind="mergesort",
    )
    selected_rows: list[dict[str, Any]] = []
    selected_texts: list[str] = []
    token_count = 0
    for row in required.to_dict(orient="records"):
        text = "\n".join(
            [
                f"触发：{row['trigger_pattern']}",
                f"动作：{row['recommended_action']}",
                f"禁止：{row['anti_pattern']}",
            ]
        )
        row_tokens = len(lexical_tokens(text))
        if selected_rows and token_count + row_tokens > token_budget:
            continue
        if not selected_rows and row_tokens > token_budget:
            raise ValueError("最高激活memory单条已超过注入预算")
        selected_rows.append(row)
        selected_texts.append(text)
        token_count += row_tokens
    selected = pd.DataFrame(selected_rows, columns=required.columns)
    if selected.empty:
        raise ValueError("memory预算没有选出任何候选")
    block = "\n\n".join(f"经验约束 {index + 1}\n{text}" for index, text in enumerate(selected_texts))
    return selected, manifest_row, block, token_count


def _render_validation_input(
    *,
    arm: str,
    manifest: pd.Series,
    context: pd.DataFrame,
    phrases: pd.DataFrame,
    memory_snapshot: str,
    memory_block: str,
    previous_output: str = "",
    errors: list[str] | None = None,
) -> str:
    use_memory = arm == MEMORY_ARM
    parts = [
        "# 固定生成规范",
        PROMPT_PATH.read_text(encoding="utf-8"),
        "# 运行边界",
        _json(
            {
                "generator_version": VALIDATION_GENERATOR_VERSION,
                "as_of": manifest["target_publish_ts"],
                "question": manifest["question"],
                "retrieval_snapshot": manifest["retrieval_snapshot"],
                "memory_snapshot": (memory_snapshot if use_memory else "none"),
                "memory_injection_mode": (MEMORY_INJECTION_MODE if use_memory else "none"),
            }
        ),
        "# 研究任务",
        str(manifest["question"]),
        "# PIT 可见检索证据",
    ]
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
                _json(
                    {
                        "phrase": row["normalized_phrase"],
                        "type": row["phrase_type"],
                        "meaning": row["meaning_in_context"],
                        "use_when": row["use_when"],
                        "do_not_use_when": row["do_not_use_when"],
                        "available_after_ts": row["available_after_ts"],
                        "evidence_chunk_ids": json.loads(row["retrieval_chunk_ids_json"]),
                    }
                )
            )
    if use_memory:
        parts.extend(
            [
                "# 冻结训练经验（只约束研究过程，不是市场事实或证据）",
                (
                    "以下经验不得作为数据来源、不得被引用，也不得替代当前PIT证据。"
                    "仅在触发条件成立时执行动作，并遵守禁止项。"
                ),
                memory_block,
            ]
        )
    else:
        parts.extend(
            [
                "# 冻结训练经验",
                "无。本臂只使用相同PIT证据与基础生成规范。",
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


def _generate_validation_arm(
    *,
    arm: str,
    manifest: pd.Series,
    context: pd.DataFrame,
    phrases: pd.DataFrame,
    client: BaselineGeneratorClient,
    memory_snapshot: str,
    memory_block: str,
    selected_memory_ids: list[str],
    memory_token_count: int,
) -> dict[str, Any]:
    known_chunk_ids = set(context["chunk_id"].astype(str))
    base_input = _render_validation_input(
        arm=arm,
        manifest=manifest,
        context=context,
        phrases=phrases,
        memory_snapshot=memory_snapshot,
        memory_block=memory_block,
    )
    input_hash = hashlib.sha256(
        (
            base_input + f"|{client.config.executable}|{client.config.model}|"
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
        prompt_input = (
            base_input
            if attempt == 1
            else _render_validation_input(
                arm=arm,
                manifest=manifest,
                context=context,
                phrases=phrases,
                memory_snapshot=memory_snapshot,
                memory_block=memory_block,
                previous_output=raw_response,
                errors=errors,
            )
        )
        try:
            raw_response, invocation_audit = client.invoke(
                prompt_input,
                repair=attempt > 1,
            )
            attempt_audits.append(invocation_audit)
            report = _extract_report(raw_response)
            errors = _validate_report(
                report,
                arm="keyword_context_no_memory",
                known_chunk_ids=known_chunk_ids,
            )
            leaked_memory_ids = sorted(memory_id for memory_id in selected_memory_ids if memory_id in report)
            if leaked_memory_ids:
                errors.append(f"报告不得引用内部memory_id: {leaked_memory_ids}")
        except (
            OSError,
            RuntimeError,
            subprocess.TimeoutExpired,
            ValueError,
        ) as exc:
            errors = [f"{type(exc).__name__}: {exc}"]
        if not errors and report:
            break
    valid = bool(report) and not errors
    citations = sorted(set(CHUNK_CITATION_RE.findall(report))) if report else []
    use_memory = arm == MEMORY_ARM
    return {
        "arm": arm,
        "generator_version": VALIDATION_GENERATOR_VERSION,
        "qoder_model": client.config.model,
        "llm_executor": client.config.executable,
        "llm_model": client.config.model,
        "llm_reasoning_effort": client.config.reasoning_effort,
        "llm_input_protocol": CODEX_TEXT_INPUT_PROTOCOL,
        "status": "valid" if valid else "failed",
        "attempts": attempts,
        "generation_input_hash": input_hash,
        "retrieval_snapshot": str(manifest["retrieval_snapshot"]),
        "memory_snapshot": memory_snapshot if use_memory else "none",
        "memory_injection_mode": (MEMORY_INJECTION_MODE if use_memory else "none"),
        "injected_memory_ids_json": _json(selected_memory_ids if use_memory else []),
        "memory_token_count": memory_token_count if use_memory else 0,
        "report": report,
        "report_hash": (hashlib.sha256(report.encode("utf-8")).hexdigest() if report else ""),
        "citation_chunk_ids_json": _json(citations),
        "citation_count": len(citations),
        "llm_audit_json": _json(attempt_audits[-1] if attempt_audits else {}),
        "llm_attempt_audits_json": _json(attempt_audits),
        "raw_response": raw_response,
        "error": "" if valid else " | ".join(errors),
        "generated_at": datetime.now(UTC).isoformat(),
    }


def generate_memory_validation_reports(
    *,
    retrieval_root: Path = DEFAULT_RETRIEVAL_ROOT,
    memory_root: Path = DEFAULT_MEMORY_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    config: GenerationConfig | None = None,
    client: BaselineGeneratorClient | None = None,
    force: bool = False,
) -> dict[str, Any]:
    config = config or GenerationConfig()
    client = client or BaselineGeneratorClient(config)
    manifest = pd.read_parquet(retrieval_root / "run_manifest.parquet")
    context = pd.read_parquet(retrieval_root / "retrieval_context.parquet")
    phrases_path = retrieval_root / "visible_phrase_assets.parquet"
    phrases = pd.read_parquet(phrases_path) if phrases_path.exists() else pd.DataFrame()
    leakage = pd.read_parquet(retrieval_root / "leakage_audit.parquet")
    if len(manifest) != 1 or not bool(manifest.iloc[0]["hard_gate_pass"]):
        raise RuntimeError("retrieval run manifest未通过hard gate")
    if not leakage["status"].eq("pass").all():
        raise RuntimeError("retrieval leakage audit存在fail")
    manifest_row = manifest.iloc[0]
    selected, memory_manifest, memory_block, memory_token_count = _load_validation_memories(memory_root, config=config)
    memory_snapshot = str(memory_manifest["snapshot_hash"])
    selected_memory_ids = selected["memory_id"].astype(str).tolist()

    existing_path = output_root / "generated_reports.parquet"
    existing_by_arm: dict[str, dict[str, Any]] = {}
    if existing_path.exists() and not force:
        existing = pd.read_parquet(existing_path)
        existing_by_arm = {str(row["arm"]): row for row in existing.to_dict(orient="records")}
    rows_by_arm: dict[str, dict[str, Any]] = {}
    tasks: list[str] = []
    for arm in VALIDATION_ARMS:
        rendered = _render_validation_input(
            arm=arm,
            manifest=manifest_row,
            context=context,
            phrases=phrases,
            memory_snapshot=memory_snapshot,
            memory_block=memory_block,
        )
        input_hash = hashlib.sha256(
            (
                rendered + f"|{config.executable}|{config.model}|{config.reasoning_effort}|{CODEX_TEXT_INPUT_PROTOCOL}"
            ).encode("utf-8")
        ).hexdigest()
        previous = existing_by_arm.get(arm)
        if (
            previous
            and previous.get("status") == "valid"
            and previous.get("generation_input_hash") == input_hash
            and previous.get("generator_version") == VALIDATION_GENERATOR_VERSION
            and bool(previous.get("llm_audit_json"))
        ):
            rows_by_arm[arm] = previous
        else:
            tasks.append(arm)
    if tasks:
        with ThreadPoolExecutor(max_workers=min(config.workers, len(tasks))) as executor:
            futures = {
                executor.submit(
                    _generate_validation_arm,
                    arm=arm,
                    manifest=manifest_row,
                    context=context,
                    phrases=phrases,
                    client=client,
                    memory_snapshot=memory_snapshot,
                    memory_block=memory_block,
                    selected_memory_ids=selected_memory_ids,
                    memory_token_count=memory_token_count,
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
                        "generator_version": VALIDATION_GENERATOR_VERSION,
                        "qoder_model": config.model,
                        "llm_executor": config.executable,
                        "llm_model": config.model,
                        "llm_reasoning_effort": config.reasoning_effort,
                        "llm_input_protocol": CODEX_TEXT_INPUT_PROTOCOL,
                        "status": "failed",
                        "attempts": config.attempts,
                        "generation_input_hash": "",
                        "retrieval_snapshot": str(manifest_row["retrieval_snapshot"]),
                        "memory_snapshot": (memory_snapshot if arm == MEMORY_ARM else "none"),
                        "memory_injection_mode": (MEMORY_INJECTION_MODE if arm == MEMORY_ARM else "none"),
                        "injected_memory_ids_json": "[]",
                        "memory_token_count": 0,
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

    generated = pd.DataFrame([rows_by_arm[arm] for arm in VALIDATION_ARMS])
    writer = CacheWriter(
        "panyue",
        "agent",
        "market_research_training_r1_validation_2023_generation",
        root=output_root,
    )
    writer.write_indicator("generated_reports", generated)
    writer.write_indicator(
        "injected_memories",
        selected[
            [
                "memory_id",
                "lifecycle_state",
                "activation_score",
                "trigger_pattern",
                "recommended_action",
                "anti_pattern",
            ]
        ],
    )
    code_hash = hashlib.sha256(Path(__file__).read_bytes() + PROMPT_PATH.read_bytes()).hexdigest()
    valid_count = int(generated["status"].eq("valid").sum())
    meta_path = writer.finalize(
        version=VALIDATION_GENERATOR_VERSION,
        code_hash=code_hash,
        extra={
            "target_document_id": manifest_row["target_document_id"],
            "retrieval_snapshot": manifest_row["retrieval_snapshot"],
            "memory_snapshot": memory_snapshot,
            "memory_injection_mode": MEMORY_INJECTION_MODE,
            "selected_memory_count": len(selected),
            "memory_token_count": memory_token_count,
            "valid": valid_count,
        },
    )
    navigation = (
        "> 导航: "
        "[[cache/panyue_agent_market_research_training_r1_train_2021_"
        "codex_sol_xhigh_l1_memory_v1/meta|← 冻结L1 memory]] · "
        "[[cache/panyue_agent_market_research_training_r1_validation_"
        "2023_codex_sol_xhigh_semantic_evaluation/meta|2023评价 →]]\n\n"
    )
    meta_text = meta_path.read_text(encoding="utf-8")
    if not meta_text.startswith("> 导航:"):
        meta_path.write_text(navigation + meta_text, encoding="utf-8")
    return {
        "output_root": output_root,
        "target_document_id": manifest_row["target_document_id"],
        "memory_snapshot": memory_snapshot,
        "selected_memory_count": len(selected),
        "memory_token_count": memory_token_count,
        "valid": valid_count,
        "failed": len(generated) - valid_count,
        "status_by_arm": dict(zip(generated["arm"], generated["status"], strict=True)),
        "citations_by_arm": dict(zip(generated["arm"], generated["citation_count"], strict=True)),
    }


__all__ = [
    "DEFAULT_MEMORY_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_RETRIEVAL_ROOT",
    "MEMORY_ARM",
    "MEMORY_INJECTION_MODE",
    "MEMORY_TOKEN_BUDGET",
    "VALIDATION_ARMS",
    "VALIDATION_GENERATOR_VERSION",
    "generate_memory_validation_reports",
]
