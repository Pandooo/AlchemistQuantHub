"""cn_eq_opt_quote_1d Structurer — 数据清洗和分片逻辑。

职责:
  - 列名规范化 (to_snake_case)
  - 日期字段类型转换
  - 主键去重
  - 按年分片写入 parquet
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

CACHE_ROOT = GILD_CACHE / "cn_eq_opt_quote_1d"
PRIMARY_KEYS = ["trading_code", "trade_date"]

# 日期字段 — 转为 datetime.date
DATE_COLS = [
    "trade_date", "listing_date", "expiration_date",
    "last_trading_date", "delist_date",
]

# 数值字段 — 转为 float64
FLOAT_COLS = [
    "strike_price", "prev_settle", "open", "high", "low", "close", "settle",
    "volume", "turnover", "open_interest", "oi_change",
    "exercise_quantity", "implied_volatility",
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
    """清洗 DataFrame: 规范列名 + 类型转换 + 去重。"""
    # 列名规范化
    df.columns = [to_snake_case(c) for c in df.columns]

    # 日期字段转换
    for col in DATE_COLS:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce").dt.date

    # 数值字段类型
    for col in FLOAT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # 主键去重 (保留最后一条)
    before = len(df)
    key_cols = [k for k in PRIMARY_KEYS if k in df.columns]
    if key_cols:
        df = df.drop_duplicates(subset=key_cols, keep="last")
        if len(df) < before:
            logger.warning(f"主键去重: {before} → {len(df)} 行")

    return df


def save_by_year(df: pd.DataFrame, source_name: str = "cn_eq_opt_quote_1d") -> int:
    """按年份分片写入 parquet。返回写入文件数。"""
    if df.empty:
        logger.warning("空 DataFrame，跳过写入")
        return 0

    if "trade_date" not in df.columns:
        logger.error("缺少 trade_date 字段，无法按年分片")
        return 0

    df = df.copy()
    df["_year"] = pd.to_datetime(df["trade_date"]).dt.year
    years = sorted(df["_year"].dropna().unique().astype(int))

    saved = 0
    for year in years:
        year_df = df[df["_year"] == year].drop(columns=["_year"])
        if year_df.empty:
            continue

        path = CACHE_ROOT / f"{year}.parquet"
        CACHE_ROOT.mkdir(parents=True, exist_ok=True)

        table = pa.Table.from_pandas(year_df, preserve_index=False)
        meta = {
            "source": source_name,
            "year": str(year),
            "updated_at": datetime.now().isoformat(),
            "record_count": str(len(year_df)),
        }
        existing_meta = table.schema.metadata or {}
        merged = {**existing_meta, **{k.encode(): v.encode() for k, v in meta.items()}}
        table = table.replace_schema_metadata(merged)

        pq.write_table(table, path, compression="snappy")
        logger.info(f"写入: {path} ({len(year_df)} 行)")
        saved += 1

    return saved


def get_cache_status() -> list[dict[str, Any]]:
    """返回当前缓存状态。"""
    rows = []
    if not CACHE_ROOT.exists():
        return rows
    for f in sorted(CACHE_ROOT.glob("*.parquet")):
        try:
            year = int(f.stem)
            df = pd.read_parquet(f, columns=["trade_date"])
            rows.append({
                "year": year,
                "rows": len(df),
                "size_mb": f"{f.stat().st_size / 1024 / 1024:.1f}",
                "min_date": str(df["trade_date"].min()),
                "max_date": str(df["trade_date"].max()),
            })
        except Exception as e:
            rows.append({"year": f.stem, "error": str(e)})
    return rows
