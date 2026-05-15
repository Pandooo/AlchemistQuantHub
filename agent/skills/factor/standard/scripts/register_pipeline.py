#!/usr/bin/env python3
"""把标准化因子注册到 data/pipeline/sources/factor_standard/registry.yaml.

CLI 薄壳 — 核心逻辑已上收到 quant_core.factor.standard_register。

用法:
    .venv/bin/python3 agent/skills/factor/standard/scripts/register_pipeline.py \\
        factor/standard/value/bp_mrq/v1/ \\
        --user lty \\
        --schedule "0 21 * * *"
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


def register(standard_path: Path, user: str, schedule: str = "0 21 * * *", *, dry_run: bool = False) -> dict:
    """兼容旧调用方 — 委派到 quant_core."""
    from quant_core.factor.standard_register import register_factor_to_pipeline
    return register_factor_to_pipeline(standard_path, user, schedule, dry_run=dry_run)


def main() -> int:
    parser = argparse.ArgumentParser(description="注册标准化因子到数据管线")
    parser.add_argument("standard_path", type=Path)
    parser.add_argument("--user", required=True)
    parser.add_argument("--schedule", default="0 21 * * *", help="cron 表达式 (默认每日 21:00)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        entry = register(args.standard_path, args.user, args.schedule, dry_run=args.dry_run)
    except (FileNotFoundError, ValueError) as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1
    if args.dry_run:
        print(json.dumps(entry, ensure_ascii=False, indent=2))
    else:
        print(f"✅ 已注册 {entry['factor_code']}")
        if not entry.get("incremental_ready"):
            print("⚠️  incremental_ready=false, schedule 字段已跳过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
