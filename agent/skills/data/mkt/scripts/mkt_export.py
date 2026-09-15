#!/usr/bin/env python3
"""MKT 库通用一键导出脚本（自包含，单文件部署，参考 gild_export.py 架构）。

将此文件复制到 MKT Oracle 库可达的环境中执行 (连接信息见 mkt_export_config.json)。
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
import os
import shutil
import sys
import tarfile
import threading
import time
import traceback
from datetime import datetime, timedelta
import pathlib
from pathlib import Path

import pandas as pd

# =============================================================================
# 配置区
# =============================================================================
ORACLE_CLIENT_DIR = None  # 如需指定 Instant Client: "/path/to/oracle/client"

# MKT 数据库连接 (Oracle 11.x)
# 凭据一律外置 —— 2026-09-09 之前这里硬编码着账号密码 + 主机 + 服务名,
# 而本文件在 git 里。用法与 gild_export.py 一致。
CONFIG_FILE_NAME = "mkt_export_config.json"   # 与本脚本同目录 / CWD, 模板见 .example
CONFIG_PATH_ENV = "MKT_EXPORT_CONFIG"         # 显式指定配置文件路径
DEFAULT_ORACLE_PORT = 1521

_CONN_HINT = f"""MKT Oracle 连接凭据未配置。任选一种 (优先级从高到低):

  1) 命令行直接给完整连接串:
       python3 mkt_export.py --conn-str 'oracle+oracledb://<user>:<pwd>@(DESCRIPTION=...)' ...

  2) 配置文件 (默认在本脚本同目录或当前目录找 {CONFIG_FILE_NAME}, 或 --config <path>):
       {{
         "user": "<用户名>",
         "password": "<密码>",
         "host": "<主机 IP>",
         "port": {DEFAULT_ORACLE_PORT},
         "service_name": "<服务名>"
       }}
     模板见 {CONFIG_FILE_NAME.replace(".json", ".example.json")};
     该文件已被 AQH .gitignore 排除, 复制到远端后请自行创建 (chmod 600)。

  3) 环境变量:
       export MKT_ORACLE_USER=<用户名>
       export MKT_ORACLE_PASSWORD=<密码>
       export MKT_ORACLE_HOST=<主机 IP>
       export MKT_ORACLE_SERVICE_NAME=<服务名>
       export MKT_ORACLE_PORT={DEFAULT_ORACLE_PORT}          # 可选
       # 或整串: export MKT_ORACLE_CONN_STR='oracle+oracledb://...'

--list / --dry-run 不连库, 无需凭据。"""


def _read_json_config(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"聚源导出配置文件不存在: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"配置文件顶层必须是 JSON object: {path}")
    return data


def _discover_config_path(explicit: str | None) -> Path | None:
    """定位配置文件: --config > 环境变量 > 脚本同目录 > 当前目录。"""
    if explicit:
        return Path(explicit).expanduser()
    if os.environ.get(CONFIG_PATH_ENV):
        return Path(os.environ[CONFIG_PATH_ENV]).expanduser()
    for candidate in (Path(__file__).resolve().parent / CONFIG_FILE_NAME,
                      Path.cwd() / CONFIG_FILE_NAME):
        if candidate.exists():
            return candidate
    return None


def resolve_conn_str(conn_str: str | None = None, config_path: str | None = None) -> str:
    """解析 Oracle 连接串。优先级: --conn-str > 配置文件 > 环境变量。"""
    if conn_str:
        return conn_str

    cfg: dict = {}
    path = _discover_config_path(config_path)
    if path is not None:
        cfg = _read_json_config(path)
        print(f"[配置] 读取 {path}")

    env_map = {
        "conn_str": "MKT_ORACLE_CONN_STR",
        "user": "MKT_ORACLE_USER",
        "password": "MKT_ORACLE_PASSWORD",
        "host": "MKT_ORACLE_HOST",
        "port": "MKT_ORACLE_PORT",
        "service_name": "MKT_ORACLE_SERVICE_NAME",
    }
    for key, env_name in env_map.items():
        if not cfg.get(key) and os.environ.get(env_name):
            cfg[key] = os.environ[env_name]

    if cfg.get("conn_str"):
        return str(cfg["conn_str"])

    missing = [k for k in ("user", "password", "host", "service_name")
               if not str(cfg.get(k) or "").strip()]
    if missing:
        print(f"\n[凭据] 缺少字段: {', '.join(missing)}\n", file=sys.stderr)
        print(_CONN_HINT, file=sys.stderr)
        sys.exit(1)

    port = int(cfg.get("port") or DEFAULT_ORACLE_PORT)
    # quote_plus: 用户名/密码含 @ : / 等字符时不会破坏 URL 结构
    return (
        f"oracle+oracledb://{quote_plus(str(cfg['user']))}:{quote_plus(str(cfg['password']))}@"
        "(DESCRIPTION="
        f"(ADDRESS=(PROTOCOL=TCP)(HOST={cfg['host']})(PORT={port}))"
        f"(CONNECT_DATA=(SERVER=DEDICATED)(SERVICE_NAME={cfg['service_name']})))"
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



# ★ 按年/按季的日期条件一律用**半开区间**, 不用 SUBSTR(col,1,4)=:year (2026-09-10):
#   对列套函数会让索引失效, 每个分片都退化成一次全表扫描, DBA 会告警。
#   这些日期列是定长零填充的 VARCHAR 'YYYYMMDD', 字典序即时间序, 字符串比较照样 sargable。
#   参数用 'YYYYMMDD' 字符串: y0='20240101' y1='20250101' / q0='20240101' q1='20240401'。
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
WHERE V_DATE >= :y0 AND V_DATE < :y1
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
WHERE V_DATE >= :q0 AND V_DATE < :q1
ORDER BY V_DATE, V_ZQDM, ESTU"""


