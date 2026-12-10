#!/usr/bin/env python3
"""从冻结训练评价中提炼 L1 memory 候选。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from memory_learning import (
    DEFAULT_ERROR_ARM,
    DEFAULT_EVALUATION_ROOT,
    DEFAULT_OUTPUT_ROOT,
    MemoryLearnerConfig,
    learn_l1_memories,
)
from training_features import (
    DEFAULT_TRAINING_LLM_EXECUTOR,
    DEFAULT_TRAINING_LLM_MODEL,
    DEFAULT_TRAINING_LLM_REASONING_EFFORT,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="从冻结训练误差提炼可审计L1 memory")
    parser.add_argument("--evaluation-root", type=Path, default=DEFAULT_EVALUATION_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--arm", default=DEFAULT_ERROR_ARM)
    parser.add_argument("--llm-bin", default=DEFAULT_TRAINING_LLM_EXECUTOR)
    parser.add_argument("--llm-model", default=DEFAULT_TRAINING_LLM_MODEL)
    parser.add_argument(
        "--llm-reasoning-effort",
        default=DEFAULT_TRAINING_LLM_REASONING_EFFORT,
    )
    parser.add_argument("--llm-timeout", type=int, default=600)
    parser.add_argument("--llm-attempts", type=int, default=2)
    parser.add_argument("--force", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    result = learn_l1_memories(
        evaluation_root=args.evaluation_root.resolve(),
        output_root=args.output_root.resolve(),
        arm=args.arm,
        config=MemoryLearnerConfig(
            executable=args.llm_bin,
            model=args.llm_model,
            reasoning_effort=args.llm_reasoning_effort,
            timeout_seconds=args.llm_timeout,
            attempts=args.llm_attempts,
        ),
        force=args.force,
    )
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False, default=str, indent=2).encode("utf-8") + b"\n")
    return 0 if result["status"] == "valid" else 2


if __name__ == "__main__":
    raise SystemExit(main())
