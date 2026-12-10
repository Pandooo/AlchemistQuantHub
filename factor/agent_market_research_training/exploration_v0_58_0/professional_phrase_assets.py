#!/usr/bin/env python3
"""专业短语候选的统一类型评价、词典说明与资产装配。"""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter

try:
    from .professional_phrases import (
        DEFAULT_OUTPUT_ROOT,
        QoderPhraseClient,
        QoderPhraseConfig,
        _atomic_write_json,
        _atomic_write_text,
        _json,
        _sha256_text,
        _stable_id,
        assign_phrase_decisions,
        group_candidate_occurrences,
        parse_phrase_description_tsv,
        parse_phrase_evaluation_tsv,
        render_phrase_group_attachment,
    )
except ImportError:  # 允许从 exploration/ 目录直接执行 CLI。
    from professional_phrases import (
        DEFAULT_OUTPUT_ROOT,
        QoderPhraseClient,
        QoderPhraseConfig,
        _atomic_write_json,
        _atomic_write_text,
        _json,
        _sha256_text,
        _stable_id,
        assign_phrase_decisions,
        group_candidate_occurrences,
        parse_phrase_description_tsv,
        parse_phrase_evaluation_tsv,
        render_phrase_group_attachment,
    )

PROMPT_ROOT = Path(__file__).resolve().parent / "prompts"
EVALUATION_PROMPT_PATH = PROMPT_ROOT / "professional_phrase_evaluate.tsv.v1.txt"
EVALUATION_SYSTEM_PROMPT_PATH = (
    PROMPT_ROOT / "professional_phrase_evaluate.tsv.system.v1.txt"
)
DESCRIPTION_PROMPT_PATH = PROMPT_ROOT / "professional_phrase_describe.tsv.v1.txt"
DESCRIPTION_SYSTEM_PROMPT_PATH = (
    PROMPT_ROOT / "professional_phrase_describe.tsv.system.v1.txt"
)
ASSET_PIPELINE_VERSION = "professional_phrase_asset_pipeline.v2"


@dataclass(frozen=True)
class IdBatch:
    batch_id: str
    frame: pd.DataFrame
    split_depth: int = 0
    parent_batch_id: str = ""

    @property
    def expected_ids(self) -> set[str]:
        return set(self.frame["phrase_id"].astype(str))


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return json.loads(frame.to_json(orient="records", force_ascii=False))


def _make_id_batch(
    frame: pd.DataFrame,
    *,
    purpose: str,
    split_depth: int = 0,
    parent_batch_id: str = "",
) -> IdBatch:
    ids = frame["phrase_id"].astype(str).tolist()
    return IdBatch(
        batch_id=_stable_id(ASSET_PIPELINE_VERSION, purpose, ids, split_depth),
        frame=frame.copy(),
        split_depth=split_depth,
        parent_batch_id=parent_batch_id,
    )


def _initial_id_batches(
    frame: pd.DataFrame,
    *,
    purpose: str,
    batch_size: int,
) -> list[IdBatch]:
    if batch_size <= 0:
        raise ValueError("batch_size 必须 > 0")
    return [
        _make_id_batch(
            frame.iloc[start : start + batch_size],
            purpose=purpose,
        )
        for start in range(0, len(frame), batch_size)
    ]


def _split_id_batch(batch: IdBatch, *, purpose: str) -> list[IdBatch]:
    if len(batch.frame) <= 1:
        return []
    midpoint = len(batch.frame) // 2
    return [
        _make_id_batch(
            part,
            purpose=purpose,
            split_depth=batch.split_depth + 1,
            parent_batch_id=batch.batch_id,
        )
        for part in (batch.frame.iloc[:midpoint], batch.frame.iloc[midpoint:])
        if not part.empty
    ]


