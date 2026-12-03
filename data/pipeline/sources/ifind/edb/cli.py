#!/usr/bin/env python3
"""iFinD EDB 宏观经济数据 CLI。

用法:
    .venv/bin/python3 -m data_pipeline.sources.ifind.edb.cli run [--force] [--group GROUP]
    .venv/bin/python3 -m data_pipeline.sources.ifind.edb.cli status [--group GROUP]
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))


def cmd_run(args: argparse.Namespace) -> None:
    from data.pipeline.sources.ifind.edb.pipeline import EdbDataPipeline

    pipeline = EdbDataPipeline()
    groups = [args.group] if args.group else None
    codes = [c.strip() for c in args.codes.split(",") if c.strip()] if getattr(args, "codes", None) else None
    stats = pipeline.run(force=args.force, groups=groups, codes=codes)

    print(f"\n完成: {len(stats)} 个指标组")
    for gname, count in stats.items():
        print(f"  {gname}: {count} 行")
        print(f"    → {pipeline.parquet_path(gname)}")


def cmd_status(args: argparse.Namespace) -> None:
    from data.pipeline.sources.ifind.edb.pipeline import EdbDataPipeline
    import pandas as pd

    pipeline = EdbDataPipeline()
    all_groups = pipeline.cfg.get("indicator_groups", {})

    print(f"缓存目录: {pipeline.cache_dir}")
    print()

    target_groups = {args.group: all_groups[args.group]} if args.group else all_groups

    for gname, gcfg in target_groups.items():
        path = pipeline.parquet_path(gname)
        enabled = "✅" if gcfg.get("enabled", True) else "⏸️"
        n_indicators = len(gcfg.get("indicators", []))

        if path.exists():
            df = pd.read_parquet(path)
            size_kb = path.stat().st_size / 1024
            codes = df["code"].nunique()
            date_min = df["date"].min()
            date_max = df["date"].max()
            dup = df.duplicated(subset=["code", "date"], keep=False).sum()

            print(f"{enabled} {gname} ({gcfg.get('name', '')}):")
            print(f"    配置: {n_indicators} 个指标")
            print(f"    文件: {path.name} ({size_kb:.0f} KB)")
            print(f"    行数: {len(df)}, 代码数: {codes}")
            print(f"    日期: {date_min} ~ {date_max}")
            print(f"    重复: {dup}")

            # 各代码数据量
            if args.group:
                print(f"    各指标行数:")
                for code, cnt in df.groupby("code").size().items():
                    name = df[df["code"] == code]["name"].iloc[0]
                    print(f"      {code} {name}: {cnt}")
        else:
            print(f"❌ {gname} ({gcfg.get('name', '')}): 未缓存 ({n_indicators} 指标待获取)")

    print()


def main() -> None:
    parser = argparse.ArgumentParser(description="iFinD EDB 宏观经济数据管线")
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="执行 pipeline")
    p_run.add_argument("--force", action="store_true", help="强制全量重跑")
    p_run.add_argument("--group", "-g", help="只运行指定的指标组")
    p_run.add_argument("--codes", help="只取这些指标代码 (逗号分隔; 仅增量模式)")

    p_status = sub.add_parser("status", help="查看数据状态")
    p_status.add_argument("--group", "-g", help="只查看指定的指标组")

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
