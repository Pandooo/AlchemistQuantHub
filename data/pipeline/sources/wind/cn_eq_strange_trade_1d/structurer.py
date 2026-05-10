"""Wind cn_eq_strange_trade_1d — Structurer.

职责:
1. 读取 wind_import.py 导入后的原始 parquet (全量, 无年度分区)
2. 转换日期字段: s_strange_bgdate / s_strange_enddate (YYYYMMDD str → date)
3. 按 s_strange_enddate 年度分区写入 .cache/wind/cn_eq_strange_trade_1d/{year}.parquet
4. 返回统计摘要

主键语义说明:
    采用语义主键 (wind_code, s_strange_enddate, s_strange_tradername, s_variant_type)
    而非物理主键 OBJECT_ID。理由见 README.md §主键选择。

S_STRANGE_VOLUME 单位:
    万股 (Wind 原始单位), 不在此层做单位换算, 下游使用时须注意。
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# VARCHAR(8) YYYYMMDD 日期列 — 需转换为 date 类型
DATE_COLS = ["s_strange_bgdate", "s_strange_enddate"]

# 语义主键 (唯一约束)
SEMANTIC_PK = ["wind_code", "s_strange_enddate", "s_strange_tradername", "s_variant_type"]


def _convert_date_cols(df: pd.DataFrame) -> pd.DataFrame:
    """将 YYYYMMDD 字符串列转为 date 类型 (保留 NaT 而非报错)。"""
    for col in DATE_COLS:
        if col in df.columns:
            df[col] = pd.to_datetime(
                df[col].astype(str).str.strip(),
                format="%Y%m%d",
                errors="coerce",
            ).dt.date
    return df


def _extract_year(df: pd.DataFrame) -> pd.Series:
    """从 s_strange_enddate (已转 date) 提取年份 int。"""
    col = df["s_strange_enddate"]
    # 兼容 date 对象或 Timestamp
    if pd.api.types.is_object_dtype(col):
        # date 对象列
        return col.apply(lambda d: d.year if d is not None and not pd.isnull(d) else None)
    else:
        return pd.to_datetime(col, errors="coerce").dt.year


def structure(
    src: Path,
    cache_dir: Path,
    force: bool = False,
) -> dict:
    """按 ENDDATE 年度分区写入 parquet。

    Args:
        src: 原始 parquet 路径 (wind_import.py 导入产物, 全量单文件)
        cache_dir: .cache/wind/cn_eq_strange_trade_1d/
        force: True 则覆写已有年度文件

    Returns:
        dict: total_rows, partitions, year_min, year_max, duplicate_pk_count
    """
    logger.info(f"读取原始数据: {src}")
    df = pd.read_parquet(src)
    logger.info(f"原始行数: {len(df):,}, 列数: {len(df.columns)}")

    # 1. 日期转换
    df = _convert_date_cols(df)
    logger.info("日期转换完成 (s_strange_bgdate / s_strange_enddate → date)")

    # 2. 过滤无 ENDDATE 的行 (异常数据)
    null_enddate = df["s_strange_enddate"].isnull().sum() if "s_strange_enddate" in df.columns else 0
    if null_enddate:
        logger.warning(f"丢弃 ENDDATE 为空的行: {null_enddate}")
        df = df[df["s_strange_enddate"].notnull()].copy()

    # 3. 提取年度分区键
    df["_year"] = _extract_year(df).astype("Int64")

    # 4. 重复主键检查 (告警但不丢弃)
    dup_pk_count = 0
    pk_cols = [c for c in SEMANTIC_PK if c in df.columns]
    if len(pk_cols) == len(SEMANTIC_PK):
        dup_mask = df.duplicated(subset=pk_cols, keep=False)
        dup_pk_count = int(dup_mask.sum())
        if dup_pk_count:
            logger.warning(
                f"发现 {dup_pk_count} 行违反语义主键唯一约束 "
                f"{SEMANTIC_PK}. 保留全部行 (Wind OBJECT_ID 可区分)。"
            )

    # 5. 按年度分区写入
    cache_dir.mkdir(parents=True, exist_ok=True)
    years = sorted(df["_year"].dropna().unique().tolist())
    written_rows = 0
    written_partitions = 0

    for year in years:
        year_int = int(year)
        out_path = cache_dir / f"{year_int}.parquet"
        if out_path.exists() and not force:
            logger.info(f"跳过已有分区: {out_path.name}")
            continue

        part = df[df["_year"] == year].drop(columns=["_year"]).copy()
        part = part.sort_values(
            ["wind_code", "s_strange_enddate"],
            na_position="last",
        ).reset_index(drop=True)

        part.to_parquet(out_path, engine="pyarrow", compression="zstd", index=False)
        logger.info(f"写入 {out_path.name}: {len(part):,} 行")
        written_rows += len(part)
        written_partitions += 1

    return {
        "total_rows": written_rows,
        "partitions": written_partitions,
        "year_min": int(min(years)) if years else None,
        "year_max": int(max(years)) if years else None,
        "duplicate_pk_count": dup_pk_count,
    }
