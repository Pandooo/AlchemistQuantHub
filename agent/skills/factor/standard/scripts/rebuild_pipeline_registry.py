#!/usr/bin/env python3
"""刷新 factor_standard 依赖到 StateIndex.

用法:
    .venv/bin/python3 agent/skills/factor/standard/scripts/rebuild_pipeline_registry.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="刷新 factor_standard 依赖到 StateIndex")
    parser.add_argument("--dry-run", action="store_true", help="(兼容) 仅显示扫描结果")
    parser.add_argument("--check", action="store_true", help="(兼容) 检查 StateIndex 依赖数据")
    args = parser.parse_args()

    from quant_core.state_index.scanner import scan_factor_standard
    from quant_core.state_index import query

    if not args.check and not args.dry_run:
        scan_factor_standard()

    entities = query.list_entities("factor_standard", with_deps=True, active_only=True)
    total_deps = sum(len(e.get("dependencies", [])) for e in entities)

    if args.check or args.dry_run:
        if entities:
            print(f"✅ StateIndex factor_standard 依赖就绪 ({len(entities)} 因子, {total_deps} 依赖)")
            return 0
        print("⚠️ StateIndex 中无 factor_standard 依赖数据")
        return 1

    print(f"✅ StateIndex factor_standard 依赖已刷新 ({len(entities)} 因子, {total_deps} 依赖)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
