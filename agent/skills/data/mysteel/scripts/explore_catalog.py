#!/usr/bin/env python3
"""Mysteel MDS API 全量指标目录拉取。

用法:
  .venv/bin/python3 skills/mysteel/scripts/explore_catalog.py              # 全量拉取
  .venv/bin/python3 skills/mysteel/scripts/explore_catalog.py --refresh    # 增量刷新
  .venv/bin/python3 skills/mysteel/scripts/explore_catalog.py --stats      # 仅统计

产出 (.data/raw/mysteel/_catalog/):
  catalog_full.parquet    — 全量指标元数据
  catalog_summary.json    — 统计摘要
  last_refresh.json       — 刷新时间戳
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

# 项目根目录
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import pandas as pd

from data.pipeline.base.cache_path import MYSTEEL_CACHE

CATALOG_DIR = MYSTEEL_CACHE / "_catalog"
CATALOG_PARQUET = CATALOG_DIR / "catalog_full.parquet"
SUMMARY_JSON = CATALOG_DIR / "catalog_summary.json"
REFRESH_JSON = CATALOG_DIR / "last_refresh.json"

# 统计用关键字段
STAT_FIELDS = [
    "BREED_NAME", "FREQUENCY_NAME", "DB_NAME", "PROVINCE_NAME",
    "METRIC_NAME", "SORT_NAME", "COUNTRY_NAME",
]


def build_summary(df: pd.DataFrame) -> dict:
    """从 DataFrame 构建统计摘要。"""
    summary: dict = {
        "total": len(df),
        "active": int((df.get("STATUS") == 1).sum()) if "STATUS" in df.columns else len(df),
        "inactive": int((df.get("STATUS") != 1).sum()) if "STATUS" in df.columns else 0,
        "refreshed_at": datetime.now().isoformat(),
    }

    for field in STAT_FIELDS:
        if field not in df.columns:
            continue
        vc = df[field].dropna().value_counts()
        if vc.empty:
            continue
        summary[field] = {str(k): int(v) for k, v in vc.head(30).items()}

    return summary


def print_summary(summary: dict) -> None:
    """输出人类可读的统计。"""
    print(f"\n{'='*60}")
    print(f"  Mysteel 指标目录统计")
    print(f"{'='*60}")
    print(f"  总指标数: {summary['total']}")
    print(f"  活跃 (STATUS=1): {summary.get('active', '?')}")
    print(f"  停维: {summary.get('inactive', '?')}")
    print(f"  刷新时间: {summary.get('refreshed_at', '?')}")

    for field in STAT_FIELDS:
        if field not in summary:
            continue
        dist = summary[field]
        print(f"\n  {field} 分布 (TOP 10):")
        for i, (name, count) in enumerate(dist.items()):
            if i >= 10:
                break
            print(f"    {name}: {count}")

    print(f"{'='*60}\n")


def do_fetch(page_size: int = 200) -> pd.DataFrame:
    """全量拉取指标目录。"""
    from data.pipeline.clients.mysteel_client import create_mysteel_mds_client

    client = create_mysteel_mds_client()
    items = client.fetch_catalog_all(page_size=page_size)

    if not items:
        print("⚠️ 未获取到任何指标，请检查 access_token 配置")
        return pd.DataFrame()

    df = pd.DataFrame(items)
    print(f"✅ 获取到 {len(df)} 个指标")
    return df


def main():
    parser = argparse.ArgumentParser(description="Mysteel 指标目录管理")
    parser.add_argument("--refresh", action="store_true", help="增量刷新")
    parser.add_argument("--stats", action="store_true", help="仅展示统计 (不拉取)")
    parser.add_argument("--page-size", type=int, default=200, help="每页条数")
    args = parser.parse_args()

    CATALOG_DIR.mkdir(parents=True, exist_ok=True)

    # 仅展示统计
    if args.stats:
        if SUMMARY_JSON.exists():
            summary = json.loads(SUMMARY_JSON.read_text(encoding="utf-8"))
            print_summary(summary)
        elif CATALOG_PARQUET.exists():
            df = pd.read_parquet(CATALOG_PARQUET)
            summary = build_summary(df)
            print_summary(summary)
        else:
            print("⚠️ 尚未拉取目录。请先运行: explore_catalog.py")
        return

    # 拉取
    print("正在拉取 Mysteel 全量指标目录...")
    df = do_fetch(page_size=args.page_size)
    if df.empty:
        return

    # 保存 parquet
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = pa.Table.from_pandas(df, preserve_index=False)
    meta = {
        b"source": b"mysteel_catalog",
        b"updated_at": datetime.now().isoformat().encode(),
        b"total": str(len(df)).encode(),
    }
    existing_meta = table.schema.metadata or {}
    table = table.replace_schema_metadata({**existing_meta, **meta})
    pq.write_table(table, CATALOG_PARQUET, compression="snappy")
    print(f"💾 已保存: {CATALOG_PARQUET} ({CATALOG_PARQUET.stat().st_size / 1024 / 1024:.1f} MB)")

    # 保存统计摘要
    summary = build_summary(df)
    SUMMARY_JSON.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 保存刷新时间
    REFRESH_JSON.write_text(
        json.dumps({"refreshed_at": datetime.now().isoformat()}, ensure_ascii=False),
        encoding="utf-8",
    )

    print_summary(summary)


if __name__ == "__main__":
    main()
