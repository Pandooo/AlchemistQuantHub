#!/usr/bin/env python3
"""列出 strategy/standard 中需要补录 experience 的版本。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[5]
EXP_DIR = ROOT / ".data" / "experience"


def load_catalog() -> dict:
    """从 StateIndex 加载标准化策略索引."""
    from quant_core.state_index import query
    entities = query.list_entities("strategy_standard")
    strategies = [
        {
            "strategy_code": e.get("entity_code", ""),
            "name": e.get("entity_code", "").lower(),
            "category": e.get("category", ""),
            "version": e.get("version", ""),
            "standard_path": e.get("source_path", ""),
        }
        for e in entities
    ]
    return {"strategies": strategies}


def note_exists(
    strategy: str,
    version: str,
    user: str,
    pipeline: str = "auto-strategy-replicate",
) -> bool:
    """检查经验笔记是否存在。"""
    return (EXP_DIR / pipeline / user / "strategies" / f"{strategy}_{version}.md").exists()


def collect_targets(
    strategy_name: str | None,
    version: str | None,
    include_existing: bool,
    user: str = "panyue",
    pipeline: str = "auto-strategy-replicate",
) -> list[dict]:
    data = load_catalog()
    items: list[dict] = []
    for entry in data.get("strategies", []):
        name = str(entry.get("name", ""))
        if strategy_name and name != strategy_name:
            continue
        ver = str(entry.get("version", ""))
        if not ver:
            continue
        if version and ver != version:
            continue
        exists = note_exists(name, ver, user, pipeline)
        if exists and not include_existing:
            continue
        items.append(
            {
                "strategy": name,
                "version": ver,
                "status": "existing" if exists else "missing",
                "strategy_code": entry.get("strategy_code", ""),
                "category": entry.get("category", ""),
                "standard_path": entry.get("standard_path", ""),
            }
        )
    return items


def main() -> int:
    parser = argparse.ArgumentParser(description="列出需要补录 experience 的标准化策略版本。")
    parser.add_argument("--all", action="store_true", help="包含已有经验笔记的版本")
    parser.add_argument("--strategy", help="只查看指定策略")
    parser.add_argument("--version", help="只查看指定版本")
    parser.add_argument("--user", default="panyue", help="用户名")
    parser.add_argument("--pipeline", default="auto-strategy-replicate", help="经验管线名")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    targets = collect_targets(
        args.strategy,
        args.version,
        include_existing=args.all,
        user=args.user,
        pipeline=args.pipeline,
    )

    if args.json:
        print(json.dumps(targets, ensure_ascii=False, indent=2))
        return 0

    if not targets:
        print("未找到待补录目标。")
        return 0

    print("=== experience 批量补录目标 ===\n")
    for item in targets:
        print(f"[{item['status']}] {item['strategy']} / {item['version']}")
        if item["strategy_code"]:
            print(f"  strategy_code: {item['strategy_code']}")
        if item["standard_path"]:
            print(f"  standard_path: {item['standard_path']}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