def _checkpoint_matches(
    record: dict[str, Any],
    *,
    batch: IdBatch,
    client: QoderPhraseClient,
    attachment_hash: str,
) -> bool:
    return bool(
        record.get("status") == "valid"
        and record.get("batch_id") == batch.batch_id
        and record.get("model") == client.config.model
        and record.get("expected_ids") == sorted(batch.expected_ids)
        and record.get("prompt_hash") == client.prompt_hash
        and record.get("system_prompt_hash") == client.system_prompt_hash
        and record.get("attachment_hash") == attachment_hash
    )


def _process_id_batch(
    batch: IdBatch,
    *,
    purpose: str,
    title: str,
    client: QoderPhraseClient,
    checkpoint_root: Path,
    parser: Callable[..., tuple[pd.DataFrame, list[str]]],
    final_instruction: str,
    force: bool,
) -> dict[str, Any]:
    attachment_text = render_phrase_group_attachment(batch.frame, title=title)
    attachment_hash = _sha256_text(attachment_text)
    checkpoint_path = checkpoint_root / f"{batch.batch_id}.json"
    if checkpoint_path.exists() and not force:
        try:
            existing = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            existing = {}
        if _checkpoint_matches(
            existing,
            batch=batch,
            client=client,
            attachment_hash=attachment_hash,
        ):
            return existing

    attempts: list[dict[str, Any]] = []
    correction = ""
    provider_failures = 0
    schema_failures = 0
    final_rows: list[dict[str, Any]] = []
    final_errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix=f"aqh_phrase_{purpose}_") as tmp_dir:
        attachment = Path(tmp_dir) / f"{batch.batch_id}.md"
        attachment.write_text(attachment_text, encoding="utf-8")
        while (
            provider_failures < client.config.provider_attempts
            and schema_failures < client.config.schema_attempts
        ):
            attempt_number = len(attempts) + 1
            try:
                response = client.call(
                    attachment_path=attachment,
                    correction=correction,
                    final_instruction=final_instruction,
                )
                parsed, errors = parser(
                    response["result"], expected_ids=batch.expected_ids
                )
                attempts.append(
                    {
                        "attempt": attempt_number,
                        "provider_ok": True,
                        "wall_time_seconds": response["wall_time_seconds"],
                        "result": response["result"],
                        "stderr": response["stderr"],
                        "envelope": response["envelope"],
                        "parsed_rows": len(parsed),
                        "errors": errors,
                    }
                )
                if not errors:
                    final_rows = _records(parsed)
                    final_errors = []
                    break
                schema_failures += 1
                final_errors = errors
                correction = "\n".join(f"- {error}" for error in errors[:30])
            except Exception as error:  # provider envelope/timeout/CLI
                provider_failures += 1
                attempts.append(
                    {
                        "attempt": attempt_number,
                        "provider_ok": False,
                        "error": repr(error),
                    }
                )
                if provider_failures < client.config.provider_attempts:
                    time.sleep(
                        client.config.provider_backoff_seconds
                        * (2 ** (provider_failures - 1))
                    )

    record = {
        "pipeline_version": ASSET_PIPELINE_VERSION,
        "purpose": purpose,
        "batch_id": batch.batch_id,
        "parent_batch_id": batch.parent_batch_id,
        "split_depth": batch.split_depth,
        "expected_ids": sorted(batch.expected_ids),
        "model": client.config.model,
        "prompt_hash": client.prompt_hash,
        "system_prompt_hash": client.system_prompt_hash,
        "attachment_hash": attachment_hash,
        "status": "valid" if not final_errors and final_rows else "failed",
        "rows": final_rows,
        "errors": final_errors,
        "attempts": attempts,
        "completed_at": datetime.now(UTC).isoformat(),
    }
    _atomic_write_json(checkpoint_path, record)
    return record


