#!/usr/bin/env python3
"""MKT 库通用一键导出脚本（自包含，单文件部署，参考 gild_export.py 架构）。

将此文件复制到 MKT Oracle 库 (10.70.13.71:1521/rsdb) 可达的环境中执行。
Oracle → parquet (zstd) → tar.gz → ≤48MB 分片 → 邮件搬运 → 本地
`agent/skills/data/mkt/scripts/mkt_import.py` 归档。

支持多数据集注册 (DATASETS dict), 后续 MKT 库新增表只需在 DATASETS 注册并补 SQL 即可。
当前注册:
  - rsk:      MKT.T_BARRA_CNE5S_LOCALID_RSK  (Barra CNE5 风险因子, 28 列)
  - dret:     MKT.T_BARRA_CNE5_LOCALID_DRET  (Barra CNE5 因子收益, 7 列, ⚠️ 源端仅 2000~2001 已弃用)
  - edbinfo:  MKT.EDBINFO 指标字典全量 (snapshot; ★ EDB=宏观/产业数据第一优先级源 2026-07-07)
  - edbdata:  MKT.EDBDATA 全量指标值 (by_year 1952 起; 选择性下沉 matrix 构建阶段 —
              2026-07-07 用户决策: 全量拉取替代按需超集, 避免重复搬运)

依赖: pip install oracledb sqlalchemy pandas pyarrow

用法:
    python3 mkt_export.py --list
    python3 mkt_export.py --only rsk
    python3 mkt_export.py --year-start 2010 --year-end 2026
    python3 mkt_export.py --dry-run --only rsk
    python3 mkt_export.py --only rsk --force-years 2017 2021   # 紧急重搬指定年
    python3 mkt_export.py --only rsk --quarterly               # 按季度分块(防中断)

    # 增量模式 — 仅导出最近 N 天 (默认 10):
    python3 mkt_export.py --incremental
    python3 mkt_export.py -i 30                                 # 全部数据集 30 天增量
    python3 mkt_export.py -i 30 --only rsk                      # 仅 rsk
    # 注: V_DATE VARCHAR2(10), 走 REPLACE(V_DATE, '-', '') >= TO_CHAR(SYSDATE-N,'YYYYMMDD')
    #     兼容 'YYYY-MM-DD' / 'YYYYMMDD' 两种格式; 增量模式自动禁用 quarterly

2026-04-23 修订:
- 按**季度**分块查询 (--quarterly, 默认启用): 单次 session 失败仅影响 1 季度
- 每年导出后**自动完整性校验**: trade_date 天数 < 200 / 起止未跨 10 个月 → 警告并移至 .FAILED_coverage
- 原子性写入: {year}.parquet.tmp → 校验通过后 rename
- --force-years: 强制重搬指定年份 (覆盖现有文件, 紧急修复场景)

2026-04-28 修订:
- 重命名 mkt_barra_cne5_export.py → mkt_export.py, 升级为 MKT 库通用导出入口
- OUTPUT_DIR / STAGING_DIR 改为 mkt_packages / mkt_staging (与 gild_packages 风格一致)
- 后续新增 MKT 表在 DATASETS 注册 + 补 SQL 函数即可, 不再单建脚本
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tarfile
import time
import traceback
from datetime import datetime
from pathlib import Path

import pandas as pd

# =============================================================================
# 配置区
# =============================================================================
ORACLE_CLIENT_DIR = None  # 如需指定 Instant Client: "/path/to/oracle/client"

# MKT 数据库连接 (Oracle 11.x)
CONN_STR = (
    "oracle+oracledb://mkt:mkt_gskluuju1113@"
    "(DESCRIPTION="
    "(ADDRESS=(PROTOCOL=TCP)(HOST = 10.70.13.71)(PORT = 1521))"
    "(CONNECT_DATA=(SERVER=DEDICATED)(SERVICE_NAME=rsdb)))"
)


YEAR_END = datetime.now().year + 1

OUTPUT_DIR = Path("./mkt_packages")
STAGING_DIR = Path("./mkt_staging")

_INCR_META: dict[str, dict] = {}  # 增量元数据 (export_incremental 填充, create_manifest 读取)
MAX_MB = 48  # 每个邮件分片上限 (留 headroom)

# 导出时剔除的管理字段
MKT_DROP_COLS = {"OBJECT_ID", "OPDATE", "OPMODE", "ENTRYTIME", "UPDATETIME"}

# 日期列手动指定 (MKT 库: V_DATE VARCHAR2(10) 形如 'YYYY-MM-DD'/'YYYYMMDD')
DATE_COL_NAMES = {"V_DATE"}

# SIZE_ 是 Oracle 保留字规避命名, 导出后重命名为 size
RENAME_COLS = {
    "size_": "size",
    "v_zqdm": "trade_code",   # Barra 表主键
    "v_date": "trade_date",   # Barra 表日期
}


# =============================================================================
# SQL 定义 (支持按年/按季度范围)
# =============================================================================
# 季度月份区间 (用于 SUBSTR V_DATE 1-6 位匹配 'YYYYMM')
QUARTER_MONTHS = {
    1: ["01", "02", "03"],
    2: ["04", "05", "06"],
    3: ["07", "08", "09"],
    4: ["10", "11", "12"],
}


def _sql_rsk():
    """风险因子表 (暴露 + 预测/历史 Beta + 特质风险/总风险)。

    主键: V_ZQDM + V_DATE + ESTU
    量级: ~5000 只/日 * ~28 列 → 年约 100~200 MB parquet (zstd)

    v2 (2026-04-23): 支持按年或按季度过滤, 避免大批量 chunk fetch 中途断连
    """
    return """
