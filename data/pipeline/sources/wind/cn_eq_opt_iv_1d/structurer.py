"""Wind cn_eq_opt_iv_1d — Structurer.

职责:
1. 读取 wind_import.py 导入后的原始年度 parquet (已按年导出, 无需拆分)
2. 字段重命名 (Wind 原字段名 → 本地语义名)
3. 类型转换: trade_dt → datetime, volatility_type → Int64
4. 校验主键唯一性 (trade_date, contract_id, vol_type, term)
5. 写入 .cache/wind/cn_eq_opt_iv_1d/{year}.parquet
6. 返回统计摘要 (供 CLI 展示 + 枚举记录)

目标 Schema:
    trade_date  datetime64[ns]  ← TRADE_DT 解析 YYYYMMDD
    contract_id str             ← CONTRACT_ID
    scode       str             ← S_INFO_SCCODE (JOIN gild opt_quote 的 trading_code)
    vol_type    Int64           ← VOLATILITY_TYPE
    term        str             ← TERM (保留原字符串, 下游自行解析)
    iv          float64         ← W_ANAL_UNDERLYINGIMPLIEDVOL
    apply_model str             ← APPLY_MODEL
    source1     str             ← SOURCE1

主键: (trade_date, contract_id, vol_type, term) — 同合约同日多种组合

注意:
- OBJECT_ID / OPDATE / OPMODE 已由 wind_export.py _post_process 剔除
- iv 字段单位尚未内网确认 (小数 or 百分比), structurer 不做 ÷100 转换
  下游使用时须先检查量纲 (若 mean > 1.0 则需 ÷100)
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# 语义主键 (唯一约束)
SEMANTIC_PK = ["trade_date", "contract_id", "vol_type", "term"]

# Wind 导出列名 → 本地语义列名 映射
RENAME_MAP = {
    "contract_id": "contract_id",           # 已小写, 无需改
    "s_info_sccode": "scode",
    "volatility_type": "vol_type",
    "term": "term",                          # 已小写, 无需改
    "w_anal_underlyingimpliedvol": "iv",
    "apply_model": "apply_model",            # 已小写, 无需改
    "source1": "source1",                    # 已小写, 无需改
    "trade_dt": "trade_date",
}

# 输出列顺序
OUTPUT_COLS = [
    "trade_date",
    "contract_id",
    "scode",
    "vol_type",
    "term",
    "iv",
    "apply_model",
    "source1",
]


def structure(
    src: Path,
    cache_dir: Path,
    year: int,
    force: bool = False,
) -> dict:
    """将单年度原始 parquet 写入标准缓存分区。

    Args:
        src: wind_import.py 导入后的原始年度 parquet 路径
             (路径形如 cn_eq_opt_iv_1d/YYYY.parquet)
        cache_dir: .cache/wind/cn_eq_opt_iv_1d/
        year: 年份 (int), 用于输出文件名
        force: True 则覆写已有分区文件

    Returns:
        dict: total_rows, year, duplicate_pk_count, iv_null_pct,
              vol_type_values, term_values, apply_model_values, source1_values,
              size_mb, skipped
    """
    out_path = cache_dir / f"{year}.parquet"
    if out_path.exists() and not force:
        logger.info(f"跳过已有分区: {out_path.name}")
        return {"total_rows": 0, "year": year, "skipped": True}

    logger.info(f"读取原始数据: {src}")
    df = pd.read_parquet(src)
    logger.info(f"原始行数: {len(df):,}, 列数: {len(df.columns)}")

    # 1. 重命名列 (只重命名实际存在的列)
    actual_rename = {k: v for k, v in RENAME_MAP.items() if k in df.columns}
    df = df.rename(columns=actual_rename)
    logger.info(f"字段重命名完成: {list(actual_rename.keys())} → {list(actual_rename.values())}")

    # 2. trade_date 确保为 datetime (wind_export._convert_dates 应已处理 TRADE_DT 后缀)
    if "trade_date" in df.columns and df["trade_date"].dtype == object:
        df["trade_date"] = pd.to_datetime(
            df["trade_date"].astype(str).str.strip(),
            format="%Y%m%d",
            errors="coerce",
        )
        logger.info("trade_date 已从字符串转换为 datetime")

    # 3. 过滤无 trade_date 的行
    if "trade_date" in df.columns:
        null_dt = df["trade_date"].isnull().sum()
        if null_dt:
            logger.warning(f"丢弃 trade_date 为空的行: {null_dt}")
            df = df[df["trade_date"].notnull()].copy()

    # 4. vol_type 转 Int64 (可空整数, 防止 float NaN 干扰主键)
    if "vol_type" in df.columns:
        df["vol_type"] = pd.to_numeric(df["vol_type"], errors="coerce").astype("Int64")

    # 5. 字符串列去除首尾空白
    for col in ["contract_id", "scode", "term", "apply_model", "source1"]:
        if col in df.columns and df[col].dtype == object:
            df[col] = df[col].str.strip()

    # 6. 重复主键检查 (告警但不丢弃)
    dup_pk_count = 0
    pk_cols = [c for c in SEMANTIC_PK if c in df.columns]
    if len(pk_cols) == len(SEMANTIC_PK):
        dup_mask = df.duplicated(subset=pk_cols, keep=False)
        dup_pk_count = int(dup_mask.sum())
        if dup_pk_count:
            logger.warning(
                f"发现 {dup_pk_count} 行违反语义主键唯一约束 "
                f"{SEMANTIC_PK}. 保留全部行 (下游按 trade_date 倒序取最新版本)。"
            )

    # 7. 排序
    sort_cols = [c for c in ["trade_date", "contract_id", "vol_type", "term"]
                 if c in df.columns]
    if sort_cols:
        df = df.sort_values(sort_cols, na_position="last").reset_index(drop=True)

    # 8. iv 字段统计 (用于数据质量日志和单位判断提示)
    iv_null_pct = 0.0
    if "iv" in df.columns:
        iv_null_pct = round(df["iv"].isnull().mean() * 100, 2)
        valid_iv = df["iv"].dropna()
        if not valid_iv.empty:
            iv_mean = float(valid_iv.mean())
            if iv_mean > 1.0:
                logger.warning(
                    f"iv 字段均值 {iv_mean:.4f} > 1.0, "
                    "可能是百分比形式 (如 25.34 表示 25.34% IV). "
                    "下游消费前请确认单位并决定是否 ÷100. "
                    "structurer 不自动转换以保留原始数据。"
                )
            else:
                logger.info(f"iv 字段均值 {iv_mean:.4f}, 疑似已是小数形式 (0.2534 = 25.34%)")

    # 9. 枚举值记录 (供 CLI 输出, 方便补 tables_option.md)
    def _enum_vals(col: str) -> list:
        if col not in df.columns:
            return []
        return sorted(df[col].dropna().unique().tolist())

    vol_type_values = _enum_vals("vol_type")
    term_values = _enum_vals("term")
    apply_model_values = _enum_vals("apply_model")
    source1_values = _enum_vals("source1")

    # 10. 列选择 (只保留目标 schema 列)
    out_cols = [c for c in OUTPUT_COLS if c in df.columns]
    df = df[out_cols]

    # 11. 写入
    cache_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_path, engine="pyarrow", compression="zstd", index=False)
    size_mb = out_path.stat().st_size / 1024 / 1024
    logger.info(f"写入 {out_path.name}: {len(df):,} 行, {size_mb:.1f} MB")

    return {
        "total_rows": len(df),
        "year": year,
        "skipped": False,
        "duplicate_pk_count": dup_pk_count,
        "iv_null_pct": iv_null_pct,
        "vol_type_values": [str(v) for v in vol_type_values],
        "term_values": [str(v) for v in term_values],
        "apply_model_values": [str(v) for v in apply_model_values],
        "source1_values": [str(v) for v in source1_values],
        "size_mb": round(size_mb, 1),
    }
