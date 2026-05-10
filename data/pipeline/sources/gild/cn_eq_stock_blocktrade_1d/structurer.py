"""cn_eq_stock_blocktrade_1d Structurer — 数据清洗和分片逻辑。"""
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

CACHE_ROOT = GILD_CACHE / "cn_eq_stock_blocktrade_1d"
PRIMARY_KEYS = ["secu_code", "trading_day", "serial_number"]

DATE_COLS = ["trading_day"]
FLOAT_COLS = [
    "turnover_price", "turnover_value", "turnover_volume",
    "pre_close_discount_rate", "close_discount_rate", "turnover_value_ratio",
]
INT_COLS = ["serial_number", "trading_type", "if_exclusive_trading",
            "buy_bo_code", "sell_bo_code"]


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
    df.columns = [to_snake_case(c) for c in df.columns]

    for col in DATE_COLS:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce").dt.date

    for col in FLOAT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    for col in INT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")

    # 主键去重
    before = len(df)
    key_cols = [k for k in PRIMARY_KEYS if k in df.columns]
    if key_cols:
        df = df.drop_duplicates(subset=key_cols, keep="last")
        if len(df) < before:
            logger.warning(f"主键去重: {before} → {len(df)} 行")

    return df


def save_by_year(df: pd.DataFrame) -> int:
    if df.empty:
        logger.warning("空 DataFrame，跳过写入")
        return 0

    if "trading_day" not in df.columns:
        logger.error("缺少 trading_day 字段")
        return 0

    df = df.copy()
    df["_year"] = pd.to_datetime(df["trading_day"]).dt.year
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
            "source": "cn_eq_stock_blocktrade_1d",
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
    rows = []
    if not CACHE_ROOT.exists():
        return rows
    for f in sorted(CACHE_ROOT.glob("*.parquet")):
        try:
            year = int(f.stem)
            df = pd.read_parquet(f, columns=["secu_code", "trading_day", "trading_type"])
            rows.append({
                "year": year,
                "rows": len(df),
                "size_mb": f"{f.stat().st_size / 1024 / 1024:.1f}",
                "min_date": str(df["trading_day"].min()),
                "max_date": str(df["trading_day"].max()),
                "secu_count": df["secu_code"].nunique(),
            })
        except Exception as e:
            rows.append({"year": f.stem, "error": str(e)})
    return rows
