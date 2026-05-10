"""Wind cn_eq_opt_valuation_1d — Structurer.

职责:
1. 读取 wind_import.py 导入后的原始年度 parquet
2. 字段重命名 (Wind 原字段 → 本地语义, wind_code → trading_code 便于对齐 gild)
3. 类型转换: trade_dt → datetime, maturity_date → datetime, callput → Int64
4. 校验主键唯一性 (wind_code, trade_date)
5. 写入 .cache/wind/cn_eq_opt_valuation_1d/{year}.parquet
6. 返回统计摘要

目标 Schema (23 列):
    trade_date         datetime64[ns]  ← TRADE_DT
    wind_code          str             ← S_INFO_WINDCODE (主键一)
    sccode             str             ← S_INFO_SCCODE (期权系列 Wind 代码)
    name               str             ← S_INFO_NAME
    callput            Int64           ← S_INFO_CALLPUT (1=Call, 2=Put, 待内网确认)
    strike_price       float64         ← S_INFO_STRIKEPRICE
    maturity_date      datetime64[ns]  ← S_INFO_MATURITYDATE
    maturity_month     str             ← S_INFO_MONTH (YYYYMM)
    first_trade_date   datetime64[ns]  ← S_INFO_FTDATE
    last_trading_date  datetime64[ns]  ← S_INFO_LASTTRADINGDATE
    exercising_end     datetime64[ns]  ← S_INFO_EXERCISINGEND
    excode             str             ← S_INFO_EXCODE
    exname             str             ← S_INFO_EXNAME
    contract_unit      float64         ← S_INFO_COUNIT
    adj_sign           str             ← ADJ_SIGN
    iv                 float64         ← W_ANAL_UNDERLYINGIMPLIEDVOL
    theore_price       float64         ← THEORE_PRICE
    delta              float64         ← W_ANAL_DELTA
    gamma              float64         ← W_ANAL_GAMMA
    vega               float64         ← W_ANAL_VEGA
    theta              float64         ← W_ANAL_THETA
    rho                float64         ← W_ANAL_RHO

主键: (wind_code, trade_date)
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

SEMANTIC_PK = ["wind_code", "trade_date"]

RENAME_MAP = {
    "trade_dt": "trade_date",
    # wind_code 已由 wind_export._post_process 处理
}

DATE_COLS = [
    "trade_date",
    "maturity_date",
    "first_trade_date",
    "last_trading_date",
    "exercising_end",
]

FLOAT_COLS = [
    "strike_price", "contract_unit",
    "iv", "theore_price", "delta", "gamma", "vega", "theta", "rho",
]

OUTPUT_COLS = [
    "trade_date", "wind_code", "sccode", "name", "callput",
    "strike_price", "maturity_date", "maturity_month",
    "first_trade_date", "last_trading_date", "exercising_end",
    "excode", "exname", "contract_unit", "adj_sign",
    "iv", "theore_price", "delta", "gamma", "vega", "theta", "rho",
]


def structure(
    src: Path,
    cache_dir: Path,
    year: int,
    force: bool = False,
) -> dict:
    """将单年度原始 parquet 写入标准缓存分区。"""
    out_path = cache_dir / f"{year}.parquet"
    if out_path.exists() and not force:
        logger.info(f"跳过已有分区: {out_path.name}")
        return {"total_rows": 0, "year": year, "skipped": True}

    logger.info(f"读取原始数据: {src}")
    df = pd.read_parquet(src)
    logger.info(f"原始行数: {len(df):,}, 列数: {len(df.columns)}")

    # 1. 重命名列
    actual_rename = {k: v for k, v in RENAME_MAP.items() if k in df.columns}
    df = df.rename(columns=actual_rename)
    if actual_rename:
        logger.info(f"字段重命名: {actual_rename}")

    # 2. 日期列转 datetime (wind_export._convert_dates 可能已处理了 _dt/_date 后缀, 兜底再处理一次)
    for col in DATE_COLS:
        if col not in df.columns:
            continue
        if df[col].dtype == object:
            df[col] = pd.to_datetime(
                df[col].astype(str).str.strip(),
                format="%Y%m%d",
                errors="coerce",
            )
        elif not pd.api.types.is_datetime64_any_dtype(df[col]):
            df[col] = pd.to_datetime(df[col], errors="coerce")

    # 3. 过滤无 trade_date 的行
    if "trade_date" in df.columns:
        null_dt = df["trade_date"].isnull().sum()
        if null_dt:
            logger.warning(f"丢弃 trade_date 为空的行: {null_dt}")
            df = df[df["trade_date"].notnull()].copy()

    # 4. callput 转 Int64
    if "callput" in df.columns:
        df["callput"] = pd.to_numeric(df["callput"], errors="coerce").astype("Int64")

    # 5. 数值列转 float64
    for col in FLOAT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # 6. 字符串列 strip
    for col in ["wind_code", "sccode", "name", "maturity_month",
                "excode", "exname", "adj_sign"]:
        if col in df.columns and df[col].dtype == object:
            df[col] = df[col].str.strip()

    # 7. 主键重复检查
    dup_pk_count = 0
    pk_cols = [c for c in SEMANTIC_PK if c in df.columns]
    if len(pk_cols) == len(SEMANTIC_PK):
        dup_mask = df.duplicated(subset=pk_cols, keep=False)
        dup_pk_count = int(dup_mask.sum())
        if dup_pk_count:
            logger.warning(
                f"发现 {dup_pk_count} 行违反语义主键 {SEMANTIC_PK}. "
                "保留全部行, 下游若需唯一请 drop_duplicates(keep='last')。"
            )

    # 8. 排序
    sort_cols = [c for c in ["trade_date", "wind_code"] if c in df.columns]
    if sort_cols:
        df = df.sort_values(sort_cols, na_position="last").reset_index(drop=True)

    # 9. IV 单位提示 (Wind 中国期权 IV 通常为小数, 如 0.25 表示 25%)
    iv_null_pct = 0.0
    if "iv" in df.columns:
        iv_null_pct = round(df["iv"].isnull().mean() * 100, 2)
        valid_iv = df["iv"].dropna()
        if not valid_iv.empty:
            iv_mean = float(valid_iv.mean())
            if iv_mean > 1.0:
                logger.warning(
                    f"iv 字段均值 {iv_mean:.4f} > 1.0, 可能是百分比形式 (如 25.34 表示 25.34%). "
                    "structurer 不自动 ÷100, 下游消费前请确认单位。"
                )
            else:
                logger.info(f"iv 字段均值 {iv_mean:.4f}, 疑似已是小数形式")

    # 10. 列选择 (保留全部目标列, 丢多余列)
    out_cols = [c for c in OUTPUT_COLS if c in df.columns]
    df = df[out_cols]

    # 11. 写入
    cache_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_path, engine="pyarrow", compression="zstd", index=False)
    size_mb = out_path.stat().st_size / 1024 / 1024
    logger.info(f"写入 {out_path.name}: {len(df):,} 行, {size_mb:.1f} MB")

    # 枚举: callput 和 sccode
    callput_enum = df["callput"].dropna().unique().tolist() if "callput" in df.columns else []
    sccode_top10 = (
        df["sccode"].value_counts().head(10).to_dict() if "sccode" in df.columns else {}
    )

    return {
        "total_rows": len(df),
        "year": year,
        "skipped": False,
        "duplicate_pk_count": dup_pk_count,
        "iv_null_pct": iv_null_pct,
        "callput_enum": [int(v) for v in callput_enum],
        "sccode_top10": {str(k): int(v) for k, v in sccode_top10.items()},
        "size_mb": round(size_mb, 1),
    }