SELECT V_DATE, BARRID, SED_CUS, LOCID, NAME,
       HBETA, PBETA, SRISK, TRISK,
       COUNTRY,
       BETA, MOMENTUM, SIZE_, EARNYILD, RESVOL, GROWTH,
       BTOP, LEVERAGE, LIQUIDTY, SIZENL,
       INDNAME, IND, PRICE, CAPITALIZATION, YLD, ESTU,
       ISOCURR, INTRA_MONTH_ADDITION, V_ZQDM
FROM MKT.T_BARRA_CNE5S_LOCALID_RSK
WHERE SUBSTR(V_DATE, 1, 4) = :year
ORDER BY V_DATE, V_ZQDM, ESTU"""


def _sql_rsk_quarter():
    """季度粒度: WHERE SUBSTR(V_DATE, 1, 6) IN ('YYYYMM1','YYYYMM2','YYYYMM3')."""
    return """
SELECT V_DATE, BARRID, SED_CUS, LOCID, NAME,
       HBETA, PBETA, SRISK, TRISK,
       COUNTRY,
       BETA, MOMENTUM, SIZE_, EARNYILD, RESVOL, GROWTH,
       BTOP, LEVERAGE, LIQUIDTY, SIZENL,
       INDNAME, IND, PRICE, CAPITALIZATION, YLD, ESTU,
       ISOCURR, INTRA_MONTH_ADDITION, V_ZQDM
FROM MKT.T_BARRA_CNE5S_LOCALID_RSK
WHERE SUBSTR(V_DATE, 1, 6) IN (:m1, :m2, :m3)
ORDER BY V_DATE, V_ZQDM, ESTU"""


def _sql_dret():
    """每日个股因子收益 / 残差 (字段 RETURN 是 VARCHAR10, 后处理转 float)。"""
    return """
SELECT V_DATE, BARRID, SED_CUS, LOCID, NAME, RETURN, V_ZQDM
FROM MKT.T_BARRA_CNE5_LOCALID_DRET
WHERE SUBSTR(V_DATE, 1, 4) = :year
ORDER BY V_DATE, V_ZQDM"""


def _sql_dret_quarter():
    """DRET 季度粒度."""
    return """
SELECT V_DATE, BARRID, SED_CUS, LOCID, NAME, RETURN, V_ZQDM
FROM MKT.T_BARRA_CNE5_LOCALID_DRET
WHERE SUBSTR(V_DATE, 1, 6) IN (:m1, :m2, :m3)
ORDER BY V_DATE, V_ZQDM"""


def _sql_edbinfo():
    """EDB 指标字典全量 (MKT.EDBINFO, 5 列小表).

    REMARK 标记来源+频率: WIND / WIND_D / WIND_W / WIND_Q / *_停更 / FRED / IFIND。
    ★ EDB 是项目宏观与产业数据的第一优先级源 (2026-07-07 确立), 字典全量落地供本地检索。
    """
    return """
SELECT TRADE_CODE, SEC_NAME, UNIT, REMARK, CATEGORY_ID
FROM MKT.EDBINFO
ORDER BY TRADE_CODE"""


def _sql_edbdata():
    """EDB 全量指标值 (MKT.EDBDATA, 3 列窄表, 按年分块).

    2026-07-07 用户决策: EDB 直接拉全量, 选择性下沉到 matrix 构建阶段 —
    避免每个新宏观/产业需求都重复搬运 (原 edb_macro_price CPI/PPI 超集模式废弃)。
    DT VARCHAR2 'yyyymmdd' → 别名 TRADE_DATE 复用年度分块/增量/覆盖校验基建。
    混频注意: 月/季/年频指标每年仅 1~12 行, 属正常 (min_days_per_year=1)。
    """
    return """
SELECT TRADE_CODE, DT AS TRADE_DATE, N_CLOSE
FROM MKT.EDBDATA
WHERE SUBSTR(DT, 1, 4) = :year
ORDER BY TRADE_CODE, DT"""


def _sql_edbdata_quarter():
    """EDBDATA 季度粒度分块 (防大年份单次 session 断连)."""
    return """
