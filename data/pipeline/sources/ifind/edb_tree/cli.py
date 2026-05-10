#!/usr/bin/env python3
"""iFinD EDB 指标树 CLI。

用法:
    .venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli run [--force] [--category ID]
    .venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli status
    .venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli search KEYWORD
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))


def cmd_run(args: argparse.Namespace) -> None:
    from data.pipeline.sources.ifind.edb_tree.pipeline import EdbTreePipeline

    pipeline = EdbTreePipeline()
    categories = [args.category] if args.category else None
    stats = pipeline.run(force=args.force, categories=categories)

    print(f"\n完成: {len(stats)} 个分类")
    for cat_id, count in stats.items():
        print(f"  {cat_id}: {count} 个指标")
    print(f"  合计: {sum(stats.values())} 个指标")
    print(f"\n数据字典: {pipeline.readme_path}")


def cmd_status(args: argparse.Namespace) -> None:
    from data.pipeline.sources.ifind.edb_tree.pipeline import EdbTreePipeline

    pipeline = EdbTreePipeline()
    cache_dir = pipeline.cache_dir
    categories = pipeline.cfg.get("root_categories", {})

    print(f"缓存目录: {cache_dir}")
    print(f"数据字典: {pipeline.readme_path} {'✅' if pipeline.readme_path.exists() else '❌'}")
    print()

    total = 0
    for cat_id in categories:
        info = pipeline._cat_info(cat_id)
        cat_name = info["name"]
        dir_name = info["dir_name"]
        json_path = pipeline._json_path(cat_id)
        if json_path.exists():
            with open(json_path, encoding="utf-8") as f:
                data = json.load(f)
            count = data.get("total_indicators", 0)
            folders = data.get("total_folders", 0)
            ftime = data.get("fetch_time", "")[:19]
            size_kb = json_path.stat().st_size / 1024
            icon = "✅" if count > 0 else "⚠️"
            status = "" if count > 0 else " (空 — 需重跑)"
            print(f"  {icon} {cat_name} ({dir_name}): {count} 指标, {folders} 文件夹, {size_kb:.0f} KB, {ftime}{status}")
            total += count
        else:
            print(f"  ❌ {cat_name} ({dir_name}): 未缓存")

    print(f"\n合计: {total} 个指标")


def cmd_search(args: argparse.Namespace) -> None:
    from data.pipeline.sources.ifind.edb_tree.pipeline import EdbTreePipeline

    pipeline = EdbTreePipeline()
    results = pipeline.search(args.keyword)

    if not results:
        print(f"未找到匹配 '{args.keyword}' 的指标")
        return

    print(f"找到 {len(results)} 个匹配指标:")
    print()
    print(f"{'代码':<15} {'名称':<30} {'频率':>4} {'单位':>6} {'分类'}")
    print("-" * 80)
    for r in results[:50]:
        print(f"{r.get('code', ''):<15} {r.get('name', ''):<30} {r.get('frequency', ''):>4} {r.get('unit', ''):>6} {r.get('category', '')}")
    if len(results) > 50:
        print(f"... 还有 {len(results) - 50} 条结果")


def main() -> None:
    parser = argparse.ArgumentParser(description="iFinD EDB 指标树管线")
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="抓取 EDB 指标树")
    p_run.add_argument("--force", action="store_true", help="强制重跑，覆盖已有缓存")
    p_run.add_argument("--category", "-c", help="只抓取指定根分类 ID")

    sub.add_parser("status", help="查看缓存状态")

    p_search = sub.add_parser("search", help="搜索指标")
    p_search.add_argument("keyword", help="搜索关键词 (名称或代码)")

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
    elif args.command == "search":
        cmd_search(args)


if __name__ == "__main__":
    main()
