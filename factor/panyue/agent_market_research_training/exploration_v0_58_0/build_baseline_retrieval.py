#!/usr/bin/env python3
"""构建 CP2 keyword/no-memory PIT 检索冒烟。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from baseline_retrieval import (
    DEFAULT_FEATURE_ROOT,
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_QUESTION,
    DEFAULT_TARGET_DOCUMENT_ID,
    build_keyword_baseline,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="构建 Agent 训练 CP2 keyword/no-memory PIT 检索包"
    )
    parser.add_argument("--feature-root", type=Path, default=DEFAULT_FEATURE_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--target-document-id", default=DEFAULT_TARGET_DOCUMENT_ID)
    parser.add_argument("--question", default=DEFAULT_QUESTION)
    return parser


def main() -> int:
    args = _parser().parse_args()
    result = build_keyword_baseline(
        feature_root=args.feature_root.resolve(),
        output_root=args.output_root.resolve(),
        target_document_id=args.target_document_id,
        question=args.question,
    )
    sys.stdout.buffer.write(
        json.dumps(result, ensure_ascii=False, default=str, indent=2).encode("utf-8")
        + b"\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