SELECT TRADE_CODE, DT AS TRADE_DATE, N_CLOSE
FROM MKT.EDBDATA
WHERE SUBSTR(DT, 1, 6) IN (:m1, :m2, :m3)
ORDER BY TRADE_CODE, DT"""


# =============================================================================
# 数据集注册表
# =============================================================================
DATASETS = {
    "edbinfo": {
        "desc": "EDB 指标字典全量 (MKT.EDBINFO, TRADE_CODE/SEC_NAME/UNIT/REMARK/CATEGORY_ID)",
        "source_table": "MKT.EDBINFO",
        "type": "snapshot",
        "sql_fn": _sql_edbinfo,
        "path": "edb/edbinfo/snapshot",
        "merge_key": ["trade_code"],
        "min_rows": 1000,
    },
    "edbdata": {
        "desc": "EDB 全量指标值 (MKT.EDBDATA 3列窄表, 按年分块; 选择性下沉 matrix 阶段)",
        "source_table": "MKT.EDBDATA",
        "type": "by_year",
        "sql_fn": _sql_edbdata,
        "sql_fn_quarter": _sql_edbdata_quarter,
        "path": "edb/edbdata/{year}",
        "date_col": "trade_date",
        "merge_key": ["trade_code", "trade_date"],
        "params": "year_substr",
        "chunksize": 500000,
        "min_days_per_year": 1,   # 混频 (月/季/年频指标), 天数覆盖校验放松
        "min_month_span": 1,
    },
    "rsk": {
        "desc": "Barra CNE5 风险因子暴露+风险项 (T_BARRA_CNE5S_LOCALID_RSK, 28列)",
        "source_table": "MKT.T_BARRA_CNE5S_LOCALID_RSK",
        "type": "by_year",
        "sql_fn": _sql_rsk,
        "sql_fn_quarter": _sql_rsk_quarter,  # v2: 季度分块查询
        "path": "cn_eq_barra_cne5/rsk/{year}",
        "date_col": "trade_date",
        "merge_key": ["trade_code", "trade_date", "estu"],
        "params": "year_substr",
        "chunksize": 300000,  # 流式读写, 防止 OOM (单年 ~1.2M 行)
        "min_days_per_year": 200,  # 覆盖完整性校验: 年天数 < 200 视为 FAILED
        "min_month_span": 10,      # 起止跨度 < 10 个月视为 FAILED
    },
    "dret": {
        "desc": "Barra CNE5 每日个股因子收益 (T_BARRA_CNE5_LOCALID_DRET, 7列)",
        "source_table": "MKT.T_BARRA_CNE5_LOCALID_DRET",
        "type": "by_year",
        "sql_fn": _sql_dret,
        "sql_fn_quarter": _sql_dret_quarter,
        "path": "cn_eq_barra_cne5/dret/{year}",
        "date_col": "trade_date",
        "merge_key": ["trade_code", "trade_date"],
        "params": "year_substr",
        "min_days_per_year": 200,
        "min_month_span": 10,
    },
}


# =============================================================================
# 后处理
# =============================================================================
def _convert_dates(df: pd.DataFrame) -> pd.DataFrame:
    """Oracle VARCHAR 日期/时间 → datetime。

    - V_DATE: 'YYYY-MM-DD' / 'YYYYMMDD'
    """
    for col in df.columns:
        upper = col.upper()
        if upper in DATE_COL_NAMES and df[col].dtype == object:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    return df


def _post_process(df: pd.DataFrame, dataset_key: str) -> pd.DataFrame:
    """列清洗: 剔除内部字段 → 小写 → 关键字重命名 → 日期转换 → RETURN 转 float。"""
    # 1. 剔除内部管理字段 (大小写不敏感)
    drop = [c for c in df.columns if c.upper() in MKT_DROP_COLS]
    if drop:
        df = df.drop(columns=drop, errors="ignore")

    # 2. 列名小写 (注意 Oracle 保留字 SIZE_ 原样返回)
    df.columns = [c.lower() for c in df.columns]

    # 3. VARCHAR 日期列转 datetime (必须在 rename 前, 因为 rename 后列名会变)
    df = _convert_dates(df)

    # 4. 重命名: size_ → size, v_zqdm → trade_code, v_date → trade_date
    rename = {k: v for k, v in RENAME_COLS.items() if k in df.columns}
    if rename:
        df = df.rename(columns=rename)

    # 5. DRET 表 RETURN 字段 VARCHAR → float
    if dataset_key == "dret" and "return" in df.columns:
        df["return"] = pd.to_numeric(df["return"], errors="coerce")

    # 6. 去重列名 (冗余兜底)
    if df.columns.duplicated().any():
        df = df.loc[:, ~df.columns.duplicated()]
    return df


def _make_params(dataset: dict, year: int) -> dict:
    scheme = dataset.get("params", "year_substr")
    if scheme == "year_range":
        return {"year_start": f"{year}0101", "year_end": f"{year}1231"}
    return {"year": str(year)}


def _sql_to_incremental(sql: str, lookback_days: int) -> tuple[str, str] | None:
    """将 SUBSTR(V_DATE, 1, 4) = :year 替换为
    REPLACE(V_DATE, '-', '') >= TO_CHAR(SYSDATE - N, 'YYYYMMDD').

    REPLACE 兼容 V_DATE 'YYYY-MM-DD' / 'YYYYMMDD' 两种存储格式.
    返回 (new_sql, date_col_snake) 或 None。
    """
    pattern = re.compile(
        r"SUBSTR\((\w+(?:\.\w+)?),\s*1,\s*4\)\s*=\s*:year",
        re.IGNORECASE,
    )
    m = pattern.search(sql)
    if not m:
        return None
    date_col_raw = m.group(1)
    new_sql = pattern.sub(
        f"REPLACE({date_col_raw}, '-', '') >= TO_CHAR(SYSDATE - {lookback_days}, 'YYYYMMDD')",
        sql,
    )
    date_col = date_col_raw.split(".")[-1].lower()
    return new_sql, date_col


# =============================================================================
# 导出引擎
# =============================================================================
def _save_parquet(df: pd.DataFrame, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        df.to_parquet(path, engine="pyarrow", compression="zstd", index=False)
    except Exception:
        try:
            df.to_parquet(path, engine="pyarrow", compression="gzip", index=False)
        except Exception:
            df.to_parquet(path, compression="snappy", index=False)


def _verify_year_coverage(parquet_path: Path, year: int, min_days: int, min_span: int):
    """校验单年 parquet 的 trade_date 覆盖完整性. 返回 (ok, msg).

    检查项:
    - trade_date 唯一天数 ≥ min_days
    - 起止跨度 ≥ min_span 个月
    - 起止年份 == year
    """
    try:
        df = pd.read_parquet(parquet_path, columns=["trade_date"])
    except Exception as e:
        return False, f"读取失败: {e}"
    if len(df) == 0:
        return False, "空文件"
    # trade_date 可能是 str "YYYYMMDD" / "YYYY-MM-DD" 或 datetime
    dt = pd.to_datetime(df["trade_date"].astype(str).str.replace("-", ""), format="%Y%m%d", errors="coerce")
    dt = dt.dropna().unique()
    if len(dt) == 0:
        return False, "trade_date 解析失败"
    dt = pd.Series(dt).sort_values()
    n_days = len(dt)
    first, last = dt.iloc[0], dt.iloc[-1]
    span_months = (last.year - first.year) * 12 + (last.month - first.month) + 1
    if first.year != year or last.year != year:
        return False, f"起止年份不符 {first.date()}~{last.date()} (预期 {year})"
    if n_days < min_days:
        return False, f"天数不足: {n_days} < {min_days}"
    if span_months < min_span:
        return False, f"起止跨度不足: {span_months}月 < {min_span}月 ({first.date()}~{last.date()})"
    return True, f"{n_days}天 {first.date()}~{last.date()}"


def _save_parquet_chunked(engine, sql, params, out_path, chunksize, dataset_key):
    """流式读取+流式写入 parquet, 内存占用 ≈ 1 chunk。"""
    import pyarrow as pa
    import pyarrow.parquet as pq

    out_path.parent.mkdir(parents=True, exist_ok=True)
    writer = None
    total_rows = 0
    try:
        for chunk in pd.read_sql(sql, engine, params=params, chunksize=chunksize):
            chunk = _post_process(chunk, dataset_key)
            table = pa.Table.from_pandas(chunk, preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(str(out_path), table.schema, compression="zstd")
            writer.write_table(table)
            total_rows += len(chunk)
            print(".", end="", flush=True)
    finally:
        if writer is not None:
            writer.close()
    return total_rows


def _export_one_year_quarterly(engine, key, dataset, out_path: Path) -> int:
    """按季度分 4 次查询, 拼接为单年 parquet. 返回总行数. 失败抛出异常."""
    sql_q = dataset["sql_fn_quarter"]()
    year = int(out_path.stem)
    all_dfs = []
    for q in [1, 2, 3, 4]:
        months = QUARTER_MONTHS[q]
        params_q = {f"m{i+1}": f"{year}{m}" for i, m in enumerate(months)}
        try:
            df_q = pd.read_sql(sql_q, engine, params=params_q)
        except Exception as e:
            raise RuntimeError(f"Q{q} 查询失败: {e}") from e
        if len(df_q) > 0:
            df_q = _post_process(df_q, key)
            all_dfs.append(df_q)
        print(f"Q{q}={len(df_q)} ", end="", flush=True)
    if not all_dfs:
        return 0
    df = pd.concat(all_dfs, ignore_index=True)
    tmp_path = out_path.with_suffix(".parquet.tmp")
    _save_parquet(df, tmp_path)
    tmp_path.replace(out_path)  # 原子性 rename
    return len(df)


def export_incremental(engine, key, dataset, staging, lookback_days, dry_run=False):
    """增量模式: 仅导出最近 N 天.

    输出 {dataset_dir}/incr.parquet，由本地 mkt_merge_incr.py 合并到缓存。
    增量模式不做覆盖率校验 (30 天数据无法满足 min_days/min_span 约束).
    """
    sql_template = dataset["sql_fn"]()
    chunksize = dataset.get("chunksize")
    failed_coverage = []  # 增量模式不做覆盖校验, 始终为空

    result = _sql_to_incremental(sql_template, lookback_days)
    if result is None:
        print("  WARNING: SQL 未匹配 SUBSTR(V_DATE,1,4)=:year 增量改写, 跳过")
        return [], failed_coverage

    new_sql, date_col = result
    base_path = dataset["path"].split("{year}")[0].rstrip("/")
    rel_path = f"{base_path}/incr.parquet"
    out_path = staging / rel_path

    _INCR_META[key] = {
        "schema_version": "raw_incremental_v2",
        "date_col": dataset.get("date_col") or date_col,  # legacy
        "partition_col": dataset.get("partition_col") or dataset.get("date_col") or date_col,
        "biz_date_col": dataset.get("biz_date_col") or dataset.get("date_col") or date_col,
        "pit_col": dataset.get("pit_col") or dataset.get("watermark_col") or dataset.get("date_col") or date_col,
        "watermark_col": dataset.get("watermark_col") or dataset.get("date_col") or date_col,
        "merge_key": dataset.get("merge_key") or dataset.get("dedup_keys") or [],
        "path_tmpl": dataset["path"] + ".parquet",
    }

    if dry_run:
        print(f"  [DRY-RUN] 增量 SQL (lookback={lookback_days} 天):\n{new_sql[:600]}...")
        return [(rel_path, 0)], failed_coverage

    print(f"  增量模式 (→ incr.parquet): 最近 {lookback_days} 天")
    print("  执行查询...", end="", flush=True)
    t0 = time.time()
    try:
        if chunksize:
            chunks = []
            for chunk in pd.read_sql(new_sql, engine, chunksize=chunksize):
                chunks.append(chunk)
                print(".", end="", flush=True)
            df = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
        else:
            df = pd.read_sql(new_sql, engine)
    except Exception as e:
        print(f" 失败: {e}")
        return [], failed_coverage

    if len(df) == 0:
        print(" 无数据")
        return [], failed_coverage
    print(f" {len(df):,} 行 ({time.time()-t0:.1f}s)")

    df = _post_process(df, key)
    _save_parquet(df, out_path)
    size_mb = out_path.stat().st_size / 1024 / 1024
    print(f"  → {rel_path} ({size_mb:.1f} MB, {len(df):,} 行)")
    return [(rel_path, len(df))], failed_coverage


def export_snapshot(engine, key, dataset, staging, dry_run=False):
    """全量单文件导出 (小表: 字典 / 小超集). 增量模式下同样全量重搬.

    Returns: (results, failed_coverage) — 与 export_by_year 同构。
    """
    sql = dataset["sql_fn"]()
    rel_path = dataset["path"] + ".parquet"
    out_path = staging / rel_path
    min_rows = dataset.get("min_rows", 1)

    if dry_run:
        print(f"  [DRY-RUN] snapshot SQL:\n    {sql.strip()[:300]}...")
        return [(rel_path, 0)], []

    t0 = time.time()
    df = pd.read_sql(sql, engine)
    df = _convert_dates(df)
    if len(df) < min_rows:
        print(f"  行数 {len(df)} < min_rows={min_rows} — 视为失败 (中文 LIKE 无命中/表空?)")
        return [], [("snapshot", rel_path, f"rows={len(df)}<{min_rows}")]
    tmp_path = out_path.with_suffix(".parquet.tmp")
    _save_parquet(df, tmp_path)
    tmp_path.rename(out_path)
    size_mb = out_path.stat().st_size / 1024 / 1024
    print(f"  snapshot {len(df):,}行 {size_mb:.1f}MB ({time.time()-t0:.1f}s) ✓")
    return [(rel_path, len(df))], []


def _probe_min_year(engine, sql_template):
    """查主表日期列的真实起点 —— 起点不靠猜, 去库里问。

    ★ 本脚本没有 year_start 配置项 (2026-09-06 用户裁定): 人工设定的起点等于范围截断,
      会静默丢历史。MKT 日期列多为 VARCHAR 'YYYY-MM-DD'/'YYYYMMDD', 取 MIN 后截前 4 位。
      探测失败返回 None, 调用方跳过该数据集并报错, 绝不回退到默认年份。
    """
    m = (re.search(r"SUBSTR\(\s*([\w.]+)\s*,\s*1\s*,\s*[46]\s*\)", sql_template, re.I)
         or re.search(r"(?:WHERE|AND)\s+([\w.]+)\s*>=\s*:year_start", sql_template, re.I))
    if not m:
        return None
    expr = m.group(1)
    col = expr.split(".", 1)[1] if "." in expr else expr
    tm = re.search(r"FROM\s+([\w.]+)", sql_template, re.I)
    if not tm:
        return None
    try:
        with engine.connect() as conn:
            v = conn.execute(text(f"SELECT MIN({col}) FROM {tm.group(1)}")).scalar()
    except Exception:
        return None
    if v is None:
        return None
    m2 = re.match(r"(\d{4})", str(v))
    return int(m2.group(1)) if m2 else getattr(v, "year", None)


def export_by_year(engine, key, dataset, staging, year_end,
                   dry_run=False, quarterly=True, force_years=None, skip_existing=False):
    """按年导出 (默认按季度分块).

    Args:
        quarterly: True → 每年分 4 个季度查询, 降低单次失败影响
        force_years: 强制重搬的年份列表 (覆盖现有文件)
        skip_existing: 跳过 staging 中已存在且通过校验的文件
    """
    sql_template = dataset["sql_fn"]()
    chunksize = dataset.get("chunksize")
    min_days = dataset.get("min_days_per_year", 200)
    min_span = dataset.get("min_month_span", 10)
    force_years = set(force_years or [])
    results = []
    failed_coverage = []

    if dry_run:
        print(f"  [DRY-RUN] 按季度模式={quarterly}, SQL (year):")
        print(f"    {sql_template.strip()[:300]}...")
        if quarterly:
            print("  季度 SQL:")
            print(f"    {dataset['sql_fn_quarter']().strip()[:300]}...")
        return [(dataset["path"].format(year="YYYY") + ".parquet", 0)], []

    # ★ 起点唯一合法来源 = 库实测, 不猜不用默认值
    year_start = _probe_min_year(engine, sql_template)
    if year_start is None:
        print(f"  ✗ 跳过: 无法从库中探测数据起点 (表不存在/SQL 解析不出日期列/无权限)。"
              f"不猜起点以免静默截断")
        return [], []
    print(f"  年份范围: [{year_start}-{year_end}] (起点由库实测) 季度分块={quarterly} force_years={sorted(force_years) or '无'}")
    empty_streak = 0
    for year in range(year_start, year_end + 1):
        rel_path = dataset["path"].format(year=year) + ".parquet"
        out_path = staging / rel_path

        # force_years 场景: 强制覆盖
        # skip_existing: 若 staging 已有该年且通过校验, 跳过
        if skip_existing and out_path.exists() and year not in force_years:
            ok, msg = _verify_year_coverage(out_path, year, min_days, min_span)
            if ok:
                print(f"  [{year}] SKIP (已存在且通过校验: {msg})")
                continue

        print(f"  [{year}] ", end="", flush=True)
        t0 = time.time()

        # v2: 按季度分块优先 (更稳健)
        if quarterly and "sql_fn_quarter" in dataset:
            try:
                rows = _export_one_year_quarterly(engine, key, dataset, out_path)
            except Exception as e:
                print(f"失败: {e}")
                continue
            if rows == 0:
                print("无数据")
                empty_streak += 1
                if empty_streak > 5 and year > 2005:
                    print(f"  (连续 {empty_streak} 年无数据, 建议人工检查)")
                continue
            empty_streak = 0
            # 完整性校验
            ok, msg = _verify_year_coverage(out_path, year, min_days, min_span)
            if not ok:
                failed_path = out_path.with_suffix(".FAILED_coverage.parquet")
                out_path.rename(failed_path)
                print(f" {rows:,}行 校验失败: {msg} → {failed_path.name}")
                failed_coverage.append((year, rel_path, msg))
                continue
            size_mb = out_path.stat().st_size / 1024 / 1024
            print(f" {rows:,}行 {size_mb:.1f}MB ({time.time()-t0:.1f}s) ✓ {msg}")
            results.append((rel_path, rows))
            continue

        # 回退: 原始单次查询 (chunked 或一次性)
        params = _make_params(dataset, year)
        tmp_path = out_path.with_suffix(".parquet.tmp")
        if chunksize:
            try:
                rows = _save_parquet_chunked(engine, sql_template, params, tmp_path, chunksize, key)
            except Exception as e:
                print(f"失败: {e}")
                if tmp_path.exists():
                    tmp_path.unlink()
                continue
            if rows == 0:
                print("无数据")
                if tmp_path.exists():
                    tmp_path.unlink()
                empty_streak += 1
                continue
            tmp_path.replace(out_path)  # 原子 rename
        else:
            try:
                df = pd.read_sql(sql_template, engine, params=params)
            except Exception as e:
                print(f"失败: {e}")
                continue
            if len(df) == 0:
                print("无数据")
                empty_streak += 1
                continue
            df = _post_process(df, key)
            rows = len(df)
            _save_parquet(df, tmp_path)
            tmp_path.replace(out_path)
        empty_streak = 0

        # 完整性校验
        ok, msg = _verify_year_coverage(out_path, year, min_days, min_span)
        if not ok:
            failed_path = out_path.with_suffix(".FAILED_coverage.parquet")
            out_path.rename(failed_path)
            print(f" {rows:,}行 校验失败: {msg} → {failed_path.name}")
            failed_coverage.append((year, rel_path, msg))
            continue

        size_mb = out_path.stat().st_size / 1024 / 1024
        print(f"{rows:,}行 {size_mb:.1f}MB ({time.time()-t0:.1f}s) ✓ {msg}")
        results.append((rel_path, rows))
    return results, failed_coverage


# =============================================================================
# 打包 + 分片
# =============================================================================
def create_manifest(staging, file_results, targets, incremental=False, lookback_days=None):
    manifest = {
        "export_time": datetime.now().isoformat(),
        "source": "MKT Oracle (10.70.13.71:1521/rsdb)",
        "incremental": incremental,
        "lookback_days": lookback_days if incremental else None,
        "incr_meta": dict(_INCR_META) if incremental else {},
        "tables": {
            key: DATASETS[key].get("source_table", "")
            for key in targets
            if key in DATASETS
        },
        "datasets_exported": targets,
        "datasets": {},
        "files": [],
        "total_rows": 0,
        "total_size": 0,
    }
    for rel_path, rows in file_results:
        full_path = staging / rel_path
        if not full_path.exists():
            continue
        size = full_path.stat().st_size
        # 按前两层路径作为 dataset key (cn_eq_barra_cne5/rsk → rsk)
        parts = rel_path.split("/")
        ds_name = parts[1] if len(parts) >= 2 else parts[0]
        if ds_name not in manifest["datasets"]:
            manifest["datasets"][ds_name] = {"files": 0, "rows": 0, "size": 0}
        manifest["datasets"][ds_name]["files"] += 1
        manifest["datasets"][ds_name]["rows"] += rows
        manifest["datasets"][ds_name]["size"] += size
        md5 = hashlib.md5(full_path.read_bytes()).hexdigest()
        manifest["files"].append({"path": rel_path, "size": size, "rows": rows, "md5": md5})
        manifest["total_rows"] += rows
        manifest["total_size"] += size
    with open(staging / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    return manifest


def package_and_split(staging, output, max_bytes):
    output.mkdir(parents=True, exist_ok=True)
    tar_gz_path = output / "mkt_export.tar.gz"
    print("\n[打包] 创建 tar.gz...", end="", flush=True)
    t0 = time.time()
    with tarfile.open(tar_gz_path, "w:gz", compresslevel=9) as tar:
        tar.add(str(staging), arcname="mkt")
    total_size = tar_gz_path.stat().st_size
    print(f" {total_size / 1024 / 1024:.1f} MB ({time.time()-t0:.1f}s)")

    if total_size <= max_bytes:
        print(f"[分片] 无需分片 (<= {max_bytes // 1024 // 1024} MB)")
        return [tar_gz_path]

    n_parts = (total_size + max_bytes - 1) // max_bytes
    print(f"[分片] {total_size / 1024 / 1024:.1f} MB -> {n_parts} 个分片")
    parts = []
    with open(tar_gz_path, "rb") as f:
        for i in range(1, n_parts + 1):
            chunk = f.read(max_bytes)
            if not chunk:
                break
            part_path = output / f"mkt_export.part{i:03d}.bin"
            with open(part_path, "wb") as pf:
                pf.write(chunk)
            print(f"  {part_path.name}: {len(chunk) / 1024 / 1024:.1f} MB")
            parts.append(part_path)
    tar_gz_path.unlink()
    return parts


# =============================================================================
# 主流程
# =============================================================================
def main():
    parser = argparse.ArgumentParser(description="MKT 库通用一键导出")
    parser.add_argument("--list", action="store_true", help="列出可用数据集")
    parser.add_argument("--only", nargs="+", help="仅导出指定数据集（用 --list 查看）")
    parser.add_argument("--exclude", nargs="+", help="排除指定数据集")
    parser.add_argument("--max-mb", type=int, default=MAX_MB)
    parser.add_argument("--year-end", type=int, default=YEAR_END)
    parser.add_argument("--dry-run", action="store_true", help="仅打印 SQL 不连库")
    parser.add_argument("--quarterly", action="store_true", default=True,
                        help="按季度分块查询 (默认启用, 降低单次失败影响)")
    parser.add_argument("--no-quarterly", dest="quarterly", action="store_false",
                        help="禁用季度分块, 回退单次全年查询")
    parser.add_argument("--force-years", nargs="+", type=int,
                        help="强制重搬指定年份 (覆盖现有文件, 紧急修复场景)")
    parser.add_argument("--skip-existing", action="store_true",
                        help="跳过 staging 中已存在且通过校验的文件 (增量搬运)")
    parser.add_argument("--incremental", "-i", type=int, nargs="?", const=10,
                        default=None, metavar="DAYS",
                        help="增量模式: 仅导出最近 N 天 (默认 10). 自动禁用 quarterly")
    args = parser.parse_args()

    if args.list:
        print("\n可用数据集:\n")
        for key, ds in DATASETS.items():
            print(f"  {key:10s} {ds['desc']}")
        return

    targets = list(DATASETS.keys())
    if args.only:
        targets = [k for k in args.only if k in DATASETS]
        invalid = [k for k in args.only if k not in DATASETS]
        if invalid:
            print(f"WARNING: 未知数据集 {invalid}")
    if args.exclude:
        targets = [k for k in targets if k not in args.exclude]

    max_bytes = args.max_mb * 1024 * 1024

    is_incr = args.incremental is not None
    print("=" * 60)
    print("MKT 库导出")
    print(f"  数据集: {', '.join(targets)}")
    if is_incr:
        print(f"  模式: 增量 (最近 {args.incremental} 天, 自动禁用 quarterly)")
    else:
        print(f"  年份: 起点由库实测 (无 year_start 配置) - {args.year_end}")
        print(f"  季度分块: {args.quarterly}")
        print(f"  强制重搬: {args.force_years or '无'}")
        print(f"  跳过已存在: {args.skip_existing}")
    print(f"  分片: {args.max_mb} MB")
    print("=" * 60)

    # skip_existing 模式下保留现有 staging, 否则清空
    if args.skip_existing and STAGING_DIR.exists():
        print(f"[staging] 保留现有 {STAGING_DIR} (skip_existing 模式)")
    else:
        if STAGING_DIR.exists():
            shutil.rmtree(STAGING_DIR)
        STAGING_DIR.mkdir(parents=True)

    if not args.dry_run:
        import oracledb
        from sqlalchemy import create_engine, text

        if ORACLE_CLIENT_DIR:
            oracledb.init_oracle_client(config_dir=ORACLE_CLIENT_DIR)
        else:
            oracledb.init_oracle_client()
        engine = create_engine(CONN_STR, pool_size=1)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM DUAL"))
        print("[Oracle] 已连接 MKT")
    else:
        engine = None
        print("[DRY-RUN 模式]")

    all_results = []
    all_failed_coverage = []
    failed = []
    for key in targets:
        ds = DATASETS[key]
        print(f"\n{'─'*50}")
        print(f"[{key}] {ds['desc']}")
        try:
            if ds["type"] == "snapshot":
                results, failed_coverage = export_snapshot(
                    engine, key, ds, STAGING_DIR, args.dry_run
                )
            elif is_incr and ds["type"] == "by_year":
                results, failed_coverage = export_incremental(
                    engine, key, ds, STAGING_DIR, args.incremental, args.dry_run
                )
            elif ds["type"] == "by_year":
                results, failed_coverage = export_by_year(
                    engine, key, ds, STAGING_DIR,
                    args.year_end, args.dry_run,
                    quarterly=args.quarterly,
                    force_years=args.force_years,
                    skip_existing=args.skip_existing,
                )
            else:
                print(f"  不支持的 type: {ds['type']}")
                continue
            all_results.extend(results)
            all_failed_coverage.extend([(key, *fc) for fc in failed_coverage])
        except Exception as e:
            print(f"  ERROR: {e}")
            traceback.print_exc()
            failed.append(key)

    if all_failed_coverage:
        print(f"\n{'⚠️ ' * 20}")
        print(f"[覆盖校验失败] {len(all_failed_coverage)} 年覆盖不完整 (已移至 .FAILED_coverage):")
        for ds_key, year, _path, msg in all_failed_coverage:
            print(f"  {ds_key} {year}: {msg}")
        print(f"{'⚠️ ' * 20}")
        print(f"建议: 检查 Oracle session 日志 + 用 --force-years {' '.join(str(y) for _, y, _, _ in all_failed_coverage)} 重搬")

    if args.dry_run:
        print("\n[DRY-RUN] 完成。")
        return

    if engine:
        engine.dispose()

    if not all_results:
        print("\nERROR: 未导出任何数据。")
        sys.exit(1)

    manifest = create_manifest(STAGING_DIR, all_results, targets,
                               incremental=is_incr,
                               lookback_days=args.incremental)
    total_mb = manifest["total_size"] / 1024 / 1024
    print(f"\n{'─'*50}")
    print(f"[清单] {len(manifest['files'])} 文件, {manifest['total_rows']:,} 行, {total_mb:.1f} MB")
    for ds_name, info in manifest["datasets"].items():
        print(f"  {ds_name}: {info['files']} 文件, {info['rows']:,} 行, {info['size']/1024/1024:.1f} MB")

    parts = package_and_split(STAGING_DIR, OUTPUT_DIR, max_bytes)

    print(f"\n{'='*60}")
    print("导出完成!")
    total_pkg = sum(p.stat().st_size for p in parts)
    print(f"  压缩包: {len(parts)} 个, 共 {total_pkg / 1024 / 1024:.1f} MB")
    print(f"\n输出: {OUTPUT_DIR}/")
    for p in parts:
        print(f"  {p.name} ({p.stat().st_size / 1024 / 1024:.1f} MB)")
    if failed:
        print(f"\nWARNING: 失败: {failed}")
    print(
        "\n请将上述文件逐个邮件发送, 本地用 "
        "agent/skills/data/mkt/scripts/mkt_import.py 归档到 .data/raw/mkt/。"
    )

    shutil.rmtree(STAGING_DIR)


if __name__ == "__main__":
    main()
