#!/usr/bin/env python3
"""记录经验引用到 citations.jsonl (append-only)。

Usage:
  .venv/bin/python3 skills/experience/scripts/cite_experience.py \
    --entry "buffer_mechanism" --tag "buffer机制" \
    --factor "sae_index_timing" --phase spec --user panyue
"""

from __future__ import annotations

import argparse
import json

from quant_core.experience import CitationLogger


def main() -> int:
    parser = argparse.ArgumentParser(description="记录经验引用到 citations.jsonl")
    parser.add_argument("--entry", required=True, help="被引用的 entry 文件名 (不含 .md)")
    parser.add_argument("--tag", required=True, help="经验标签")
    parser.add_argument("--factor", "--strategy", required=True, dest="factor_name",
                        help="引用经验的因子/策略名")
    parser.add_argument("--phase", required=True, choices=["spec", "construct", "align"],
                        help="引用发生的阶段")
    parser.add_argument("--user", required=True, help="当前用户")
    parser.add_argument("--pipeline", default="auto-factor-replicate", help="经验管线名")
    args = parser.parse_args()

    logger = CitationLogger(pipeline=args.pipeline)
    record = logger.cite(
        entry_file=args.entry,
        tag=args.tag,
        factor_name=args.factor_name,
        phase=args.phase,
        user=args.user,
    )

    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
