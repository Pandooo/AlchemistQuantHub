#!/usr/bin/env python3
"""将前100篇已通过短语逐字回扫到全量候选。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from professional_phrase_seed_scan import (
    DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_SEED_EVALUATION,
    run_seed_scan,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="用既有accepted原文词形增强全量专业短语候选"
    )
    parser.add_argument("--input-root", type=Path, default=DEFAULT_INPUT_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument(
        "--seed-evaluation",
        type=Path,
        default=DEFAULT_SEED_EVALUATION,
    )
    return parser


def main() -> int:
    args = _parser().parse_args()
    metrics = run_seed_scan(
        input_root=args.input_root.resolve(),
        output_root=args.output_root.resolve(),
        seed_evaluation_path=args.seed_evaluation.resolve(),
    )
    sys.stdout.buffer.write(
        json.dumps(metrics, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