def _run_id_stage(
    frame: pd.DataFrame,
    *,
    purpose: str,
    title: str,
    client: QoderPhraseClient,
    output_root: Path,
    batch_size: int,
    parser: Callable[..., tuple[pd.DataFrame, list[str]]],
    final_instruction: str,
    force: bool,
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, Any]]]:
    pending = _initial_id_batches(
        frame,
        purpose=purpose,
        batch_size=batch_size,
    )
    accepted: list[dict[str, Any]] = []
    superseded: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    checkpoint_root = output_root / "checkpoints" / purpose / client.config.model

    while pending:
        current = pending
        pending = []
        results: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=client.config.workers) as executor:
            futures = {
                executor.submit(
                    _process_id_batch,
                    batch,
                    purpose=purpose,
                    title=f"{title} {batch.batch_id}",
                    client=client,
                    checkpoint_root=checkpoint_root,
                    parser=parser,
                    final_instruction=final_instruction,
                    force=force,
                ): batch
                for batch in current
            }
            for future in as_completed(futures):
                batch = futures[future]
                try:
                    results.append(future.result())
                except BaseException as error:
                    results.append(
                        {
                            "batch_id": batch.batch_id,
                            "parent_batch_id": batch.parent_batch_id,
                            "split_depth": batch.split_depth,
                            "expected_ids": sorted(batch.expected_ids),
                            "status": "failed",
                            "rows": [],
                            "errors": [repr(error)],
                            "attempts": [],
                        }
                    )

        current_by_id = {batch.batch_id: batch for batch in current}
        for record in results:
            batch = current_by_id[record["batch_id"]]
            if record.get("status") == "valid":
                accepted.append(record)
                continue
            provider_succeeded = any(
                attempt.get("provider_ok", False)
                for attempt in record.get("attempts", [])
            )
            children = (
                _split_id_batch(batch, purpose=purpose)
                if provider_succeeded
                else []
            )
            if children:
                superseded.append(record)
                pending.extend(children)
            else:
                failed.append(record)

    rows = [
        row
        for record in accepted
        for row in record.get("rows", [])
    ]
    result_frame = pd.DataFrame(rows)
    if not result_frame.empty:
        result_frame = result_frame.drop_duplicates("phrase_id")
    expected = set(frame["phrase_id"].astype(str))
    actual = (
        set(result_frame["phrase_id"].astype(str))
        if not result_frame.empty
        else set()
    )
    coverage_errors = sorted(expected - actual)
    if coverage_errors:
        failed.append(
            {
                "batch_id": "stage_coverage",
                "status": "failed",
                "expected_ids": sorted(expected),
                "rows": [],
                "errors": [f"missing_final_ids={coverage_errors}"],
                "attempts": [],
            }
        )
    audit_rows = []
    for record in accepted + superseded + failed:
        audit_rows.append(
            {
                "purpose": purpose,
                "batch_id": record.get("batch_id"),
                "parent_batch_id": record.get("parent_batch_id"),
                "split_depth": record.get("split_depth", 0),
                "status": record.get("status"),
                "expected_count": len(record.get("expected_ids", [])),
                "parsed_count": len(record.get("rows", [])),
                "attempt_count": len(record.get("attempts", [])),
                "provider_failure_count": sum(
                    not attempt.get("provider_ok", False)
                    for attempt in record.get("attempts", [])
                ),
                "errors_json": _json(record.get("errors", [])),
            }
        )
    return result_frame, pd.DataFrame(audit_rows), failed


def _markdown_escape(value: Any) -> str:
    return str(value or "").replace("|", "｜").replace("\n", "<br>")


