#!/usr/bin/env python3
"""iFinD 指数基本信息 CLI。

用法:
    .venv/bin/python3 -m data_pipeline.sources.ifind.cn_eq_index.cli run [--force]
    .venv/bin/python3 -m data_pipeline.sources.ifind.cn_eq_index.cli status
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))


def cmd_run(args: argparse.Namespace) -> None:
    from data.pipeline.sources.ifind.cn_eq_index.pipeline import IndexBasicinfoPipeline

    pipeline = IndexBasicinfoPipeline()
    df = pipeline.run(force=args.force)
    print(f"\n完成: {len(df)} 只指数")
    if not df.empty:
        print(f"存储: {pipeline.parquet_path}")
        print(f"\n类别分布:")
        if "category" in df.columns:
            print(df["category"].value_counts().to_string())


def cmd_status(args: argparse.Namespace) -> None:
    from data.pipeline.sources.ifind.cn_eq_index.pipeline import IndexBasicinfoPipeline

    pipeline = IndexBasicinfoPipeline()
    path = pipeline.parquet_path

    if not path.exists():
        print("未找到缓存文件，请先执行 run")
        return

    import pandas as pd

    df = pd.read_parquet(path)
    size_mb = path.stat().st_size / 1024 / 1024

    print(f"文件: {path}")
    print(f"大小: {size_mb:.2f} MB")
    print(f"行数: {len(df)}")
    print(f"列数: {len(df.columns)}")
    print(f"列名: {', '.join(df.columns)}")

    dup = df.duplicated(subset=["thscode"], keep=False).sum()
    print(f"重复行: {dup}")

    if "category" in df.columns:
        print(f"\n类别分布:")
        print(df["category"].value_counts().to_string())

    if "publisher" in df.columns:
        print(f"\n发布机构 Top 10:")
        print(df["publisher"].value_counts().head(10).to_string())

    print(f"\n空值统计:")
    for col in df.columns:
        nulls = df[col].isna().sum()
        empty = (df[col] == "").sum() if df[col].dtype == object else 0
        total = nulls + empty
        if total > 0:
            print(f"  {col}: {total} ({total/len(df)*100:.1f}%)")


def main() -> None:
    parser = argparse.ArgumentParser(description="iFinD 指数基本信息管线")
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="执行 pipeline")
    p_run.add_argument("--force", action="store_true", help="强制全量重跑")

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
