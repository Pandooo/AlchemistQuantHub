#!/usr/bin/env python3
"""记录经验引用到 citations.jsonl (append-only)。

Usage:
  .venv/bin/python3 agent/skills/strategy/experience/scripts/cite_experience.py \
    --entry "buffer_mechanism" --tag "buffer机制" \
    --strategy "sae_index_timing" --phase spec --user panyue
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
CITATIONS_PATH = ROOT / ".experience" / "citations.jsonl"


def cite(
    entry_file: str,
    tag: str,
    strategy: str,
    phase: str,
    user: str,
) -> dict:
    """追加一条引用记录到 citations.jsonl。"""
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "entry_file": entry_file,
        "tag": tag,
        "cited_by_strategy": strategy,
        "phase": phase,
        "user": user,
    }

    CITATIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CITATIONS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="记录经验引用到 citations.jsonl")
    parser.add_argument("--entry", required=True, help="被引用的 entry 文件名 (不含 .md)")
    parser.add_argument("--tag", required=True, help="经验标签")
    parser.add_argument("--strategy", required=True, help="引用经验的策略名")
    parser.add_argument("--phase", required=True, choices=["spec", "construct", "align"],
                        help="引用发生的阶段")
    parser.add_argument("--user", required=True, help="当前用户")
    args = parser.parse_args()

    record = cite(
        entry_file=args.entry,
        tag=args.tag,
        strategy=args.strategy,
        phase=args.phase,
        user=args.user,
    )

    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
