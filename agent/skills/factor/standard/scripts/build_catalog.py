#!/usr/bin/env python3
"""扫描 standard code 域 (.data/factor/code/) 重建 StateIndex 实体索引.

用法:
    .venv/bin/python3 agent/skills/factor/standard/scripts/build_catalog.py [--json]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="扫描 standard code 域刷新 StateIndex")
    parser.add_argument("--json", action="store_true", help="输出 JSON 摘要")
    parser.add_argument("--check", action="store_true", help="(兼容旧接口) 检查 StateIndex 是否有数据")
    args = parser.parse_args()

    from quant_core.state_index.scanner import scan_factor_standard
    from quant_core.state_index import query

    if not args.check:
        scan_factor_standard()

    entities = query.list_entities("factor_standard", active_only=True)

    if args.check:
        if entities:
            print(f"✅ StateIndex factor_standard 已就绪 ({len(entities)} 因子)")
            return 0
        print("⚠️  StateIndex 中无 factor_standard 实体, 请运行不带 --check 重建")
        return 1

    print(f"✅ StateIndex factor_standard 已刷新 ({len(entities)} 因子)")
    if args.json:
        print(json.dumps(entities, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
