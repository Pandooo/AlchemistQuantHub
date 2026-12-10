#!/usr/bin/env python3
"""运行 answer FeaturePack 八段窄 schema 抽取。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from segmented_feature_extraction import (
    DEFAULT_GENERATION_ROOT,
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_RETRIEVAL_ROOT,
    DEFAULT_SOURCE_FEATURE_ROOT,
    DEFAULT_TARGET_OUTPUT_ROOT,
    extract_segmented_baseline_features,
)
from training_features import (
    DEFAULT_TRAINING_LLM_EXECUTOR,
    DEFAULT_TRAINING_LLM_MODEL,
    DEFAULT_TRAINING_LLM_REASONING_EFFORT,
    QoderConfig,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="运行八段窄schema FeaturePack抽取")
    parser.add_argument(
        "--generation-root", type=Path, default=DEFAULT_GENERATION_ROOT
    )
    parser.add_argument(
        "--retrieval-root", type=Path, default=DEFAULT_RETRIEVAL_ROOT
    )
    parser.add_argument("--output-root", type=Path)
    parser.add_argument(
        "--source-feature-root",
        type=Path,
        help="从已prepare的feature cache读取单篇目标报告",
    )
    parser.add_argument(
        "--source-document-id",
        help="与--source-feature-root同时提供，保留该目标document_id",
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
    parser.add_argument("--qoder-max-output-tokens", type=int, default=8_192)
    parser.add_argument("--force", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.source_feature_root is not None and args.source_document_id is None:
        raise SystemExit("--source-feature-root必须同时提供--source-document-id")
    output_root = args.output_root
    if output_root is None:
        output_root = (
            DEFAULT_TARGET_OUTPUT_ROOT
            if args.source_feature_root is not None
            else DEFAULT_OUTPUT_ROOT
        )
    result = extract_segmented_baseline_features(
        generation_root=args.generation_root.resolve(),
        retrieval_root=args.retrieval_root.resolve(),
        output_root=output_root.resolve(),
        qoder_config=QoderConfig(
            executable=args.llm_bin,
            model=args.llm_model,
            reasoning_effort=args.llm_reasoning_effort,
            max_output_tokens=args.qoder_max_output_tokens,
            timeout_seconds=args.qoder_timeout,
            attempts=args.qoder_attempts,
            workers=args.qoder_workers,
        ),
        force=args.force,
        source_feature_root=(
            (args.source_feature_root or DEFAULT_SOURCE_FEATURE_ROOT).resolve()
            if args.source_document_id is not None
            else None
        ),
        source_document_id=args.source_document_id,
    )
    sys.stdout.buffer.write(
        json.dumps(result, ensure_ascii=False, default=str, indent=2).encode("utf-8")
        + b"\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