def _sql_dret():
    """每日个股因子收益 / 残差 (字段 RETURN 是 VARCHAR10, 后处理转 float)。"""
    return """
SELECT V_DATE, BARRID, SED_CUS, LOCID, NAME, RETURN, V_ZQDM
FROM MKT.T_BARRA_CNE5_LOCALID_DRET
WHERE V_DATE >= :y0 AND V_DATE < :y1
ORDER BY V_DATE, V_ZQDM"""


def _sql_dret_quarter():
    """DRET 季度粒度."""
    return """
SELECT V_DATE, BARRID, SED_CUS, LOCID, NAME, RETURN, V_ZQDM
FROM MKT.T_BARRA_CNE5_LOCALID_DRET
WHERE V_DATE >= :q0 AND V_DATE < :q1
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
WHERE DT >= :y0 AND DT < :y1
ORDER BY TRADE_CODE, DT"""


def _sql_edbdata_quarter():
    """EDBDATA 季度粒度分块 (防大年份单次 session 断连)."""
    return """
SELECT TRADE_CODE, DT AS TRADE_DATE, N_CLOSE
FROM MKT.EDBDATA
WHERE DT >= :q0 AND DT < :q1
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
    """按年分片的绑定参数 —— SQL 已改成 sargable 半开区间 `col >= :y0 AND col < :y1`
    (原 `SUBSTR(V_DATE,1,4) = :year` 对列套函数, 索引失效, 每片扫全表)。
    V_DATE 是定长零填充 VARCHAR 'YYYYMMDD', 字符串比较即时间序。"""
    scheme = dataset.get("params", "year_substr")
    if scheme == "year_range":
        return {"year_start": f"{year}0101", "year_end": f"{year}1231"}
    return {"y0": f"{year}0101", "y1": f"{year + 1}0101"}


# ─────────────────────────────────────────────────────────────────────
# 增量 (-i N = 最近 N 个**交易日**)
# ─────────────────────────────────────────────────────────────────────
#: 交易日历来源, 按顺序探测实例里第一个存在的 —— (表, 日期列, 附加条件)。
#: Barra 风险因子是逐交易日一版, V_DATE 的取值集合就是交易日历本身。
TRADING_DAY_SOURCES = (
    ("MKT.T_BARRA_CNE5S_LOCALID_RSK", "V_DATE", None),
    ("MKT.T_BARRA_CNE5_LOCALID_DRET", "V_DATE", None),
)

#: 「这一行是什么时候变的」列 —— MKT_DROP_COLS 说明实例上确实有这几列 (导出时被
#: 当内部列丢掉)。探到就并进增量条件, 探不到就只按业务日期开窗。
SINCE_COL_CANDIDATES = ("UPDATETIME", "OPDATE", "ENTRYTIME")

#: 年份分片条件 `col >= :y0 AND col < :y1`。
#: ★ 原来的改写器找的是 `SUBSTR(V_DATE,1,4) = :year` —— 那个写法 2026-09 已经
#:   整体换成 sargable 半开区间了, 于是正则永远匹配不上, `-i` 一路走到
#:   "WARNING: SQL 未匹配 ... 跳过", **每个数据集都被跳过, 退出码还是 0**。
#:   这类"整块功能无声消失"跟 export-silent-dataset-drop 是同一种。
_YEAR_RANGE_RE = re.compile(
    r"(\w+(?:\.\w+)?)\s*>=\s*:y0\s+AND\s+\1\s*<\s*:y1", re.IGNORECASE)


def _day_of(v):
    if isinstance(v, datetime):
        return datetime(v.year, v.month, v.day)
    t = str(v).strip().replace("-", "")
    if len(t) >= 8 and t[:8].isdigit():
        return datetime(int(t[:4]), int(t[4:6]), int(t[6:8]))
    return None


def _table_exists(engine, table: str) -> bool:
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql(f"SELECT * FROM {table} WHERE 1=0")
        return True
    except Exception:                        # noqa: BLE001
        return False


def _nth_latest_trading_day(engine, n: int):
    """最近 n 个交易日里**最早**的那一天。取不到返回 None。
    ORDER BY + ROWNUM 而不是 FETCH FIRST —— 后者要 Oracle 12c。"""
    for tbl, col, extra in TRADING_DAY_SOURCES:
        if not _table_exists(engine, tbl):
            continue
        today = datetime.now()
        for span in (2, 4, 12):
            lo = (today - timedelta(days=n * span + 30)).strftime("%Y%m%d")
            hi = today.strftime("%Y%m%d")
            where = [f"{col} IS NOT NULL", f"REPLACE({col}, '-', '') >= :lo",
                     f"REPLACE({col}, '-', '') <= :hi"]
            if extra:
                where.append(extra)
            sql = (f"SELECT MIN(d), COUNT(*) FROM ("
                   f"  SELECT d FROM ("
                   f"    SELECT DISTINCT {col} AS d FROM {tbl} WHERE {' AND '.join(where)}"
                   f"    ORDER BY d DESC"
                   f"  ) WHERE ROWNUM <= :n)")
            try:
                with engine.connect() as conn:
                    got = conn.execute(text(sql), {"lo": lo, "hi": hi, "n": n}).fetchone()
            except Exception as e:           # noqa: BLE001
                print(f"  ⚠ 交易日历 {tbl}.{col} 查询失败, 换下一个: "
                      f"{type(e).__name__}: {str(e)[:80]}")
                break
            if not got or got[0] is None:
                continue
            cnt = int(got[1] or 0)
            if cnt < n and span != 12:
                continue
            d = _day_of(got[0])
            if d is None:
                continue
            print(f"[增量] 交易日历取自 {tbl}.{col} —— 最近 {n} 个交易日实得 {cnt} 天, "
                  f"起点 {d:%Y-%m-%d}")
            return d
    return None


def resolve_since(engine, trading_days: int, since_arg: str | None) -> datetime:
    """确定增量窗口起点 (含)。拿不到交易日历时按 ceil(N*7/5)+5 个自然日放宽 ——
    宁可多覆盖: 合并按主键去重, 多捞只是重写, 少捞是永久缺失。"""
    if since_arg:
        d = _day_of(since_arg)
        if d is None:
            sys.exit(f"错误: --since 格式不对 ({since_arg!r}), 要 YYYY-MM-DD 或 YYYYMMDD")
        print(f"[增量] 起点由 --since 指定: {d:%Y-%m-%d}")
        return d
    d = _nth_latest_trading_day(engine, trading_days)
    if d is not None:
        return d
    days = -(-trading_days * 7 // 5) + 5
    d = datetime.now() - timedelta(days=days)
    d = datetime(d.year, d.month, d.day)
    print(f"[增量] 没找到可用交易日历, {trading_days} 个交易日按 {days} 个自然日折算 "
          f"(向上放宽, 宁多勿少) → 起点 {d:%Y-%m-%d}")
    return d


def _since_col_of(engine, table: str) -> tuple[str | None, str | None]:
    """更新时间列 (可能没有)。返回 (列名, 'date'|'str')。"""
    kinds = _dbtypes_cached(engine, table) if engine is not None else {}
    for c in SINCE_COL_CANDIDATES:
        if kinds.get(c) in ("date", "str"):
            return c, kinds[c]
    return None, None


def _sql_to_incremental(sql: str, since: datetime, upd_col: str | None,
                        upd_kind: str | None) -> tuple[str, dict, str] | None:
    """把年份分片条件换成增量窗口条件。返回 (new_sql, binds, 业务日期列) 或 None。

    ★ 有更新时间列时取**两者的并集**而不是二选一: 业务日期那支保证"今天新增的
      当日数据"一定进来 (即便该表的 UPDATETIME 根本没维护), 更新时间那支保证
      "今天回改的旧日期数据"一定进来。多捞的行在合并时按主键去重, 无害。
    """
    m = _YEAR_RANGE_RE.search(sql)
    if not m:
        return None
    col = m.group(1)
    binds: dict = {"since_biz": since.strftime("%Y%m%d")}
    # 裸列比较, 不套 REPLACE/TO_CHAR —— 套了索引就失效, 增量退化成全表扫描。
    # 能这么写是因为全量分片本来就是 `col >= '20260101'` 这么比的 (见 _make_params):
    # 业务日期列是定长零填充的 'YYYYMMDD' VARCHAR, 字符串序即时间序。
    biz = f"{col} >= :since_biz"
    if upd_col:
        binds["since_upd"] = (since if upd_kind == "date" else since.strftime("%Y%m%d"))
        cond = f"({biz} OR {upd_col} >= :since_upd)"
    else:
        cond = biz
    return _YEAR_RANGE_RE.sub(cond, sql), binds, col.split(".")[-1].lower()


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
    """流式读取+流式写入 parquet, 内存占用 ≈ 1 chunk。

    ★ 按库类型校正全 NULL 列 (原先只做在 _save_scan_split 里, 而默认模式是按年分片):
    某个 chunk 里该列恰好全空, pyarrow 会推成 null 类型, 与后续 chunk 的真实类型
    不一致 —— writer 的 schema 是首个 chunk 定死的, 类型一漂 write_table 直接抛。
    跨年也一样: 空年份写出 null 列, 消费端整目录读就炸。
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    out_path.parent.mkdir(parents=True, exist_ok=True)
    writer = None
    schema = None
    total_rows = 0
    dbtypes = _dbtypes_cached(engine, _table_of_key(dataset_key))
    try:
        for chunk in pd.read_sql(sql, engine, params=params, chunksize=chunksize):
            chunk = _coerce_by_db_types(_post_process(chunk, dataset_key), dbtypes)
            table = pa.Table.from_pandas(chunk, preserve_index=False)
            if schema is None:
                fields = [pa.field(f.name, pa.float64(), nullable=True)
                          if pa.types.is_null(f.type) else f for f in table.schema]
                schema = pa.schema(fields, metadata=table.schema.metadata)
                table = table.cast(schema)
                writer = pq.ParquetWriter(str(out_path), schema, compression="zstd")
            else:
                table = table.cast(schema)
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
        # 季度条件也从 `SUBSTR(V_DATE,1,6) IN (:m1,:m2,:m3)` 改成半开区间, 同样为了走索引。
        # 第 4 季度的上界跨年 → 次年 0101。
        q_start = f"{year}{months[0]}01"
        q_end = f"{year + 1}0101" if q == 4 else f"{year}{QUARTER_MONTHS[q + 1][0]}01"
        params_q = {"q0": q_start, "q1": q_end}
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


