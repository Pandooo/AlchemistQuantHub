#!/usr/bin/env python3
"""运行历史报告专业短语候选抽取。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from professional_phrases import (
    DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_PROMPT_PATH,
    DEFAULT_SYSTEM_PROMPT_PATH,
    PhrasePipelineConfig,
    QoderPhraseConfig,
    read_canonical_documents,
    run_extraction,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="从 MAC canonical Article/Report 全量抽取专业短语候选"
    )
    parser.add_argument("--input-root", type=Path, default=DEFAULT_INPUT_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--model", required=True)
    parser.add_argument("--fallback-model")
    parser.add_argument("--prompt", type=Path, default=DEFAULT_PROMPT_PATH)
    parser.add_argument(
        "--system-prompt", type=Path, default=DEFAULT_SYSTEM_PROMPT_PATH
    )
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--fallback-workers", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--provider-attempts", type=int, default=3)
    parser.add_argument("--schema-attempts", type=int, default=2)
    parser.add_argument("--fallback-provider-attempts", type=int, default=2)
    parser.add_argument("--fallback-schema-attempts", type=int, default=1)
    parser.add_argument("--max-unit-chars", type=int, default=8_000)
    parser.add_argument("--batch-documents", type=int, default=5)
    parser.add_argument("--batch-chars", type=int, default=24_000)
    parser.add_argument("--candidate-limit", type=int, default=30)
    parser.add_argument("--max-documents", type=int)
    parser.add_argument("--force", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.workers <= 0 or args.fallback_workers <= 0:
        raise ValueError("workers 必须 > 0")
    if args.provider_attempts <= 0 or args.schema_attempts <= 0:
        raise ValueError("provider/schema attempts 必须 > 0")
    if args.max_documents is not None and args.max_documents <= 0:
        raise ValueError("--max-documents 必须 > 0")
    documents = read_canonical_documents(args.input_root.resolve())
    metrics = run_extraction(
        documents=documents,
        output_root=args.output_root.resolve(),
        pipeline_config=PhrasePipelineConfig(
            max_unit_chars=args.max_unit_chars,
            batch_documents=args.batch_documents,
            batch_chars=args.batch_chars,
            candidate_limit=args.candidate_limit,
        ),
        qoder_config=QoderPhraseConfig(
            model=args.model,
            workers=args.workers,
            timeout_seconds=args.timeout,
            provider_attempts=args.provider_attempts,
            schema_attempts=args.schema_attempts,
        ),
        fallback_qoder_config=(
            QoderPhraseConfig(
                model=args.fallback_model,
                workers=args.fallback_workers,
                timeout_seconds=args.timeout,
                provider_attempts=args.fallback_provider_attempts,
                schema_attempts=args.fallback_schema_attempts,
            )
            if args.fallback_model
            else None
        ),
        prompt_text=args.prompt.read_text(encoding="utf-8"),
        system_prompt=args.system_prompt.read_text(encoding="utf-8"),
        force=args.force,
        max_documents=args.max_documents,
    )
    sys.stdout.buffer.write(
        json.dumps(metrics, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
