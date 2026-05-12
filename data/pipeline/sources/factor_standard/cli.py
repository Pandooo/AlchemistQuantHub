"""factor_standard 运维管线 CLI.

用法:
    python -m data.pipeline.sources.factor_standard.cli list
    python -m data.pipeline.sources.factor_standard.cli init ANALYST_FORECAST_BIAS
    python -m data.pipeline.sources.factor_standard.cli init ANALYST_FORECAST_BIAS --force
    python -m data.pipeline.sources.factor_standard.cli update ANALYST_FORECAST_BIAS
    python -m data.pipeline.sources.factor_standard.cli update-all
    python -m data.pipeline.sources.factor_standard.cli status [factor_code]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))


def _setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def main():
    _setup_logging()
    parser = argparse.ArgumentParser(description="factor_standard 运维管线 CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="列出 registry 全部因子")

    p_init = sub.add_parser("init", help="初始化单个因子 cache (跑 FactorRunner 完整区间)")
    p_init.add_argument("factor_code")
    p_init.add_argument("--start")
    p_init.add_argument("--end")
    p_init.add_argument("--force", action="store_true", help="cache 已存在时覆盖")

    p_upd = sub.add_parser("update", help="增量更新单因子")
    p_upd.add_argument("factor_code")

    sub.add_parser("update-all", help="批量增量更新全部因子")

    p_stat = sub.add_parser("status", help="查看 cache 状态")
    p_stat.add_argument("factor_code", nargs="?")

    args = parser.parse_args()

    from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
    pipeline = FactorStandardPipeline()

    if args.cmd == "list":
        for entry in pipeline.list_factors():
            print(f"  {entry.get('factor_code')} ({entry.get('name')}) → {entry.get('cache_dir')} [origin={entry.get('origin')}]")
    elif args.cmd == "init":
        result = pipeline.init_factor(args.factor_code, start=args.start, end=args.end, force=args.force)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "update":
        result = pipeline.update_factor(args.factor_code)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "update-all":
        result = pipeline.update_all()
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "status":
        result = pipeline.status(args.factor_code)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