def export_incremental(engine, key, dataset, staging, since, dry_run=False,
                       trading_days=None):
    """增量模式: 仅导出窗口内的行。

    输出 {dataset_dir}/incr.parquet，由本地 mkt_merge_incr.py 合并到缓存。
    增量模式不做覆盖率校验 (短窗口数据无法满足 min_days/min_span 约束).
    """
    sql_template = dataset["sql_fn"]()
    chunksize = dataset.get("chunksize")
    failed_coverage = []  # 增量模式不做覆盖校验, 始终为空

    upd_col, upd_kind = (None, None) if dry_run else _since_col_of(engine, _table_of_key(dataset))
    result = _sql_to_incremental(sql_template, since, upd_col, upd_kind)
    if result is None:
        # 硬失败而不是 WARNING 跳过 —— 静默跳过正是 -i 之前整块失效还退出码 0 的原因
        raise RuntimeError(
            f"{key}: SQL 里找不到 `col >= :y0 AND col < :y1` 年份分片条件, 无法改写成增量。"
            f"这个数据集的 sql_fn 换写法了就要同步改 _YEAR_RANGE_RE。SQL 片段: "
            f"{sql_template.strip()[:200]}")

    new_sql, binds, date_col = result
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
        "since_col": (upd_col or date_col).lower(),
    }

    if dry_run:
        print(f"  [DRY-RUN] 增量 SQL ({trading_days} 个交易日 → {since:%Y-%m-%d} 起):"
              f"\n{new_sql[:600]}...")
        return [(rel_path, 0)], failed_coverage

    print(f"  增量模式 (→ incr.parquet): {trading_days} 个交易日 → {since:%Y-%m-%d} 起"
          + (f", 并上更新时间列 {upd_col}" if upd_col else ", 本表没有更新时间列"))
    print("  执行查询...", end="", flush=True)
    t0 = time.time()
    try:
        if chunksize:
            chunks = []
            for chunk in pd.read_sql(new_sql, engine, params=binds, chunksize=chunksize):
                chunks.append(chunk)
                print(".", end="", flush=True)
            df = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
        else:
            df = pd.read_sql(new_sql, engine, params=binds)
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
      探测失败返回 None, 调用方**报错中止该数据集**, 绝不回退到默认年份。

    ★ 绑定名不能写死: 2026-09-10 (fe4768d8) 把条件改成 sargable 半开区间后,
      绑定名从 :year_start 变成了 :y0, 这里的正则没跟着改 —— edbdata / rsk / dret
      三个按年数据集从此探测必然返回 None, 被静默跳过。
    """
    m = (re.search(r"SUBSTR\(\s*([\w.]+)\s*,\s*1\s*,\s*[46]\s*\)", sql_template, re.I)
         or re.search(r"(?:WHERE|AND)\s+([\w.]+)\s*>=\s*:\w+", sql_template, re.I))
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


def _extract_tables(sql: str) -> list[str]:
    """从 SQL 提取涉及的真实表名 (排除子查询别名)。"""
    out = []
    for m in re.finditer(r"(?mi)\b(?:FROM|JOIN)\s+([A-Za-z_][\w$]*)", sql):
        t = m.group(1)
        if t.upper() in {"SELECT", "DUAL", "TABLE"} or len(t) <= 3:
            continue
        if t.islower() and "_" not in t:      # 形如 cf / ksp 的别名
            continue
        if t not in out:
            out.append(t)
    return out


def _err_digest(err) -> dict:
    """把异常压成"必定含 ORA 码"的摘要。

    2026-09-08 教训: 原来只存 `str(err)[:3000]`, 而 SQLAlchemy 异常串里 `[SQL: ...]`
    会把整条几千字符的 SQL 塞进中段, 3000 字一刀切后 **ORA 码经常被挤掉**, 导致
    notes_bs / notes_is 各失败 31 次却一个错误码都拿不回来。改为三层保底:
      1. ora   — 正则单独抠出所有 ORA-xxxxx 码及其后 200 字说明 (最关键, 绝不丢)
      2. head  — 异常串前 1500 字 (通常已含首个 ORA 行)
      3. tail  — 异常串后 800 字 (Oracle 有时把位置信息放在末尾)
    另存 orig (原始 DBAPI 异常) 与 statement 的 position 提示。
    """
    raw = str(err)
    d = {
        "ora": [m.group(0)[:260] for m in
                re.finditer(r"ORA-\d{5}[^\n]{0,200}", raw)][:10],
        "head": raw[:1500],
        "tail": raw[-800:] if len(raw) > 2300 else "",
        "len": len(raw),
    }
    orig = getattr(err, "orig", None)
    if orig is not None:
        d["orig"] = f"{type(orig).__name__}: {orig}"[:1200]
    return d


def capture_failure(engine, name, sql, err, staging):
    """记录失败 + **自动抓取涉及表的真实列结构**, 随包搬回本机。

    2026-09-08 用户反馈: 远端失败只打印在屏幕上, 无法带回; 且多数失败是"表不存在"或
    "列不存在"。故失败时直接查 Oracle 数据字典视图 ALL_TAB_COLUMNS / ALL_TABLES ——
    任何账号都能查自己有权限的对象, 拿到的就是权威结构, 本机据此改 SQL, 不必再人工抄。
    """
    info = {
        "dataset": name,
        "error_type": type(err).__name__,
        "error": _err_digest(err),
        "sql": sql[:5000],
        "tables": {},
    }
    for tbl in _extract_tables(sql):
        rec = {}
        try:
            with engine.connect() as conn:
                n = conn.execute(text(
                    "SELECT COUNT(*) FROM ALL_TABLES WHERE table_name = UPPER(:t)"),
                    {"t": tbl}).scalar()
                nv = conn.execute(text(
                    "SELECT COUNT(*) FROM ALL_VIEWS WHERE view_name = UPPER(:t)"),
                    {"t": tbl}).scalar()
                rec["exists"] = bool(n or nv)
                rec["kind"] = "table" if n else ("view" if nv else "缺失")
                if rec["exists"]:
                    rows = conn.execute(text(
                        "SELECT column_name, data_type, data_length, data_precision, "
                        "data_scale, nullable FROM ALL_TAB_COLUMNS "
                        "WHERE table_name = UPPER(:t) ORDER BY column_id"), {"t": tbl}).fetchall()
                    rec["columns"] = [
                        {"name": r[0], "type": r[1], "length": r[2],
                         "precision": r[3], "scale": r[4], "nullable": r[5]} for r in rows]
                    rec["n_columns"] = len(rows)
        except Exception as e2:  # noqa: BLE001
            rec["probe_error"] = f"{type(e2).__name__}: {e2}"[:300]
        info["tables"][tbl] = rec

    _FAILURES.append(info)
    d = staging / "_failures"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    miss = [t for t, r in info["tables"].items() if not r.get("exists")]
    print(f"  [已捕获失败结构 → _failures/{name}.json"
          + (f"; 表缺失: {miss}" if miss else "") + "]", flush=True)


def _tune_fetch(engine, arraysize: int) -> None:
    """把每次网络往返取回的行数从默认 100 调到 arraysize。

    **这是导出速度的最大杠杆, 不是微调。** python-oracledb 默认 `arraysize=100`,
    意味着每 100 行就是一次客户端↔Oracle 的网络往返。按库快照:
      LC_IndexComponentsWeight 2.59 亿行 → 259 万次往返
      即使单次往返只要 1ms, 光延迟就 43 分钟, 数据本身还没算。
    调到 5 万后往返降到 5188 次, 同一张表的延迟从 43 分钟压到 5 秒量级。

    prefetchrows 设成 arraysize+1: 让 Oracle 在返回第一批时就预取下一批,
    省掉每批之间的一次空等。
    """
    from sqlalchemy import event

    @event.listens_for(engine, "before_cursor_execute")
    def _set_arraysize(conn, cursor, statement, params, context, executemany):  # noqa: ANN001
        try:
            cursor.arraysize = arraysize
            cursor.prefetchrows = arraysize + 1
        except Exception:  # noqa: BLE001
            pass          # 非 Oracle 驱动或不支持时静默跳过, 不该因为调优而中断导出


def write_failure_log(staging):
    if not _FAILURES:
        return
    d = staging / "_failures"
    d.mkdir(parents=True, exist_ok=True)
    lines = [f"# 导出失败汇总 ({len(_FAILURES)} 个)", ""]
    for f in _FAILURES:
        lines.append(f"## {f['dataset']}")
        e = f["error"]
        if isinstance(e, dict):
            for code in e.get("ora") or ["(未解析出 ORA 码)"]:
                lines.append(f"- **{code}**")
            lines.append(f"- 异常: {f['error_type']} (原文 {e.get('len', 0)} 字)")
        else:
            lines.append(f"- 错误: {f['error_type']}: {str(e)[:300]}")
        for t, r in f["tables"].items():
            lines.append(f"- {'✓' if r.get('exists') else '❌'} 表 `{t}` "
                         f"{r.get('kind', '?')}, {r.get('n_columns', '?')} 列")
        lines.append("")
    (d / "SUMMARY.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\n[失败汇总] {len(_FAILURES)} 个 → _failures/SUMMARY.md (含各表真实列结构)")




_FAILURES: list[dict] = []
_LOCK = threading.Lock()
#: Ctrl+C 后置位。分年循环在每年开头检查它主动退出 —— 光靠 KeyboardInterrupt
#: 不够: 它只送到主线程, 而取数阻塞在 pandas.read_sql 的 C 层。
_STOP = threading.Event()


def _log(msg: str) -> None:
    with _LOCK:
        print(msg, flush=True)


def _install_sigint():
    """第一次 Ctrl+C 优雅停, 第二次强杀。"""
    import signal

    def handler(sig, frame):  # noqa: ANN001, ARG001
        if _STOP.is_set():
            print("\n[中断] 再次收到 Ctrl+C, 强制退出", flush=True)
            os._exit(130)
        _STOP.set()
        print("\n[中断] 收到 Ctrl+C —— 当前年份写完就停, 已完成的分片保留 "
              "(原子写入: .tmp 校验通过才 rename, 不会留半成品)。再按一次立即强退。",
              flush=True)

    try:
        signal.signal(signal.SIGINT, handler)
    except Exception:  # noqa: BLE001
        pass



def _db_column_types(engine, table: str) -> dict[str, str]:
    """问数据库要每列的真实类型 —— 不从数据猜。返回 {列名大写: 'date'|'num'|'str'}。

    2026-09-09 故障: 首个 chunk 里全是 NULL 的列, pyarrow 推成 null 类型, 旧代码
    一律当数值提升为 float64; 后续 chunk 该列出现真实日期时 cast 直接失败
    (Unsupported cast from timestamp[us] to double), C_EX_Stock / C_EX_TargetPrice
    整张表导不出来。

    `SELECT * FROM t WHERE 1=0` 只取元数据不取行, 成本可以忽略。
    拿不到时返回空 dict, 调用方退回旧的推断逻辑 (不因为取不到类型就中断导出)。
    """
    try:
        with engine.connect() as conn:
            res = conn.exec_driver_sql(f"SELECT * FROM {table} WHERE 1=0")
            desc = res.cursor.description
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for col in desc or []:
        name, tcode = col[0], col[1]
        t = str(tcode).upper()
        if "DATE" in t or "TIMESTAMP" in t:
            out[name.upper()] = "date"
        elif "NUMBER" in t or "FLOAT" in t or "BINARY_DOUBLE" in t or "BINARY_FLOAT" in t:
            out[name.upper()] = "num"
        else:
            out[name.upper()] = "str"
    return out


def _coerce_by_db_types(df, dbtypes: dict):
    """按数据库类型把全 NULL 的列转成正确 dtype, 这样 arrow schema 一次定对。

    只动"整列都是空"的列 —— 有值的列 pandas 已经推对了, 强转反而可能损坏
    (如把带前导零的代码列转成数值)。
    """
    if not dbtypes:
        return df
    for c in df.columns:
        kind = dbtypes.get(str(c).upper())
        if not kind or not df[c].isna().all():
            continue
        if kind == "date":
            df[c] = pd.to_datetime(df[c], errors="coerce")
        elif kind == "num":
            df[c] = pd.to_numeric(df[c], errors="coerce")
        else:
            df[c] = df[c].astype("string")
    return df



#: 表 → 列类型 的进程内缓存。按年分片时同一张表要写 30+ 个分片, 每片都问一次库
#: 没必要 (`SELECT * WHERE 1=0` 虽只取元数据, 也是一次往返)。
_DBTYPE_CACHE: dict[str, dict] = {}
_DBTYPE_LOCK = threading.Lock()


def _dbtypes_cached(engine, table: str) -> dict:
    if not table:
        return {}
    key = table.upper()
    with _DBTYPE_LOCK:
        hit = _DBTYPE_CACHE.get(key)
    if hit is not None:
        return hit
    got = _db_column_types(engine, table)
    with _DBTYPE_LOCK:
        _DBTYPE_CACHE[key] = got
    return got


def _table_of_key(key: str) -> str:
    d = DATASETS.get(key) or {}
    return (d.get("source_table") or d.get("table") or "").strip()

def _save_scan_split(engine, key, dataset, staging, chunksize):
    """**一次全表扫描**, 边读边按 V_DATE 的年份把行分流到各自的 parquet。

    替代"每年一次查询": mkt 的分年条件是 `SUBSTR(V_DATE,1,4) = :year`, 对列套了函数
    → 索引失效 → **每个年份分片都是一次全表扫描**。edbdata 自 1952 年起有 70+ 个分片,
    等于把整张表扫 70 遍。一次扫描分流后只扫 1 遍。

    覆盖度质量门不受影响: `_verify_year_coverage` 读的是落地后的 parquet,
    与数据怎么查出来无关, 各年份文件写完后照样逐年过门。

    返回 {年份: (相对路径, 行数)}。
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = dataset.get("source_table") or dataset.get("table")
    ycol = dataset.get("date_col") or "trade_date"   # 规范化后的名字, 见 _post_process
    sql = f"SELECT * FROM {table}"
    tmp_suffix = ".__writing__"
    writers: dict[str, object] = {}
    paths: dict[str, pathlib.Path] = {}
    schema = None
    counts: dict[str, int] = {}
    dbtypes = _db_column_types(engine, table)

    def _year_of(v):
        """取年份。_post_process 已把 V_DATE 转成 datetime 并改名 trade_date,
        所以这里既要认 Timestamp 也要认没转成功时残留的 'YYYYMMDD' 字符串。"""
        if v is None or (isinstance(v, float) and pd.isna(v)) or pd.isna(v):
            return f"_null_{ycol.lower()}"
        if hasattr(v, "year"):
            return str(v.year)
        s = str(v)
        return s[:4] if len(s) >= 4 and s[:4].isdigit() else f"_null_{ycol.lower()}"

    try:
        for chunk in pd.read_sql(sql, engine, chunksize=chunksize):
            if _STOP.is_set():
                raise KeyboardInterrupt("用户中断")
            # 必须走 _post_process: 它做剔除内部字段 / 列名小写 / v_date→trade_date 重命名。
            # 不走的话 scan 落地的列名是原始的 V_DATE, 与已有 28 个年份文件 (trade_date)
            # 对不上, 覆盖度校验会直接报"找不到 trade_date", 下游读取也全断。
            chunk = _coerce_by_db_types(_post_process(chunk, key), dbtypes)
            col = next((c for c in chunk.columns if c.upper() == ycol.upper()), None)
            if col is None:
                raise KeyError(f"{table} 无日期列 {ycol}; 实际列 {list(chunk.columns)[:10]}")
            keys = chunk[col].map(_year_of)
            for k, sub in chunk.groupby(keys, sort=False):
                tb = pa.Table.from_pandas(sub, preserve_index=False)
                if schema is None:
                    schema = pa.schema(
                        [pa.field(f.name, pa.float64(), nullable=True)
                         if pa.types.is_null(f.type) else f for f in tb.schema],
                        metadata=tb.schema.metadata)
                tb = tb.cast(schema)
                if k not in writers:
                    rel = dataset["path"].format(year=k) + ".parquet"
                    out = staging / rel
                    out.parent.mkdir(parents=True, exist_ok=True)
                    paths[k] = out
                    writers[k] = pq.ParquetWriter(
                        str(out) + tmp_suffix, schema, compression="zstd")
                    counts[k] = 0
                writers[k].write_table(tb)
                counts[k] += len(sub)
    finally:
        for w in writers.values():
            w.close()

    # 全部写完才改名 —— 中断留下的是 .__writing__, 不会被当成完成品
    out: dict[str, tuple] = {}
    for k, n in counts.items():
        tmp = pathlib.Path(str(paths[k]) + tmp_suffix)
        tmp.replace(paths[k])
        out[k] = (str(paths[k].relative_to(staging)), n)
    return out


