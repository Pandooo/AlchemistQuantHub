#!/usr/bin/env python3
"""运行专业短语统一评价与词典资产装配。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from professional_phrase_assets import run_phrase_asset_pipeline
from professional_phrases import DEFAULT_OUTPUT_ROOT, QoderPhraseConfig


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="评价短语候选并生成含义、适用与禁用边界"
    )
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--model", default="Kimi-K3")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--provider-attempts", type=int, default=3)
    parser.add_argument("--schema-attempts", type=int, default=2)
    parser.add_argument("--evaluation-batch-size", type=int, default=40)
    parser.add_argument("--description-batch-size", type=int, default=30)
    parser.add_argument("--force", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.workers <= 0:
        raise ValueError("--workers 必须 > 0")
    metrics = run_phrase_asset_pipeline(
        output_root=args.output_root.resolve(),
        evaluator_config=QoderPhraseConfig(
            model=args.model,
            workers=args.workers,
            timeout_seconds=args.timeout,
            max_output_tokens=8_192,
            provider_attempts=args.provider_attempts,
            schema_attempts=args.schema_attempts,
        ),
        evaluation_batch_size=args.evaluation_batch_size,
        description_batch_size=args.description_batch_size,
        force=args.force,
    )
    sys.stdout.buffer.write(
        json.dumps(metrics, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
