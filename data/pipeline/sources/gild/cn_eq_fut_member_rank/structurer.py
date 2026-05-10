"""cn_eq_fut_member_rank Structurer — 数据清洗和分片逻辑。

职责:
  - 列名规范化
  - 日期字段类型转换
  - 衍生字段: contract_root / long_short_ratio 聚合
  - 主键去重
  - 按年分片写入 parquet (明细层)
  - 可选: 输出聚合层 (合约×日期维度)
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

CACHE_ROOT = GILD_CACHE / "cn_eq_fut_member_rank"
PRIMARY_KEYS = ["contract_code", "trade_date", "member_name", "indicator_code"]

DATE_COLS = ["trade_date"]
FLOAT_COLS = ["volume", "volume_change"]
INT_COLS = ["rank", "indicator_code", "exchange_code"]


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


def _extract_contract_root(contract_code: pd.Series) -> pd.Series:
    """从合约代码提取品种根代码: IF2410 → IF。"""
    return contract_code.str.extract(r"^([A-Z]+)", expand=False)


def clean_df(df: pd.DataFrame) -> pd.DataFrame:
    """清洗 DataFrame。"""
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

    # 衍生: contract_root
    if "contract_code" in df.columns:
        df["contract_root"] = _extract_contract_root(df["contract_code"].astype(str))

    # 主键去重
    before = len(df)
    key_cols = [k for k in PRIMARY_KEYS if k in df.columns]
    if key_cols:
        df = df.drop_duplicates(subset=key_cols, keep="last")
        if len(df) < before:
            logger.warning(f"主键去重: {before} → {len(df)} 行")

    return df


def compute_long_short_agg(df: pd.DataFrame) -> pd.DataFrame:
    """计算合约×日期维度的多空聚合数据。

    输出字段:
      contract_code, contract_root, trade_date,
      long_top20_sum, short_top20_sum, long_short_ratio

    供 multidim_timing 策略直接使用。
    """
    if df.empty:
        return pd.DataFrame()

    required = {"contract_code", "trade_date", "indicator_code", "volume", "rank"}
    missing = required - set(df.columns)
    if missing:
        logger.warning(f"聚合缺少字段: {missing}")
        return pd.DataFrame()

    # 过滤前20名 (SQL已过滤但保险起见)
    df_top20 = df[df["rank"] <= 20].copy()

    # 多头: indicator_code=3
    long_df = (
        df_top20[df_top20["indicator_code"] == 3]
        .groupby(["contract_code", "trade_date"])["volume"]
        .sum()
        .reset_index()
        .rename(columns={"volume": "long_top20_sum"})
    )

    # 空头: indicator_code=4
    short_df = (
        df_top20[df_top20["indicator_code"] == 4]
        .groupby(["contract_code", "trade_date"])["volume"]
        .sum()
        .reset_index()
        .rename(columns={"volume": "short_top20_sum"})
    )

    agg = long_df.merge(short_df, on=["contract_code", "trade_date"], how="outer")
    agg["long_short_ratio"] = agg["long_top20_sum"] / agg["short_top20_sum"].replace(0, float("nan"))

    # 补充 contract_root
    if "contract_root" in df.columns:
        root_map = df[["contract_code", "contract_root"]].drop_duplicates()
        agg = agg.merge(root_map, on="contract_code", how="left")

    return agg.sort_values(["trade_date", "contract_code"]).reset_index(drop=True)


def save_by_year(df: pd.DataFrame, source_name: str = "cn_eq_fut_member_rank") -> int:
    """按年份分片写入明细层 parquet。"""
    if df.empty:
        logger.warning("空 DataFrame，跳过写入")
        return 0

    if "trade_date" not in df.columns:
        logger.error("缺少 trade_date 字段")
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
    rows = []
    if not CACHE_ROOT.exists():
        return rows
    for f in sorted(CACHE_ROOT.glob("*.parquet")):
        try:
            year = int(f.stem)
            df = pd.read_parquet(f, columns=["trade_date", "indicator_code"])
            n_long = (df["indicator_code"] == 3).sum() if "indicator_code" in df.columns else 0
            n_short = (df["indicator_code"] == 4).sum() if "indicator_code" in df.columns else 0
            rows.append({
                "year": year,
                "rows": len(df),
                "size_mb": f"{f.stat().st_size / 1024 / 1024:.1f}",
                "min_date": str(df["trade_date"].min()),
                "max_date": str(df["trade_date"].max()),
                "long_rows": int(n_long),
                "short_rows": int(n_short),
            })
        except Exception as e:
            rows.append({"year": f.stem, "error": str(e)})
    return rows
