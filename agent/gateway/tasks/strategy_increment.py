"""strategy 标准包增量跑批 (gateway cron 每日 21:30 触发, 在 factor_increment 之后).

入口:
    python -m agent.gateway.tasks.strategy_increment           # 跑全部
    python -m agent.gateway.tasks.strategy_increment --dry-run # 仅打印计划
    python -m agent.gateway.tasks.strategy_increment --only MOMENTUM_HS300
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from agent.gateway.tasks._increment_base import run_all

logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="strategy 标准包增量跑批")
    parser.add_argument("--dry-run", action="store_true", help="仅打印计划, 不实际跑")
    parser.add_argument("--only", nargs="*", help="仅跑指定 strategy_code / name")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    summary = run_all("strategy", dry_run=args.dry_run, only=args.only)

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"\n=== strategy 增量跑批汇总 ===")
        print(f"总计: {summary['total']} / OK: {summary.get('ok', 0)} / "
              f"skipped: {summary.get('skipped', 0)} / failed: {summary.get('failed', 0)}")
        for r in summary["results"]:
            mark = "✅" if r.get("ok") else ("⊘" if r.get("skipped") else "❌")
            print(f"  {mark} {r['name']}: {r}")

    return 0 if summary.get("failed", 0) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
