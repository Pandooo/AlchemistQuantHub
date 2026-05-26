#!/usr/bin/env python3
"""读取 citations.jsonl，按 entry 聚合输出引用统计。

3+ 引用输出晋升候选提示，5+ 强烈建议固化为 SKILL.md 检查项。
"""

from __future__ import annotations

import json
import argparse
from collections import Counter, defaultdict

from quant_core.experience import CitationLogger


def load_citations(logger: CitationLogger) -> list[dict]:
    if not logger.path.exists():
        return []
    records = []
    for line in logger.path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description="经验引用统计")
    parser.add_argument("--pipeline", default="auto-strategy-replicate", help="经验管线名")
    args = parser.parse_args()

    logger = CitationLogger(pipeline=args.pipeline)
    records = load_citations(logger)
    if not records:
        print("暂无引用记录。")
        return 0

    entry_counts: Counter[str] = Counter()
    entry_tags: dict[str, str] = {}
    entry_phases: dict[str, list[str]] = defaultdict(list)
    entry_strategies: dict[str, set[str]] = defaultdict(set)

    for r in records:
        key = r["entry_file"]
        entry_counts[key] += 1
        entry_tags[key] = r.get("tag", key)
        entry_phases[key].append(r.get("phase", "?"))
        entry_strategies[key].add(
            r.get("cited_by_strategy") or r.get("cited_by_factor", "?")
        )

    print(f"=== 经验引用统计 ({len(records)} 条记录, {len(entry_counts)} 个条目) ===\n")

    promotion_candidates: list[str] = []
    strong_candidates: list[str] = []

    for entry, count in entry_counts.most_common():
        tag = entry_tags[entry]
        strategies = ", ".join(sorted(entry_strategies[entry]))
        phases = ", ".join(sorted(set(entry_phases[entry])))
        marker = ""
        if count >= 5:
            marker = " ⚠️  强烈建议固化为 SKILL.md 检查项"
            strong_candidates.append(f"[{tag}] ({count} 次引用)")
        elif count >= 3:
            marker = " 📌 晋升候选"
            promotion_candidates.append(f"[{tag}] ({count} 次引用)")

        print(f"  [{tag}] × {count}{marker}")
        print(f"    策略: {strategies}")
        print(f"    阶段: {phases}")
        print()

    if strong_candidates:
        print("--- 强烈建议固化 (5+ 引用) ---")
        for c in strong_candidates:
            print(f"  {c}")
        print()

    if promotion_candidates:
        print("--- 晋升候选 (3+ 引用) ---")
        for c in promotion_candidates:
            print(f"  {c}")
        print()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
