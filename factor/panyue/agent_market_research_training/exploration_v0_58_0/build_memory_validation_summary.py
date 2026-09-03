#!/usr/bin/env python3
"""固化冻结 memory 消融结果与生命周期决策。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from memory_validation_summary import (
    DEFAULT_EVALUATION_ROOT,
    DEFAULT_GENERATION_ROOT,
    DEFAULT_MEMORY_ROOT,
    DEFAULT_OUTPUT_ROOT,
    summarize_memory_validation,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="汇总冻结memory消融并生成生命周期决策")
    parser.add_argument("--evaluation-root", type=Path, default=DEFAULT_EVALUATION_ROOT)
    parser.add_argument("--memory-root", type=Path, default=DEFAULT_MEMORY_ROOT)
    parser.add_argument("--generation-root", type=Path, default=DEFAULT_GENERATION_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    return parser


def main() -> int:
    args = _parser().parse_args()
    result = summarize_memory_validation(
        evaluation_root=args.evaluation_root.resolve(),
        memory_root=args.memory_root.resolve(),
        generation_root=args.generation_root.resolve(),
        output_root=args.output_root.resolve(),
    )
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False, default=str, indent=2).encode("utf-8") + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