def _review_markdown(assets: pd.DataFrame) -> str:
    counts = assets["asset_decision"].value_counts().to_dict()
    selected = assets.loc[assets["asset_decision"] != "rejected"].sort_values(
        ["asset_decision", "normalized_phrase"], kind="mergesort"
    )
    lines = [
        "# 全量专业短语资产审阅",
        "",
        "> 导航: [[cache/panyue_agent_market_research_training_phrases/meta|← 运行元数据]] · [[cache/panyue_agent_market_research_training_phrases/PHRASE_AUDIT|抽取审计]]",
        "",
        "## 摘要",
        "",
        f"- phrase groups: {len(assets)}",
        f"- accepted: {sum(str(key).startswith('accepted') and value or 0 for key, value in counts.items())}",
        f"- borderline: {sum(str(key).startswith('borderline') and value or 0 for key, value in counts.items())}",
        f"- rejected: {counts.get('rejected', 0)}",
        "",
        "accepted/borderline 均为机器裁决；二者状态平级保存，不能冒充人工 gold。",
        "",
        "## Accepted 与 Borderline",
        "",
        "| phrase | decision | support | meaning | use when | do not use when | first seen | evidence |",
        "|---|---|---|---|---|---|---|---:|",
    ]
    for row in selected.to_dict("records"):
        lines.append(
            "| "
            + " | ".join(
                [
                    _markdown_escape(row.get("normalized_phrase")),
                    _markdown_escape(row.get("asset_decision")),
                    _markdown_escape(row.get("support_state")),
                    _markdown_escape(row.get("meaning_in_context")),
                    _markdown_escape(row.get("use_when")),
                    _markdown_escape(row.get("do_not_use_when")),
                    _markdown_escape(row.get("first_seen_ts")),
                    str(row.get("document_count", 0)),
                ]
            )
            + " |"
        )
    return "\n".join(lines) + "\n"


