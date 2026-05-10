#!/usr/bin/env python3
"""iFinD A股财务报表 CLI。

用法:
    # 三张表 + 报表附注 (完整)
    .venv/bin/python3 -m data_pipeline.sources.ifind.cn_eq_stock_fininfo.cli run

    # 仅三张表
    .venv/bin/python3 -m data_pipeline.sources.ifind.cn_eq_stock_fininfo.cli run --no-notes

    # 仅报表附注
    .venv/bin/python3 -m data_pipeline.sources.ifind.cn_eq_stock_fininfo.cli run --notes-only

    # 查看状态
    .venv/bin/python3 -m data_pipeline.sources.ifind.cn_eq_stock_fininfo.cli status
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))


def cmd_run(args: argparse.Namespace) -> None:
    from data.pipeline.sources.ifind.cn_eq_stock_fininfo.pipeline import FinfoPipeline

    pipeline = FinfoPipeline()

    if args.notes_only:
        pipeline.run_notes_only(force=args.force, max_empty=args.max_empty)
    elif args.no_notes:
        pipeline.run_statements_only(force=args.force, max_empty=args.max_empty)
    else:
        pipeline.run(include_notes=True, force=args.force, max_empty=args.max_empty)


def cmd_status(args: argparse.Namespace) -> None:
    from data.pipeline.sources.ifind.cn_eq_stock_fininfo.pipeline import FinfoPipeline

    pipeline = FinfoPipeline()
    storage = pipeline._storage()
    recognizer = pipeline._recognizer()

    status = storage.status()
    if not status:
        print("未找到缓存数据")
        return

    print(f"缓存目录: {pipeline.cache_dir}\n")
    for layer, info in status.items():
        print(f"  {layer:6s}: {info['files']:3d} files, {info['rows']:>8d} rows, {info['size_mb']:>8.1f} MB")
        if info["years"]:
            print(f"          years: {', '.join(info['years'])}")

    completed = recognizer.get_completed_dates()
    print(f"\n已完成日期切片: {len(completed)}")
    if recognizer.last_date:
        print(f"最后完成: {recognizer.last_date}")


def main() -> None:
    parser = argparse.ArgumentParser(description="iFinD A股财务报表管线")
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="执行 pipeline")
    p_run.add_argument("--force", action="store_true", help="强制全量重跑 (忽略检查点)")
    p_run.add_argument("--no-notes", action="store_true", help="不获取报表附注")
    p_run.add_argument("--notes-only", action="store_true", help="仅获取报表附注")
    p_run.add_argument("--max-empty", type=int, default=8, help="连续空日期阈值 (默认8)")

    sub.add_parser("status", help="查看数据状态")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.command == "run":
        cmd_run(args)
    elif args.command == "status":
        cmd_status(args)


if __name__ == "__main__":
    main()
