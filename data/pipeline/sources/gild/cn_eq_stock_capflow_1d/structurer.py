"""cn_eq_stock_capflow_1d Structurer — 数据清洗和分片逻辑。

职责:
  - 列名规范化 (已在 SQL 别名中定义为 snake_case, 此处做保险处理)
  - 日期字段类型转换
  - 数值字段类型规范化 (float64)
  - 主键去重 (secu_code, trading_day)
  - 按年分片写入 parquet (snappy 压缩)
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from common.cache_path import GILD_CACHE

logger = logging.getLogger(__name__)

CACHE_ROOT = GILD_CACHE / "cn_eq_stock_capflow_1d"
PRIMARY_KEYS = ["secu_code", "trading_day"]

DATE_COLS = ["trading_day"]

FLOAT_COLS = [
    "buy_value_s",  "sell_value_s",
    "buy_volume_s", "sell_volume_s",
    "buy_value_m",  "sell_value_m",
    "buy_volume_m", "sell_volume_m",
    "buy_value_l",  "sell_value_l",
    "buy_volume_l", "sell_volume_l",
    "buy_value_xl", "sell_value_xl",
    "buy_volume_xl","sell_volume_xl",
]


def to_snake_case(name: str) -> str:
    if not name:
        return name
    if "_" in name and name == name.lower():
        return name
    if name.isupper() or not any(c.islower() for c in name):
        return name.lower()
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    s = re.sub(r"([a-z\d])([A-Z])", r"\1_\2", s)
    return s.lower()


def clean_df(df: pd.DataFrame) -> pd.DataFrame:
    """清洗 DataFrame。"""
    # 列名规范化
    df.columns = [to_snake_case(c) for c in df.columns]

    # 日期字段
    for col in DATE_COLS:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce").dt.date

    # 数值字段
    for col in FLOAT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # 主键去重 (保留最后一条，防止 Oracle 分组聚合产生极罕见重复)
    before = len(df)
    key_cols = [k for k in PRIMARY_KEYS if k in df.columns]
    if key_cols:
        df = df.drop_duplicates(subset=key_cols, keep="last")
        after = len(df)
        if after < before:
            logger.warning(f"主键去重: {before} → {after} 行 (去除 {before - after} 条)")

    return df


def save_by_year(df: pd.DataFrame) -> int:
    """按年份分片写入 parquet (snappy 压缩)。返回写入年份数。"""
    if df.empty:
        logger.warning("空 DataFrame，跳过写入")
        return 0

    if "trading_day" not in df.columns:
        logger.error("缺少 trading_day 字段，无法分片")
        return 0

    df = df.copy()
    df["_year"] = pd.to_datetime(df["trading_day"]).dt.year
    years = sorted(df["_year"].dropna().unique().astype(int))

    CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    saved = 0

    for year in years:
        year_df = df[df["_year"] == year].drop(columns=["_year"])
        if year_df.empty:
            continue

        path = CACHE_ROOT / f"{year}.parquet"
        table = pa.Table.from_pandas(year_df, preserve_index=False)
        meta = {
            "source": "cn_eq_stock_capflow_1d",
            "year": str(year),
            "updated_at": datetime.now().isoformat(),
            "record_count": str(len(year_df)),
        }
        existing_meta = table.schema.metadata or {}
        merged = {
            **existing_meta,
            **{k.encode(): v.encode() for k, v in meta.items()},
        }
        table = table.replace_schema_metadata(merged)
        pq.write_table(table, path, compression="snappy")
        logger.info(f"写入: {path} ({len(year_df):,} 行)")
        saved += 1

    return saved


def get_cache_status() -> list[dict[str, Any]]:
    """读取本地缓存状态摘要。"""
    rows: list[dict[str, Any]] = []
    if not CACHE_ROOT.exists():
        return rows
    for f in sorted(CACHE_ROOT.glob("*.parquet")):
        try:
            year = int(f.stem)
            df = pd.read_parquet(f, columns=["secu_code", "trading_day"])
            rows.append({
                "year": year,
                "rows": len(df),
                "size_mb": f"{f.stat().st_size / 1024 / 1024:.1f}",
                "min_date": str(df["trading_day"].min()),
                "max_date": str(df["trading_day"].max()),
                "stock_count": df["secu_code"].nunique(),
            })
        except Exception as e:
            rows.append({"year": f.stem, "error": str(e)})
    return rows
