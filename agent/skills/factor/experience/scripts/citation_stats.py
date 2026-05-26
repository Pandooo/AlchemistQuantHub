#!/usr/bin/env python3
"""读取 citations.jsonl，按 entry 聚合输出引用统计。

3+ 引用输出晋升候选提示，5+ 强烈建议固化为 SKILL.md 检查项。
"""

from __future__ import annotations

import json
import argparse
from collections import defaultdict

from quant_core.experience import CitationLogger


def load_records(logger: CitationLogger) -> list[dict]:
    """加载原始引用记录 (增强统计需要 phase/strategy 维度)。"""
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
    parser.add_argument("--pipeline", default="auto-factor-replicate", help="经验管线名")
    args = parser.parse_args()

    logger = CitationLogger(pipeline=args.pipeline)
    entry_counts = logger.stats()

    if not entry_counts:
        print("暂无引用记录。")
        return 0

    records = load_records(logger)
    entry_tags: dict[str, str] = {}
    entry_phases: dict[str, list[str]] = defaultdict(list)
    entry_factors: dict[str, set[str]] = defaultdict(set)

    for r in records:
        key = r.get("entry_file", "unknown")
        entry_tags[key] = r.get("tag", key)
        entry_phases[key].append(r.get("phase", "?"))
        cited_by = r.get("cited_by_factor") or r.get("cited_by_strategy", "?")
        entry_factors[key].add(cited_by)

    total_records = sum(entry_counts.values())
    print(f"=== 经验引用统计 ({total_records} 条记录, {len(entry_counts)} 个条目) ===\n")

    promotion_candidates: list[str] = []
    strong_candidates: list[str] = []

    for entry, count in sorted(entry_counts.items(), key=lambda x: -x[1]):
        tag = entry_tags.get(entry, entry)
        factors = ", ".join(sorted(entry_factors.get(entry, set())))
        phases = ", ".join(sorted(set(entry_phases.get(entry, []))))
        marker = ""
        if count >= 5:
            marker = " ⚠️  强烈建议固化为 SKILL.md 检查项"
            strong_candidates.append(f"[{tag}] ({count} 次引用)")
        elif count >= 3:
            marker = " 📌 晋升候选"
            promotion_candidates.append(f"[{tag}] ({count} 次引用)")

        print(f"  [{tag}] × {count}{marker}")
        print(f"    因子: {factors}")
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
