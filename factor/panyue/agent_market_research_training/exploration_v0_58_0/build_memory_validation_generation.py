#!/usr/bin/env python3
"""生成冻结 no-memory / L1 validation memory 配对报告。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from baseline_generation import GenerationConfig
from memory_validation_generation import (
    DEFAULT_MEMORY_ROOT,
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_RETRIEVAL_ROOT,
    generate_memory_validation_reports,
)
from training_features import (
    DEFAULT_TRAINING_LLM_EXECUTOR,
    DEFAULT_TRAINING_LLM_MODEL,
    DEFAULT_TRAINING_LLM_REASONING_EFFORT,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="运行冻结L1 memory配对生成消融")
    parser.add_argument("--retrieval-root", type=Path, default=DEFAULT_RETRIEVAL_ROOT)
    parser.add_argument("--memory-root", type=Path, default=DEFAULT_MEMORY_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--llm-bin", default=DEFAULT_TRAINING_LLM_EXECUTOR)
    parser.add_argument("--llm-model", default=DEFAULT_TRAINING_LLM_MODEL)
    parser.add_argument(
        "--llm-reasoning-effort",
        default=DEFAULT_TRAINING_LLM_REASONING_EFFORT,
    )
    parser.add_argument("--llm-timeout", type=int, default=600)
    parser.add_argument("--llm-attempts", type=int, default=2)
    parser.add_argument("--llm-workers", type=int, default=2)
    parser.add_argument("--force", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    result = generate_memory_validation_reports(
        retrieval_root=args.retrieval_root.resolve(),
        memory_root=args.memory_root.resolve(),
        output_root=args.output_root.resolve(),
        config=GenerationConfig(
            executable=args.llm_bin,
            model=args.llm_model,
            reasoning_effort=args.llm_reasoning_effort,
            timeout_seconds=args.llm_timeout,
            attempts=args.llm_attempts,
            workers=args.llm_workers,
        ),
        force=args.force,
    )
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False, default=str, indent=2).encode("utf-8") + b"\n")
    return 0 if result["failed"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
