#!/usr/bin/env python3
"""iFinD 指数估值时序 CLI。

用法:
    .venv/bin/python3 -m data_pipeline.sources.ifind.cn_eq_index_valuation.cli run [--force]
    .venv/bin/python3 -m data_pipeline.sources.ifind.cn_eq_index_valuation.cli status
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))


def cmd_run(args: argparse.Namespace) -> None:
    from data.pipeline.sources.ifind.cn_eq_index_valuation.pipeline import IndexValuationPipeline

    pipeline = IndexValuationPipeline()
    df = pipeline.run(force=args.force)
    if not df.empty:
        print(f"\n完成: {len(df)} 行")
        print(f"覆盖: {df['trade_date'].min()} ~ {df['trade_date'].max()}")
        print(f"指数: {df['index_code'].unique().tolist()}")
        print(f"列名: {df.columns.tolist()}")
        print(f"\n空值统计:")
        for col in df.columns:
            nulls = df[col].isna().sum()
            if nulls > 0:
                print(f"  {col}: {nulls} ({nulls/len(df)*100:.1f}%)")
    else:
        print("未获取到任何数据")


def cmd_status(args: argparse.Namespace) -> None:
    import pandas as pd

    from data.pipeline.base.cache_path import IFIND_CACHE

    cache_dir = IFIND_CACHE / "cn_eq_index_valuation"

    if not cache_dir.exists():
        print("未找到缓存目录，请先执行 run")
        return

    parquets = sorted(cache_dir.glob("*.parquet"))
    if not parquets:
        print("缓存目录为空，请先执行 run")
        return

    total_rows = 0
    print(f"缓存目录: {cache_dir}")
    print(f"年份文件 ({len(parquets)} 个):")
    for fp in parquets:
        df = pd.read_parquet(fp)
        total_rows += len(df)
        size_kb = fp.stat().st_size / 1024
        print(f"  {fp.name}: {len(df)} 行 ({size_kb:.1f} KB)")

    # 汇总
    all_df = pd.concat([pd.read_parquet(fp) for fp in parquets], ignore_index=True)
    print(f"\n汇总: {total_rows} 行")
    print(f"时间: {all_df['trade_date'].min()} ~ {all_df['trade_date'].max()}")
    print(f"指数: {all_df['index_code'].unique().tolist()}")
    print(f"列名: {all_df.columns.tolist()}")

    print(f"\n空值统计:")
    for col in all_df.columns:
        nulls = all_df[col].isna().sum()
        pct = nulls / len(all_df) * 100 if len(all_df) > 0 else 0
        print(f"  {col}: {nulls} ({pct:.1f}%)")

    # Sanity check: 2010-12 月末
    try:
        row_2010 = all_df[all_df["trade_date"].str.startswith("2010-12")].tail(1)
        if not row_2010.empty:
            mv_2010 = row_2010["total_mv"].values[0]
            print(f"\nSanity: 2010-12月末 total_mv = {mv_2010:,.0f} 元 = {mv_2010/1e12:.2f} 万亿")
        row_2020 = all_df[all_df["trade_date"].str.startswith("2020-12")].tail(1)
        if not row_2020.empty:
            mv_2020 = row_2020["total_mv"].values[0]
            print(f"Sanity: 2020-12月末 total_mv = {mv_2020:,.0f} 元 = {mv_2020/1e12:.2f} 万亿")
    except Exception:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="iFinD 指数估值时序管线")
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="执行 pipeline (增量补齐缺失年份)")
    p_run.add_argument("--force", action="store_true", help="强制全量重拉所有年份")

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
