#!/usr/bin/env python3
"""运行 CP2 no-memory 两臂报告生成。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from baseline_generation import (
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_RETRIEVAL_ROOT,
    DEFAULT_TRAINING_LLM_EXECUTOR,
    DEFAULT_TRAINING_LLM_MODEL,
    DEFAULT_TRAINING_LLM_REASONING_EFFORT,
    GenerationConfig,
    generate_baseline_reports,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="运行 no-memory 两臂报告生成")
    parser.add_argument(
        "--retrieval-root", type=Path, default=DEFAULT_RETRIEVAL_ROOT
    )
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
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
    parser.add_argument("--qoder-workers", type=int, default=2)
    parser.add_argument("--qoder-max-output-tokens", type=int, default=8_192)
    parser.add_argument("--force", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    result = generate_baseline_reports(
        retrieval_root=args.retrieval_root.resolve(),
        output_root=args.output_root.resolve(),
        config=GenerationConfig(
            executable=args.llm_bin,
            model=args.llm_model,
            reasoning_effort=args.llm_reasoning_effort,
            max_output_tokens=args.qoder_max_output_tokens,
            timeout_seconds=args.qoder_timeout,
            attempts=args.qoder_attempts,
            workers=args.qoder_workers,
        ),
        force=args.force,
    )
    sys.stdout.buffer.write(
        json.dumps(result, ensure_ascii=False, default=str, indent=2).encode("utf-8")
        + b"\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
