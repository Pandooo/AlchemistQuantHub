#!/usr/bin/env python3
"""运行首版 Evidence/Logic/Conflict 结构语义评价。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from semantic_evaluator import (
    DEFAULT_ANSWER_ROOT,
    DEFAULT_GENERATION_ROOT,
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_RETRIEVAL_ROOT,
    DEFAULT_TARGET_ROOT,
    JudgeConfig,
    evaluate_baseline_feature_packs,
)
from codex_text_runtime import (
    DEFAULT_TRAINING_LLM_EXECUTOR,
    DEFAULT_TRAINING_LLM_MODEL,
    DEFAULT_TRAINING_LLM_REASONING_EFFORT,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="运行结构语义30/50/20评价")
    parser.add_argument("--target-root", type=Path, default=DEFAULT_TARGET_ROOT)
    parser.add_argument("--answer-root", type=Path, default=DEFAULT_ANSWER_ROOT)
    parser.add_argument("--retrieval-root", type=Path, default=DEFAULT_RETRIEVAL_ROOT)
    parser.add_argument("--generation-root", type=Path, default=DEFAULT_GENERATION_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument(
        "--llm-bin",
        "--qodercli-bin",
        dest="llm_bin",
        default=DEFAULT_TRAINING_LLM_EXECUTOR,
    )
    parser.add_argument("--judge-model", default=DEFAULT_TRAINING_LLM_MODEL)
    parser.add_argument(
        "--judge-reasoning-effort",
        default=DEFAULT_TRAINING_LLM_REASONING_EFFORT,
    )
    parser.add_argument("--judge-timeout", type=int, default=450)
    parser.add_argument("--judge-attempts", type=int, default=2)
    parser.add_argument("--judge-workers", type=int, default=3)
    parser.add_argument("--judge-batch-size", type=int, default=30)
    parser.add_argument("--judge-max-output-tokens", type=int, default=8_192)
    parser.add_argument("--candidate-top-k", type=int, default=5)
    parser.add_argument("--candidate-reverse-top-k", type=int, default=2)
    parser.add_argument("--force", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    result = evaluate_baseline_feature_packs(
        target_root=args.target_root.resolve(),
        answer_root=args.answer_root.resolve(),
        retrieval_root=args.retrieval_root.resolve(),
        generation_root=args.generation_root.resolve(),
        output_root=args.output_root.resolve(),
        judge_config=JudgeConfig(
            executable=args.llm_bin,
            model=args.judge_model,
            reasoning_effort=args.judge_reasoning_effort,
            timeout_seconds=args.judge_timeout,
            attempts=args.judge_attempts,
            workers=args.judge_workers,
            batch_size=args.judge_batch_size,
            max_output_tokens=args.judge_max_output_tokens,
            candidate_top_k=args.candidate_top_k,
            candidate_reverse_top_k=args.candidate_reverse_top_k,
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
