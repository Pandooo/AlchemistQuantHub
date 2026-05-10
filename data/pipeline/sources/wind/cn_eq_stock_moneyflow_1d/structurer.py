"""Wind cn_eq_stock_moneyflow_1d — Structurer.

职责:
1. 读取 wind_import.py 导入后的原始年度 parquet (已按年导出, 无需拆分)
2. 校验主键唯一性 (wind_code + trade_dt)
3. 确保 trade_dt 为 datetime 类型 (wind_export.py _convert_dates 应已处理)
4. 写入 .cache/wind/cn_eq_stock_moneyflow_1d/{year}.parquet
5. 返回统计摘要

主键: (wind_code, trade_dt) — 每只股票每日一行

数据量参考: ~110万行/年 (Wind 官方字典标注 124.82万/年)
字段规模: 约 92 列 (Wind AShareMoneyFlow 全字段去掉内部管理列)

单位说明:
- BUY/SELL_VALUE_* 系列: 万元
- BUY/SELL_VOLUME_* 系列: 手 (非主动) 或 万股 (主动 *_ACT 系列, Wind 字典 #91-98)
  注意: *_ACT 量字段单位为"万股"而非"手", 下游使用时须注意
- TRADES_COUNT: 笔
- DIFF_* 系列: 同对应 VOLUME/VALUE 单位
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# 语义主键 (唯一约束)
SEMANTIC_PK = ["wind_code", "trade_dt"]


def structure(
    src: Path,
    cache_dir: Path,
    year: int,
    force: bool = False,
) -> dict:
    """将单年度原始 parquet 写入标准缓存分区。

    Args:
        src: wind_import.py 导入后的原始年度 parquet 路径
             (wind_export.py 按年导出, 路径形如 cn_eq_stock_moneyflow_1d/YYYY.parquet)
        cache_dir: .cache/wind/cn_eq_stock_moneyflow_1d/
        year: 年份 (int), 用于输出文件名
        force: True 则覆写已有分区文件

    Returns:
        dict: total_rows, year, duplicate_pk_count, act_null_pct_avg
    """
    out_path = cache_dir / f"{year}.parquet"
    if out_path.exists() and not force:
        logger.info(f"跳过已有分区: {out_path.name}")
        return {"total_rows": 0, "year": year, "skipped": True}

    logger.info(f"读取原始数据: {src}")
    df = pd.read_parquet(src)
    logger.info(f"原始行数: {len(df):,}, 列数: {len(df.columns)}")

    # 1. trade_dt 确保为 datetime (wind_export._convert_dates 应已处理)
    if "trade_dt" in df.columns and df["trade_dt"].dtype == object:
        df["trade_dt"] = pd.to_datetime(
            df["trade_dt"].astype(str).str.strip(),
            format="%Y%m%d",
            errors="coerce",
        )
        logger.info("trade_dt 已从字符串转换为 datetime")

    # 2. 过滤无 trade_dt 的行
    if "trade_dt" in df.columns:
        null_dt = df["trade_dt"].isnull().sum()
        if null_dt:
            logger.warning(f"丢弃 trade_dt 为空的行: {null_dt}")
            df = df[df["trade_dt"].notnull()].copy()

    # 3. 重复主键检查 (告警但不丢弃)
    dup_pk_count = 0
    pk_cols = [c for c in SEMANTIC_PK if c in df.columns]
    if len(pk_cols) == len(SEMANTIC_PK):
        dup_mask = df.duplicated(subset=pk_cols, keep=False)
        dup_pk_count = int(dup_mask.sum())
        if dup_pk_count:
            logger.warning(
                f"发现 {dup_pk_count} 行违反语义主键唯一约束 "
                f"{SEMANTIC_PK}. 保留全部行 (下游按 trade_dt 倒序取最新版本)。"
            )

    # 4. 排序
    sort_cols = [c for c in ["wind_code", "trade_dt"] if c in df.columns]
    if sort_cols:
        df = df.sort_values(sort_cols, na_position="last").reset_index(drop=True)

    # 5. 主动字段空值率统计 (用于数据质量日志)
    act_cols = [c for c in df.columns if c.endswith("_act")]
    act_null_pct_avg = 0.0
    if act_cols:
        act_null_pct_avg = round(df[act_cols].isnull().mean().mean() * 100, 2)

    # 6. 写入
    cache_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_path, engine="pyarrow", compression="zstd", index=False)
    size_mb = out_path.stat().st_size / 1024 / 1024
    logger.info(f"写入 {out_path.name}: {len(df):,} 行, {size_mb:.1f} MB")

    return {
        "total_rows": len(df),
        "year": year,
        "skipped": False,
        "duplicate_pk_count": dup_pk_count,
        "act_null_pct_avg": act_null_pct_avg,
        "size_mb": round(size_mb, 1),
    }
