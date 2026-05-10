"""cn_eq_stock_toplist_1d Structurer — 全市场龙虎榜合并清洗 (v2.3)。

合并逻辑:
  1. 读取 {main_src}/{year}.parquet (主板原始, LC_7PercentChange, 无 board 列)
  2. 读取 {stib_src}/{year}.parquet (科创板原始, LC_STIBOpTradInfo+Atta, 无 board 列)
  3. 各加 board='main'/'stib' 列, 列名归一化 (科创 serial_number→serial_num 等)
  4. concat → 统一 schema → 写 .cache/gild/cn_eq_stock_toplist_1d/{year}.parquet

说明:
  - v2.3 合并后, 旧目录 .cache/gild/cn_eq_toplist_1d / cn_eq_stib_toplist_1d 已清理。
  - 重建合并表时, 用户需把 gild_import 产出的主板/科创板年度 parquet 分别放到两个临时目录,
    再调用 `cli merge --main-src /tmp/toplist_main --stib-src /tmp/toplist_stib`。

科创板缺字段 (stib 行填 pd.NA):
  investor_type, investor_type_name, type_code
  accu_buy_sum, accu_sale_sum, turnover_prop, total_buy_sale_sum
  change_pct, change_pct_offset, fluctuating_amplitude
  turnover_rate, buying_ratio, selling_ratio

主板缺字段 (main 行填 pd.NA):
  abnormal_type_des, abnormal_value, net_buy_sum, total_buy_sum, total_sale_sum
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from common.cache_path import GILD_CACHE

logger = logging.getLogger(__name__)

CACHE_ROOT = GILD_CACHE / "cn_eq_stock_toplist_1d"

PRIMARY_KEYS = ["board", "secu_code", "trading_day", "serial_num", "stat_type"]

DATE_COLS = ["trading_day", "trading_start_date"]

FLOAT_COLS = [
    # 共有
    "buy_sum", "sale_sum", "turnover_value", "turnover_volume",
    # main only
    "accu_buy_sum", "accu_sale_sum", "turnover_prop", "total_buy_sale_sum",
    "change_pct", "change_pct_offset", "fluctuating_amplitude",
    "turnover_rate", "buying_ratio", "selling_ratio",
    # stib only
    "abnormal_value", "net_buy_sum", "total_buy_sum", "total_sale_sum",
]

INT_COLS = [
    "serial_num", "abnormal_type", "stat_type",
    "investor_type", "bo_code", "broker_code",
]

# 科创板列名归一化映射
STIB_RENAME = {
    "serial_number":    "serial_num",
    "report_area":      "stat_type",
    "report_area_name": "stat_type_name",
}

# 统一列顺序
UNIFIED_COLUMNS = [
    "board", "secu_code", "secu_abbr", "exchange",
    "trading_day", "trading_start_date",
    "serial_num", "abnormal_type", "stat_type",
    "sales_dept_name", "bo_code", "broker_code", "broker_name",
    "buy_sum", "sale_sum",
    "turnover_value", "turnover_volume",
    "stat_type_name",
    # main only
    "type_code",
    "accu_buy_sum", "accu_sale_sum",
    "turnover_prop", "total_buy_sale_sum",
    "change_pct", "change_pct_offset", "fluctuating_amplitude",
    "turnover_rate", "buying_ratio", "selling_ratio",
    "investor_type", "investor_type_name",
    # stib only
    "abnormal_type_des", "abnormal_value",
    "net_buy_sum", "total_buy_sum", "total_sale_sum",
]


def _clean_types(df: pd.DataFrame) -> pd.DataFrame:
    for col in DATE_COLS:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce").dt.date
    for col in FLOAT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in INT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    return df


def _load_main(year: int, main_src: Path) -> pd.DataFrame:
    path = main_src / f"{year}.parquet"
    if not path.exists():
        logger.debug(f"主板源不存在: {path}")
        return pd.DataFrame()

    df = pd.read_parquet(path)

    # 已有 board 列时: 若包含 stib 数据 (历史合并版), 只取 main
    # 无 board 列时: 全量是主板原始数据
    if "board" in df.columns:
        df = df[df["board"] == "main"].copy()
    else:
        df = df.copy()

    df["board"] = "main"
    df = _clean_types(df)

    # 确保 stib-only 列存在 (填 NA)
    for col in ["abnormal_type_des", "abnormal_value", "net_buy_sum",
                "total_buy_sum", "total_sale_sum"]:
        if col not in df.columns:
            df[col] = pd.NA

    # 确保所有统一列存在
    for col in UNIFIED_COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA

    return df[UNIFIED_COLUMNS]


def _load_stib(year: int, stib_src: Path) -> pd.DataFrame:
    path = stib_src / f"{year}.parquet"
    if not path.exists():
        logger.debug(f"科创板源不存在: {path}")
        return pd.DataFrame()

    df = pd.read_parquet(path)

    # 已有 board 列 (历史合并版) → 取 stib; 无 board 则全量是科创原始
    if "board" in df.columns:
        df = df[df["board"] == "stib"].copy()
    else:
        df = df.copy()

    df["board"] = "stib"
    df = df.rename(columns=STIB_RENAME)
    df = _clean_types(df)

    # 确保 main-only 列存在 (填 NA)
    for col in ["type_code", "investor_type", "investor_type_name",
                "accu_buy_sum", "accu_sale_sum", "turnover_prop",
                "total_buy_sale_sum", "change_pct", "change_pct_offset",
                "fluctuating_amplitude", "turnover_rate", "buying_ratio", "selling_ratio"]:
        if col not in df.columns:
            df[col] = pd.NA

    # 确保所有统一列存在
    for col in UNIFIED_COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA

    return df[UNIFIED_COLUMNS]


def run_merge(
    main_src: Path,
    stib_src: Path,
    year_start: int = 1997,
    year_end: int | None = None,
) -> dict[str, Any]:
    """合并主板 + 科创板数据, 写入 cn_eq_stock_toplist_1d。

    Args:
        main_src: 主板 (LC_7PercentChange) 原始 parquet 目录, 要求 `{year}.parquet` 布局
        stib_src: 科创板 (LC_STIBOpTradInfo+Atta) 原始 parquet 目录, 同上

    Returns:
        dict with keys: years_written, total_rows, skipped_years
    """
    if year_end is None:
        year_end = datetime.now().year + 1

    main_src = Path(main_src)
    stib_src = Path(stib_src)
    if not main_src.exists() and not stib_src.exists():
        raise FileNotFoundError(
            f"主板源目录 {main_src} 与科创板源目录 {stib_src} 均不存在; "
            "请先 gild_import 上游 parquet 到这两个目录"
        )

    CACHE_ROOT.mkdir(parents=True, exist_ok=True)

    years_written = 0
    total_rows = 0
    skipped_years = []

    for year in range(year_start, year_end + 1):
        main_df = _load_main(year, main_src)
        stib_df = _load_stib(year, stib_src)

        if main_df.empty and stib_df.empty:
            skipped_years.append(year)
            continue

        parts = [df for df in [main_df, stib_df] if not df.empty]
        year_df = pd.concat(parts, ignore_index=True, sort=False)

        # 主键去重
        key_cols = [k for k in PRIMARY_KEYS if k in year_df.columns]
        before = len(year_df)
        year_df = year_df.drop_duplicates(subset=key_cols, keep="last")
        if len(year_df) < before:
            logger.warning(f"{year}: 主键去重 {before} → {len(year_df)} 行")

        # 统一列顺序
        for col in UNIFIED_COLUMNS:
            if col not in year_df.columns:
                year_df[col] = pd.NA
        year_df = year_df[UNIFIED_COLUMNS]

        path = CACHE_ROOT / f"{year}.parquet"
        table = pa.Table.from_pandas(year_df, preserve_index=False)
        board_counts = {}
        if "board" in year_df.columns:
            board_counts = year_df["board"].value_counts().to_dict()
        meta = {
            "source": "cn_eq_stock_toplist_1d v2.3 (main+stib merged)",
            "year": str(year),
            "updated_at": datetime.now().isoformat(),
            "record_count": str(len(year_df)),
            "main_rows": str(board_counts.get("main", 0)),
            "stib_rows": str(board_counts.get("stib", 0)),
        }
        existing_meta = table.schema.metadata or {}
        merged_meta = {**existing_meta, **{k.encode(): v.encode() for k, v in meta.items()}}
        table = table.replace_schema_metadata(merged_meta)
        pq.write_table(table, path, compression="snappy")

        n = len(year_df)
        total_rows += n
        years_written += 1
        board_str = " ".join(f"{k}={v:,}" for k, v in sorted(board_counts.items()))
        logger.info(f"写入 {year}.parquet: {n:,} 行 [{board_str}]")

    return {
        "years_written": years_written,
        "total_rows": total_rows,
        "skipped_years": skipped_years,
    }


def get_cache_status() -> list[dict[str, Any]]:
    rows = []
    if not CACHE_ROOT.exists():
        return rows
    for f in sorted(CACHE_ROOT.glob("*.parquet")):
        try:
            year = int(f.stem)
            df = pd.read_parquet(f, columns=["secu_code", "trading_day", "board"])
            board_counts = df["board"].value_counts().to_dict() if "board" in df.columns else {}
            rows.append({
                "year": year,
                "rows": len(df),
                "size_mb": f"{f.stat().st_size / 1024 / 1024:.1f}",
                "min_date": str(df["trading_day"].min()),
                "max_date": str(df["trading_day"].max()),
                "secu_count": df["secu_code"].nunique(),
                "main_rows": board_counts.get("main", 0),
                "stib_rows": board_counts.get("stib", 0),
            })
        except Exception as e:
            rows.append({"year": f.stem, "error": str(e)})
    return rows
