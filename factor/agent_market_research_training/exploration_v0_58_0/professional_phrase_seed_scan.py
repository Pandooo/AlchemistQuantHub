#!/usr/bin/env python3
"""用既有 machine-accepted 原文词形回扫全量 canonical 语料。"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter

try:
    from .professional_phrases import (
        DEFAULT_INPUT_ROOT,
        DEFAULT_OUTPUT_ROOT,
        _atomic_write_json,
        _atomic_write_text,
        _context_window,
        _json,
        _safe_text,
        _stable_id,
        build_document_manifest,
        read_canonical_documents,
    )
except ImportError:  # 允许从 exploration/ 目录直接执行 CLI。
    from professional_phrases import (
        DEFAULT_INPUT_ROOT,
        DEFAULT_OUTPUT_ROOT,
        _atomic_write_json,
        _atomic_write_text,
        _context_window,
        _json,
        _safe_text,
        _stable_id,
        build_document_manifest,
        read_canonical_documents,
    )

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SEED_EVALUATION = (
    DEFAULT_OUTPUT_ROOT
    / "article_pit_first_100_v1"
    / "professional_phrase_evaluation.parquet"
)
SEED_SCAN_VERSION = "professional_phrase_seed_scan.v1"


def _category(asset_decision: str) -> str:
    if asset_decision == "accepted_a":
        return "A"
    if asset_decision == "accepted_expression":
        return "C"
    return "B"


def _surface_forms(row: dict[str, Any]) -> list[str]:
    try:
        values = json.loads(_safe_text(row.get("surface_forms_json")) or "[]")
    except json.JSONDecodeError:
        values = []
    if not isinstance(values, list):
        values = []
    return sorted(
        {
            _safe_text(value)
            for value in values
            if _safe_text(value).strip()
        },
        key=lambda value: (-len(value), value),
    )


def scan_seed_occurrences(
    *,
    documents: pd.DataFrame,
    seed_evaluation: pd.DataFrame,
    seed_hash: str,
    selected_document_ids: set[str] | None = None,
) -> pd.DataFrame:
    """逐字扫描 accepted surface form；不继承旧裁决为新资产结论。"""
    required_seed = {
        "normalized_phrase",
        "surface_forms_json",
        "asset_decision",
    }
    missing = required_seed - set(seed_evaluation.columns)
    if missing:
        raise ValueError(f"seed evaluation 缺少字段: {sorted(missing)}")
    accepted = seed_evaluation.loc[
        seed_evaluation["asset_decision"]
        .fillna("")
        .astype(str)
        .str.startswith("accepted")
    ].copy()
    manifest = build_document_manifest(documents).set_index("document_id")
    selected = documents.loc[
        documents["document_id"].astype(str).isin(
            manifest.loc[manifest["extract_eligible"]].index.astype(str)
        )
    ].copy()
    if selected_document_ids is not None:
        selected = selected.loc[
            selected["document_id"].astype(str).isin(selected_document_ids)
        ].copy()
    seeds: list[dict[str, Any]] = []
    for row in accepted.to_dict("records"):
        for surface in _surface_forms(row):
            seeds.append(
                {
                    "normalized_phrase": _safe_text(row["normalized_phrase"]),
                    "surface_text": surface,
                    "category": _category(_safe_text(row["asset_decision"])),
                    "seed_phrase_id": _safe_text(row.get("phrase_id")),
                    "seed_asset_decision": _safe_text(row["asset_decision"]),
                }
            )
    seeds = list(
        {
            (seed["normalized_phrase"], seed["surface_text"]): seed
            for seed in seeds
        }.values()
    )
    records: list[dict[str, Any]] = []
    for document in selected.to_dict("records"):
        document_id = _safe_text(document["document_id"])
        text = _safe_text(document.get("content_text"))
        if not text:
            continue
        manifest_row = manifest.loc[document_id]
        for seed in seeds:
            surface = seed["surface_text"]
            start = 0
            while True:
                position = text.find(surface, start)
                if position < 0:
                    break
                occurrence_id = _stable_id(
                    document_id,
                    position,
                    surface,
                    seed["normalized_phrase"],
                )
                records.append(
                    {
                        "line_number": 0,
                        "raw_line": "",
                        "document_id": document_id,
                        "surface_text_raw": surface,
                        "normalized_phrase": seed["normalized_phrase"],
                        "category": seed["category"],
                        # seed exact 命中没有模型置信度；0.0 明确表示“不适用”，
                        # 不能冒充 LLM 对候选质量的信心。
                        "confidence": 0.0,
                        "surface_text": surface,
                        "surface_recovery": "seed_exact",
                        "surface_start": position,
                        "evidence_context": _context_window(
                            text, position, surface
                        ),
                        "source_root_id": _safe_text(
                            document.get("source_root_id")
                        ),
                        "document_type": _safe_text(
                            document.get("document_type")
                        ),
                        "title": _safe_text(document.get("title")),
                        "uploader": _safe_text(document.get("uploader")),
                        "publish_ts": _safe_text(document.get("publish_ts")),
                        "content_hash": _safe_text(document.get("content_hash")),
                        "pit_eligible": bool(manifest_row["pit_eligible"]),
                        "batch_id": "seed_dictionary_scan",
                        "unit_ids_json": "[]",
                        "extractor_model": "seed_article_pit_first_100_v1",
                        "prompt_hash": seed_hash,
                        "system_prompt_hash": "",
                        "pipeline_version": SEED_SCAN_VERSION,
                        "occurrence_id": occurrence_id,
                        "candidate_source": "seed_dictionary",
                        "seed_phrase_id": seed["seed_phrase_id"],
                        "seed_asset_decision": seed["seed_asset_decision"],
                    }
                )
                start = position + max(1, len(surface))
    frame = pd.DataFrame(records)
    if frame.empty:
        return frame
    return frame.drop_duplicates("occurrence_id").sort_values(
        ["publish_ts", "document_id", "surface_start", "normalized_phrase"],
        kind="mergesort",
    )


def augment_candidate_occurrences(
    base: pd.DataFrame, seed_occurrences: pd.DataFrame
) -> pd.DataFrame:
    """合并LLM与seed occurrence；相同定位优先保留LLM记录。"""
    base_frame = base.copy()
    if "candidate_source" not in base_frame:
        base_frame["candidate_source"] = "llm_extractor"
    for column in ("seed_phrase_id", "seed_asset_decision"):
        if column not in base_frame:
            base_frame[column] = ""
    if seed_occurrences.empty:
        return base_frame
    combined = pd.concat([base_frame, seed_occurrences], ignore_index=True, sort=False)
    combined = combined.drop_duplicates("occurrence_id", keep="first")
    return combined.sort_values(
        ["publish_ts", "document_id", "surface_start", "normalized_phrase"],
        kind="mergesort",
    )


def run_seed_scan(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    seed_evaluation_path: Path = DEFAULT_SEED_EVALUATION,
) -> dict[str, Any]:
    candidate_path = output_root / "candidate_occurrence.parquet"
    if not candidate_path.exists():
        raise FileNotFoundError(f"缺少全量候选表: {candidate_path}")
    if not seed_evaluation_path.exists():
        raise FileNotFoundError(f"缺少seed评价表: {seed_evaluation_path}")
    documents = read_canonical_documents(input_root)
    base = pd.read_parquet(candidate_path)
    seed_evaluation = pd.read_parquet(seed_evaluation_path)
    manifest_path = output_root / "document_manifest.parquet"
    if not manifest_path.exists():
        raise FileNotFoundError(f"缺少运行范围清单: {manifest_path}")
    run_manifest = pd.read_parquet(manifest_path)
    if "selected_for_run" not in run_manifest:
        raise ValueError("运行范围清单缺少 selected_for_run")
    selected_document_ids = set(
        run_manifest.loc[
            run_manifest["selected_for_run"].fillna(False).astype(bool),
            "document_id",
        ].astype(str)
    )
    seed_hash = hashlib.sha256(seed_evaluation_path.read_bytes()).hexdigest()
    seed_occurrences = scan_seed_occurrences(
        documents=documents,
        seed_evaluation=seed_evaluation,
        seed_hash=seed_hash,
        selected_document_ids=selected_document_ids,
    )
    augmented = augment_candidate_occurrences(base, seed_occurrences)
    writer = CacheWriter(
        "panyue",
        "agent",
        "market_research_training_phrases",
        root=output_root,
    )
    writer.write_indicator("seed_candidate_occurrence", seed_occurrences)
    writer.write_indicator("candidate_occurrence_augmented", augmented)
    metrics = {
        "pipeline_version": SEED_SCAN_VERSION,
        "seed_evaluation_path": str(seed_evaluation_path),
        "seed_evaluation_sha256": seed_hash,
        "seed_accepted_phrases": int(
            seed_evaluation["asset_decision"]
            .fillna("")
            .astype(str)
            .str.startswith("accepted")
            .sum()
        ),
        "selected_documents": len(selected_document_ids),
        "base_occurrences": len(base),
        "seed_occurrences": len(seed_occurrences),
        "augmented_occurrences": len(augmented),
        "net_new_occurrences": len(augmented) - len(base),
        "completed_at": datetime.now(UTC).isoformat(),
    }
    _atomic_write_json(output_root / "seed_scan_metrics.json", metrics)
    audit = f"""# 专业短语词典种子回扫审计

> 导航: [[cache/panyue_agent_market_research_training_phrases/PHRASE_AUDIT|← LLM候选审计]] · [[cache/panyue_agent_market_research_training_phrases/FULL_REVIEW|统一评价结果]]

- seed accepted phrases: {metrics["seed_accepted_phrases"]}
- base occurrences: {metrics["base_occurrences"]}
- seed exact occurrences: {metrics["seed_occurrences"]}
- augmented occurrences: {metrics["augmented_occurrences"]}
- net new occurrences: {metrics["net_new_occurrences"]}

种子只提供原文逐字候选与跨语料支持证据；旧 asset_decision 作为审计来源保存，
不会直接成为本轮最终裁决。所有新增候选仍须经过统一类型评价和说明阶段。
"""
    _atomic_write_text(output_root / "SEED_SCAN_AUDIT.md", audit)
    return metrics