def export_scan(engine, key, dataset, staging, dry_run=False):
    """scan 模式导一个数据集, 写完逐年过覆盖度门。返回 (results, failed_coverage)。"""
    if dry_run:
        print(f"  [DRY-RUN] 一次全表扫描: SELECT * FROM "
              f"{dataset.get('source_table') or dataset.get('table')}")
        return [(dataset["path"].format(year="YYYY") + ".parquet", 0)], []

    cs = dataset.get("chunksize") or 200000
    min_days = dataset.get("min_days_per_year", 200)
    min_span = dataset.get("min_month_span", 10)
    t0 = time.time()
    got = _save_scan_split(engine, key, dataset, staging, cs)
    n = sum(v[1] for v in got.values())
    print(f"  [一次扫描] {n:,} 行 → {len(got)} 个年份片 ({time.time()-t0:.0f}s)")

    results, failed = [], []
    for k, (rel, rows) in sorted(got.items()):
        results.append((rel, rows))
        if not k.isdigit():
            continue                       # NULL 日期片不参与年度覆盖度校验
        ok, msg = _verify_year_coverage(staging / rel, int(k), min_days, min_span)
        if not ok:
            failed.append((int(k), msg))
            print(f"    ✗ {k} 覆盖度未过: {msg}")
    return results, failed