def run_phrase_asset_pipeline(
    *,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    evaluator_config: QoderPhraseConfig,
    evaluation_batch_size: int = 40,
    description_batch_size: int = 30,
    force: bool = False,
) -> dict[str, Any]:
    augmented_path = output_root / "candidate_occurrence_augmented.parquet"
    occurrence_path = (
        augmented_path
        if augmented_path.exists()
        else output_root / "candidate_occurrence.parquet"
    )
    if not occurrence_path.exists():
        raise FileNotFoundError(f"缺少候选表: {occurrence_path}")
    occurrences = pd.read_parquet(occurrence_path)
    groups = group_candidate_occurrences(occurrences).reset_index(drop=True)
    writer = CacheWriter(
        "panyue",
        "agent",
        "market_research_training_phrases",
        root=output_root,
    )
    writer.write_indicator("phrase_groups", groups)
    _atomic_write_json(
        output_root / "asset_run_state.json",
        {
            "status": "running",
            "pipeline_version": ASSET_PIPELINE_VERSION,
            "groups": len(groups),
            "model": evaluator_config.model,
            "candidate_table": occurrence_path.name,
            "started_at": datetime.now(UTC).isoformat(),
        },
    )

    evaluation_client = QoderPhraseClient(
        evaluator_config,
        prompt_text=EVALUATION_PROMPT_PATH.read_text(encoding="utf-8"),
        system_prompt=EVALUATION_SYSTEM_PROMPT_PATH.read_text(encoding="utf-8"),
    )
    evaluations, evaluation_audit, evaluation_failed = _run_id_stage(
        groups,
        purpose="evaluate",
        title="专业短语统一类型评价",
        client=evaluation_client,
        output_root=output_root,
        batch_size=evaluation_batch_size,
        parser=parse_phrase_evaluation_tsv,
        final_instruction="请对附件全部 phrase_id 逐条评价，只输出严格 9 列数据行。",
        force=force,
    )
    if evaluation_failed:
        writer.write_indicator("phrase_asset_audit", evaluation_audit)
        _atomic_write_json(
            output_root / "asset_run_state.json",
            {
                "status": "incomplete",
                "stage": "evaluate",
                "failed_batches": len(evaluation_failed),
                "completed_at": datetime.now(UTC).isoformat(),
            },
        )
        raise RuntimeError(
            f"统一评价仍有 {len(evaluation_failed)} 个失败批次；"
            "checkpoint 已保留，重新运行会继续纠偏。"
        )
    evaluations = assign_phrase_decisions(evaluations)
    evaluation_assets = groups.merge(
        evaluations, on="phrase_id", how="left", validate="one_to_one"
    )
    writer.write_indicator("professional_phrase_evaluation", evaluation_assets)

    selected = evaluation_assets.loc[
        evaluation_assets["asset_decision"] != "rejected"
    ].copy()
    description_client = QoderPhraseClient(
        evaluator_config,
        prompt_text=DESCRIPTION_PROMPT_PATH.read_text(encoding="utf-8"),
        system_prompt=DESCRIPTION_SYSTEM_PROMPT_PATH.read_text(encoding="utf-8"),
    )
    descriptions, description_audit, description_failed = _run_id_stage(
        selected,
        purpose="describe",
        title="专业短语语境说明",
        client=description_client,
        output_root=output_root,
        batch_size=description_batch_size,
        parser=parse_phrase_description_tsv,
        final_instruction="请为附件全部 phrase_id 逐条生成说明，只输出严格 5 列数据行。",
        force=force,
    )
    audit = pd.concat(
        [evaluation_audit, description_audit], ignore_index=True
    )
    writer.write_indicator("phrase_asset_audit", audit)
    if description_failed:
        _atomic_write_json(
            output_root / "asset_run_state.json",
            {
                "status": "incomplete",
                "stage": "describe",
                "failed_batches": len(description_failed),
                "completed_at": datetime.now(UTC).isoformat(),
            },
        )
        raise RuntimeError(
            f"词典说明仍有 {len(description_failed)} 个失败批次；"
            "checkpoint 已保留，重新运行会继续纠偏。"
        )

    assets = evaluation_assets.merge(
        descriptions,
        on="phrase_id",
        how="left",
        validate="one_to_one",
    )
    for column in (
        "meaning_in_context",
        "use_when",
        "do_not_use_when",
        "inference",
    ):
        assets[column] = assets[column].fillna("")
    assets["asset_schema_version"] = "professional_phrase_asset.v1"
    writer.write_indicator("professional_phrase_assets", assets)
    _atomic_write_text(output_root / "FULL_REVIEW.md", _review_markdown(assets))

    counts = assets["asset_decision"].value_counts().to_dict()
    metrics = {
        "pipeline_version": ASSET_PIPELINE_VERSION,
        "model": evaluator_config.model,
        "candidate_occurrences": len(occurrences),
        "candidate_table": occurrence_path.name,
        "phrase_groups": len(groups),
        "asset_decisions": counts,
        "evaluation_schema_valid": True,
        "description_schema_valid": True,
        "evaluation_prompt_hash": evaluation_client.prompt_hash,
        "description_prompt_hash": description_client.prompt_hash,
        "completed_at": datetime.now(UTC).isoformat(),
    }
    _atomic_write_json(output_root / "asset_metrics.json", metrics)
    _atomic_write_json(
        output_root / "asset_run_state.json",
        {
            "status": "complete",
            **metrics,
        },
    )
    code_hash = hashlib.sha256(
        Path(__file__).read_bytes()
        + EVALUATION_PROMPT_PATH.read_bytes()
        + DESCRIPTION_PROMPT_PATH.read_bytes()
    ).hexdigest()
    meta_path = writer.finalize(
        version=ASSET_PIPELINE_VERSION,
        code_hash=code_hash,
        extra={
            "candidate_occurrences": len(occurrences),
            "candidate_table": occurrence_path.name,
            "phrase_groups": len(groups),
            "accepted": sum(
                value
                for key, value in counts.items()
                if str(key).startswith("accepted")
            ),
            "borderline": sum(
                value
                for key, value in counts.items()
                if str(key).startswith("borderline")
            ),
            "rejected": counts.get("rejected", 0),
            "evaluator_model": evaluator_config.model,
        },
    )
    navigation = (
        "> 导航: "
        "[[cache/panyue_corpus_agent_market_research_training_mac/meta|← MAC语料]] · "
        "[[cache/panyue_agent_market_research_training_phrases/FULL_REVIEW|完整审阅]]\n\n"
    )
    _atomic_write_text(
        meta_path,
        navigation + meta_path.read_text(encoding="utf-8"),
    )
    return metrics
