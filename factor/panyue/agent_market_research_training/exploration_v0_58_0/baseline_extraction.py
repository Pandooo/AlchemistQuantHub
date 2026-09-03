#!/usr/bin/env python3
"""把 no-memory 两臂生成报告压缩为同版 ReportFeaturePack。"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime.cache_dir import resolve as resolve_cache_dir

try:
    from .baseline_generation import DEFAULT_OUTPUT_ROOT as DEFAULT_GENERATION_ROOT
    from .baseline_retrieval import DEFAULT_OUTPUT_ROOT as DEFAULT_RETRIEVAL_ROOT
    from .training_features import (
        PROMPT_PATH,
        PipelineConfig,
        QoderClient,
        QoderConfig,
        flatten_feature_packs,
        label_documents,
        prepare_corpus,
    )
except ImportError:  # 允许从 exploration/ 目录直接执行 CLI。
    from baseline_generation import DEFAULT_OUTPUT_ROOT as DEFAULT_GENERATION_ROOT
    from baseline_retrieval import DEFAULT_OUTPUT_ROOT as DEFAULT_RETRIEVAL_ROOT
    from training_features import (
        PROMPT_PATH,
        PipelineConfig,
        QoderClient,
        QoderConfig,
        flatten_feature_packs,
        label_documents,
        prepare_corpus,
    )

DEFAULT_OUTPUT_ROOT = resolve_cache_dir(
    "panyue", "agent", "market_research_training_r1_answer_features"
)
ANSWER_EXTRACTION_VERSION = "baseline_answer_feature_extraction.v1"


def _generated_documents(
    reports: pd.DataFrame, manifest: pd.Series
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for report in reports.to_dict(orient="records"):
        if report.get("status") != "valid":
            raise ValueError(f"生成 arm 未通过: {report.get('arm')}")
        arm = str(report["arm"])
        text = str(report["report"])
        rows.append(
            {
                "document_id": f"generated:{manifest['target_document_id']}:{arm}",
                "document_type": "generated",
                "source_root_id": arm,
                "title": f"no-memory baseline — {arm}",
                "subtitle": "",
                "uploader": "qodercli",
                "publish_ts": manifest["target_publish_ts"],
                "content_hash": str(report["report_hash"]),
                "content_text": text,
                "matrix_name": "generated_report",
                "matrix_as_of": manifest["target_publish_ts"],
                "ann_date": manifest["target_publish_ts"],
                "biz_date": manifest["target_publish_ts"],
                "text_source_policy": "generated_report_v1",
                "is_text_trainable": True,
                "unresolved_ref_count": 0,
            }
        )
    return pd.DataFrame(rows)


def extract_baseline_answer_features(
    *,
    generation_root: Path = DEFAULT_GENERATION_ROOT,
    retrieval_root: Path = DEFAULT_RETRIEVAL_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    qoder_config: QoderConfig | None = None,
    client: QoderClient | None = None,
    force: bool = False,
) -> dict[str, Any]:
    reports = pd.read_parquet(generation_root / "generated_reports.parquet")
    manifest = pd.read_parquet(retrieval_root / "run_manifest.parquet")
    if len(manifest) != 1:
        raise ValueError("retrieval run_manifest 必须只有一行")
    manifest_row = manifest.iloc[0]
    documents = _generated_documents(reports, manifest_row)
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
    originals, spans, chunks, dedup, prepare_audit = prepare_corpus(
        documents,
        blocks,
        config=PipelineConfig(),
    )
    existing_path = output_root / "feature_packs.parquet"
    existing = pd.read_parquet(existing_path) if existing_path.exists() else None
    writer = CacheWriter(
        "panyue",
        "agent",
        "market_research_training_r1_answer_features",
        root=output_root,
    )
    writer.write_indicator("original_documents", originals)
    writer.write_indicator("source_spans", spans)
    writer.write_indicator("retrieval_chunks", chunks)
    writer.write_indicator("dedup_clusters", dedup)

    def checkpoint(frame: pd.DataFrame) -> None:
        writer.write_indicator("feature_packs", frame)

    qoder_config = qoder_config or QoderConfig(workers=2)
    client = client or QoderClient(qoder_config)
    feature_packs, label_audit = label_documents(
        originals,
        spans,
        client=client,
        prompt_text=PROMPT_PATH.read_text(encoding="utf-8"),
        existing=existing,
        force=force,
        checkpoint=checkpoint,
    )
    feature_tables = flatten_feature_packs(feature_packs, originals)
    audit = pd.concat([prepare_audit, label_audit], ignore_index=True)
    writer.write_indicator("feature_packs", feature_packs)
    for name, frame in feature_tables.items():
        writer.write_indicator(name, frame)
    writer.write_indicator("feature_audit", audit)
    code_hash = hashlib.sha256(
        Path(__file__).read_bytes() + PROMPT_PATH.read_bytes()
    ).hexdigest()
    valid_count = int(feature_packs["status"].eq("valid").sum())
    meta_path = writer.finalize(
        version=ANSWER_EXTRACTION_VERSION,
        code_hash=code_hash,
        extra={
            "target_document_id": manifest_row["target_document_id"],
            "retrieval_snapshot": manifest_row["retrieval_snapshot"],
            "generated_arms": len(reports),
            "feature_pack_valid": valid_count,
        },
    )
    navigation = (
        "> 导航: "
        "[[cache/panyue_agent_market_research_training_r1_generation/meta|"
        "← 生成报告]] · "
        "[[cache/panyue_agent_market_research_training_r1_keyword_baseline/meta|"
        "PIT检索包]] · "
        "[[cache/panyue_corpus_agent_market_research_training_features/meta|"
        "目标FeaturePack]]\n\n"
    )
    meta_path.write_text(
        navigation + meta_path.read_text(encoding="utf-8"), encoding="utf-8"
    )
    return {
        "output_root": output_root,
        "documents": len(originals),
        "feature_pack_valid": valid_count,
        "feature_pack_failed": int(feature_packs["status"].eq("failed").sum()),
        "status_by_document": dict(
            zip(
                feature_packs["document_id"],
                feature_packs["status"],
                strict=True,
            )
        ),
        "attempts_by_document": dict(
            zip(
                feature_packs["document_id"],
                feature_packs["attempts"].astype(int),
                strict=True,
            )
        ),
    }