def export_scan_shim(engine, key, dataset, staging, year_end, dry_run=False,
                     quarterly=True, force_years=None, skip_existing=False):
    """把 export_scan 套成 export_by_year 的签名 —— scan 不需要 year_end/quarterly/
    force_years (一次扫全表, 年份由数据决定), 但主循环按老签名调用。"""
    return export_scan(engine, key, dataset, staging, dry_run=dry_run)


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
        # 抛错而不是 return [], []: 空返回既不记失败也不影响退出码, 整个数据集
        # 就这么无声消失了 (wind 2026-09-11 那轮 21 个数据集即此)。
        raise RuntimeError(
            "无法从库中探测数据起点 (SQL 里找不到 SUBSTR(列,1,4|6) 或 "
            "`<列> >= :<绑定名>` 形态, 或表不存在/无权限)。不猜起点以免静默截断")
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
        "source": "MKT Oracle",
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


def _warn_foreign_parts(output: Path, base: str) -> None:
    """同目录里有**别轮**导出留下的分片就吼一声。

    ★ 2026-09-15 教训: 包名原来写死成 `<源>_export.partNNN.bin` 不带时间戳,
      两轮导出落在同一个 output 目录会**同名互相覆盖**。实际后果: C_EX_Stock 那轮的
      part001-017 覆盖了 9 表包的同名分片, 9 表包从此永远拼不起来 (gzip 在 017 处
      报 data stream error), 白折腾了好几轮传输。现在包名带时间戳, 不会再撞;
      这里再补一道提示, 免得旧分片混在里面让人误以为是同一个包。
    """
    others = sorted({p.name.split(".part")[0] for p in output.glob("*.part*.bin")
                     if not p.name.startswith(base)})
    if others:
        print(f"  ⚠ {output} 里还有别轮导出的分片: {others}")
        print(f"    本轮是 {base}.partNNN.bin —— 搬运时**按前缀分开**, 不同轮的分片"
              f"拼在一起会 gzip 报错")


