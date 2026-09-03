#!/usr/bin/env python3
"""构建历史报告清洗结果、Qoder 八段标签和扁平特征集。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from training_features import (
    ARTICLE_MATRIX_NAME,
    DEFAULT_MATRIX_AS_OF,
    DEFAULT_MATRIX_ROOT,
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_PHRASE_ROOT,
    DEFAULT_TRAINING_LLM_EXECUTOR,
    DEFAULT_TRAINING_LLM_MODEL,
    DEFAULT_TRAINING_LLM_REASONING_EFFORT,
    PipelineConfig,
    QoderConfig,
    run_pipeline,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="从 MAC Article PIT matrix 构建文本与专业短语训练特征集"
    )
    parser.add_argument("--matrix-root", type=Path, default=DEFAULT_MATRIX_ROOT)
    parser.add_argument("--matrix-name", default=ARTICLE_MATRIX_NAME)
    parser.add_argument(
        "--matrix-as-of",
        default=DEFAULT_MATRIX_AS_OF,
        help="MatrixAdapter PIT 截面；默认冻结到首轮研究终点 2025-12-31",
    )
    parser.add_argument("--phrase-root", type=Path, default=DEFAULT_PHRASE_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument(
        "--skip-llm",
        action="store_true",
        help="只完成清洗、切片、去重候选和 split；FeaturePack 标记 pending",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="忽略同 hash/版本的既有合法 FeaturePack，强制重新调用 Qoder",
    )
    parser.add_argument("--max-documents", type=int)
    parser.add_argument(
        "--document-id",
        action="append",
        default=[],
        help="仅处理指定 document_id，可重复传入；已有全量输出时必须改用新 output-root",
    )
    parser.add_argument(
        "--llm-bin",
        "--qodercli-bin",
        dest="llm_bin",
        default=DEFAULT_TRAINING_LLM_EXECUTOR,
    )
    parser.add_argument(
        "--llm-model",
        "--qoder-model",
        dest="llm_model",
        default=DEFAULT_TRAINING_LLM_MODEL,
    )
    parser.add_argument(
        "--llm-reasoning-effort",
        default=DEFAULT_TRAINING_LLM_REASONING_EFFORT,
    )
    parser.add_argument("--qoder-timeout", type=int, default=600)
    parser.add_argument("--qoder-attempts", type=int, default=2)
    parser.add_argument("--qoder-workers", type=int, default=4)
    parser.add_argument("--qoder-max-output-tokens", type=int, default=16_384)
    parser.add_argument(
        "--label-sample-size",
        type=int,
        default=100,
        help="确定性分层机器预标规模；默认100，未选文档保持 pending",
    )
    parser.add_argument(
        "--label-all",
        action="store_true",
        help="对全部合格 canonical 文档调用 Qoder；覆盖 --label-sample-size",
    )
    parser.add_argument("--atomic-span-tokens", type=int, default=20)
    parser.add_argument("--chunk-tokens-min", type=int, default=200)
    parser.add_argument("--chunk-tokens-max", type=int, default=500)
    parser.add_argument("--chunk-overlap-tokens", type=int, default=30)
    parser.add_argument("--minimum-document-tokens", type=int, default=80)
    parser.add_argument("--near-dedup-hamming", type=int, default=3)
    parser.add_argument("--min-prior-years", type=int, default=3)
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.max_documents is not None and args.max_documents <= 0:
        raise ValueError("--max-documents 必须 > 0")
    if args.atomic_span_tokens <= 0:
        raise ValueError("--atomic-span-tokens 必须 > 0")
    if not 0 <= args.chunk_overlap_tokens < args.chunk_tokens_max:
        raise ValueError("--chunk-overlap-tokens 必须 >=0 且小于 chunk max")
    if not 0 < args.chunk_tokens_min <= args.chunk_tokens_max:
        raise ValueError("chunk min/max 必须满足 0 < min <= max")
    if args.qoder_attempts not in {1, 2}:
        raise ValueError("--qoder-attempts 当前只允许 1 或 2")
    if args.qoder_workers <= 0:
        raise ValueError("--qoder-workers 必须 > 0")
    if args.label_sample_size < 0:
        raise ValueError("--label-sample-size 必须 >= 0")

    result = run_pipeline(
        matrix_root=args.matrix_root.resolve(),
        matrix_name=args.matrix_name,
        matrix_as_of=args.matrix_as_of,
        phrase_root=args.phrase_root.resolve(),
        output_root=args.output_root.resolve(),
        pipeline_config=PipelineConfig(
            atomic_span_tokens=args.atomic_span_tokens,
            chunk_tokens_min=args.chunk_tokens_min,
            chunk_tokens_max=args.chunk_tokens_max,
            chunk_overlap_tokens=args.chunk_overlap_tokens,
            minimum_document_tokens=args.minimum_document_tokens,
            near_dedup_hamming=args.near_dedup_hamming,
            min_prior_years=args.min_prior_years,
        ),
        qoder_config=QoderConfig(
            executable=args.llm_bin,
            model=args.llm_model,
            reasoning_effort=args.llm_reasoning_effort,
            max_output_tokens=args.qoder_max_output_tokens,
            timeout_seconds=args.qoder_timeout,
            attempts=args.qoder_attempts,
            workers=args.qoder_workers,
        ),
        skip_llm=args.skip_llm,
        force=args.force,
        max_documents=args.max_documents,
        document_ids=set(args.document_id) or None,
        label_sample_size=None if args.label_all else args.label_sample_size,
    )
    payload = json.dumps(result, ensure_ascii=False, default=str, indent=2).encode(
        "utf-8"
    )
    sys.stdout.buffer.write(payload + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