def package_and_split(staging, output, max_bytes):
    output.mkdir(parents=True, exist_ok=True)
    # 包名带时间戳 —— 见 _warn_foreign_parts 的注释, 不带的话两轮导出会同名互相覆盖
    base = f"mkt_export_{datetime.now():%Y%m%d_%H%M%S}"
    _warn_foreign_parts(output, base)
    tar_gz_path = output / f"{base}.tar.gz"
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
            part_path = output / f"{base}.part{i:03d}.bin"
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
    parser.add_argument("--arraysize", type=int, default=50000,
                        help="每次网络往返取回行数 (oracledb 原生默认才 100)")
    parser.add_argument("--conn-str", help="连接串 (最高优先级)")
    parser.add_argument("--config", help=f"凭据配置文件 (默认找 {CONFIG_FILE_NAME})")
    parser.add_argument("--only", nargs="+", help="仅导出指定数据集（用 --list 查看）")
    parser.add_argument("--exclude", nargs="+", help="排除指定数据集")
    parser.add_argument("--max-mb", type=int, default=MAX_MB)
    parser.add_argument("--year-end", type=int, default=YEAR_END)
    parser.add_argument("--scan", action="store_true",
                        help="一次全表扫描内部按年分流。**默认关闭** —— DBA 对全表扫描告警 (2026-09-10)。仅在 probe_index.py 确认该表日期列无索引 (按年分片同样是全表扫描, 且要扫 N 次) 时才值得开。。默认一次全表扫描内部按年分流 —— "
                             "SUBSTR(V_DATE,1,4)=:year 对列套函数索引失效, edbdata 70+ 个分片"
                             "就是把整张表扫 70 遍")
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
                        default=None, metavar="N",
                        help="增量模式: 只导最近 N 个**交易日**内的行 (默认 10), "
                             "自动禁用 quarterly。条件 = 业务日期窗口 ∪ 更新时间窗口, "
                             "产出 <数据集>/incr.parquet, 本地 mkt_merge_incr.py 合并。")
    parser.add_argument("--since", metavar="YYYY-MM-DD",
                        help="直接指定增量窗口起点 (含), 跳过交易日历回推; 与 -i 二选一")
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

    is_incr = args.incremental is not None or bool(args.since)
    incr_days = args.incremental if args.incremental is not None else 0
    print("=" * 60)
    print("MKT 库导出")
    print(f"  数据集: {', '.join(targets)}")
    if is_incr:
        print(f"  模式: 增量 ("
              + (f"起点 {args.since}" if args.since else f"最近 {incr_days} 个交易日")
              + ", 自动禁用 quarterly)")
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
        engine = create_engine(resolve_conn_str(args.conn_str, args.config),
                               pool_size=1)
        _tune_fetch(engine, args.arraysize)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM DUAL"))
        print("[Oracle] 已连接 MKT")
    else:
        engine = None
        print("[DRY-RUN 模式]")

    _since_dt = None
    if is_incr:
        _since_dt = (resolve_since(engine, incr_days, args.since) if not args.dry_run
                     else datetime.now() - timedelta(days=max(incr_days, 1) * 2))

    all_results = []
    all_failed_coverage = []
    failed = []
    _install_sigint()
    for key in targets:
        if _STOP.is_set():
            print("[中断] 跳过剩余数据集")
            break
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
                    engine, key, ds, STAGING_DIR, _since_dt, args.dry_run, incr_days
                )
            elif ds["type"] == "by_year":
                results, failed_coverage = (
                    export_scan_shim if args.scan else export_by_year)(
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
                               lookback_days=incr_days)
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

    # 只在全部成功时清 staging。2026-09-14 gogoal 事故: 数据全导完、tar.gz 也打好了,
    # 切分时磁盘满导致终止, 而这行原本是无条件执行的 —— staging 连同已导数据一起没了,
    # 续跑只能从头重拉。有失败就留着, 代价只是占点盘, 比重导一轮便宜得多。
    if failed:
        print(f"\n[保留] {STAGING_DIR} 未清理 ({len(failed)} 个失败), "
              f"修好后重跑会复用已导出的部分")
    else:
        shutil.rmtree(STAGING_DIR, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
