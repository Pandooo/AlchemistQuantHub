#!/usr/bin/env python3
"""Wind 金融数据库一键导出脚本（自包含，单文件部署）。

> AQH 内置 (2026-05-12 从 AlchemistAutoQuant 物理迁移)
> 配套位置: agent/plugins/common/auto-data/skills/wind/scripts/wind_export.py
> 本机导入侧: agent/plugins/common/auto-data/skills/wind/scripts/wind_import.py + wind_merge_incr.py
> 远端导出 → 邮件搬运 tar.gz → AQH 本地 wind_import → .data/raw/wind/

将此文件复制到 Wind 数据库 (Oracle 11.x) 可达的环境中执行 (非 AQH 本机)。
Oracle → parquet (zstd) → tar.gz → ≤48MB 分片 → 邮件搬运。

Wind 表直接包含 S_INFO_WINDCODE，无需 JOIN SecuMain，SQL 均为简单 SELECT。

依赖 (仅在远端 Oracle 服务器侧): pip install oracledb sqlalchemy pandas pyarrow

用法:
    python3 wind_export.py --list
    python3 wind_export.py --only stock_basic eod_prices bs is cf
    python3 wind_export.py --only index_all --year-start 2000
    python3 wind_export.py --only legacy_single_factors_daily --year-start 2000
    python3 wind_export.py --only bs is cf --year-start 2015
    python3 wind_export.py --dry-run --only stock_basic
    python3 wind_export.py --max-mb 40

    # 增量模式 — 仅导出最近 N 天 (默认 10):
    python3 wind_export.py --incremental
    python3 wind_export.py -i 30                         # 最近 30 天
    python3 wind_export.py -i 30 --only eod_prices bs is cf
    python3 wind_export.py -i 30 --only index_all
    # 注: year_range 类型 (TRADE_DT VARCHAR8) 走 TRADE_DT >= TO_CHAR(SYSDATE-N,'YYYYMMDD') 真正增量
    #     year_substr 类型 (REPORT_PERIOD 报告期) 退化为重拉本年, 因为财报数据按报告期编排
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
from concurrent.futures import ThreadPoolExecutor, as_completed
import traceback
from datetime import datetime
import pathlib
from pathlib import Path

import pandas as pd

# =============================================================================
# 配置区
# =============================================================================
# Oracle Thick Mode (需要 Oracle Instant Client)
ORACLE_CLIENT_DIR = None  # 如需指定: "/path/to/oracle/client"

# Wind 数据库连接 (Oracle 11.x)
# 凭据一律外置 —— 2026-09-09 之前这里硬编码着账号密码, 而本文件在 git 里。
# ⚠ git 历史里仍有旧的明文凭据, 需单独轮换, 改这个文件删不掉历史。
CONFIG_FILE_NAME = "wind_export_config.json"   # 与本脚本同目录 / CWD, 模板见 .example
CONFIG_PATH_ENV = "WIND_EXPORT_CONFIG"         # 显式指定配置文件路径
DEFAULT_ORACLE_PORT = 1521

_CONN_HINT = f"""Wind Oracle 连接凭据未配置。任选一种 (优先级从高到低):

  1) 命令行直接给完整连接串:
       python3 wind_export.py --conn-str 'oracle+oracledb://<user>:<pwd>@(DESCRIPTION=...)' ...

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
       export WIND_ORACLE_USER=<用户名>
       export WIND_ORACLE_PASSWORD=<密码>
       export WIND_ORACLE_HOST=<主机 IP>
       export WIND_ORACLE_SERVICE_NAME=<服务名>
       export WIND_ORACLE_PORT={DEFAULT_ORACLE_PORT}          # 可选
       # 或整串: export WIND_ORACLE_CONN_STR='oracle+oracledb://...'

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
        "conn_str": "WIND_ORACLE_CONN_STR",
        "user": "WIND_ORACLE_USER",
        "password": "WIND_ORACLE_PASSWORD",
        "host": "WIND_ORACLE_HOST",
        "port": "WIND_ORACLE_PORT",
        "service_name": "WIND_ORACLE_SERVICE_NAME",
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


# 年份范围 (时序数据按年导出)
YEAR_END = datetime.now().year + 1

# 输出
OUTPUT_DIR = Path("./wind_packages")
STAGING_DIR = Path("./wind_staging")
MAX_MB = 48  # 每包上限 (MB)，留 2MB headroom

_INCR_META: dict[str, dict] = {}  # 增量元数据 (export_incremental 填充, create_manifest 读取)

# Wind 内部管理字段 — 导出时剔除 (大小写不敏感)
WIND_DROP_COLS = {"OBJECT_ID", "OPDATE", "OPMODE", "SEC_ID"}

# VARCHAR(8) 日期列后缀 — 自动转 datetime
DATE_COL_SUFFIXES = ("_DT", "_DATE", "_LISTDATE", "_DELISTDATE")


# =============================================================================
# 工具函数
# =============================================================================
def _convert_dates(df: pd.DataFrame) -> pd.DataFrame:
    """将 Wind VARCHAR(8) 'YYYYMMDD' 日期列转为 datetime。"""
    for col in df.columns:
        col_upper = col.upper()
        if any(col_upper.endswith(sfx) for sfx in DATE_COL_SUFFIXES):
            if df[col].dtype == object:
                df[col] = pd.to_datetime(df[col], format="%Y%m%d", errors="coerce")
    return df



# ★ 按年/按季的日期条件一律用**半开区间**, 不用 SUBSTR(col,1,4)=:year (2026-09-10):
#   对列套函数会让索引失效, 每个分片都退化成一次全表扫描, DBA 会告警。
#   这些日期列是定长零填充的 VARCHAR 'YYYYMMDD', 字典序即时间序, 字符串比较照样 sargable。
#   参数用 'YYYYMMDD' 字符串: y0='20240101' y1='20250101' / q0='20240101' q1='20240401'。
# =============================================================================
# SQL 定义
# =============================================================================
def _sql_stock_basic():
    # 注: IS_PROFITLISTING 在部分 Wind 库版本未上线 (ORA-00904), 已移除以保证兼容性。
    # 该字段语义: 判断证券上市时是否已实现盈利 (0/1), 不影响主流程。
    return """
SELECT S_INFO_WINDCODE, S_INFO_CODE, S_INFO_NAME, S_INFO_COMPNAME, S_INFO_COMPNAMEENG,
       S_INFO_EXCHMARKET, S_INFO_LISTBOARD, IS_SHSC,
       S_INFO_LISTDATE, S_INFO_DELISTDATE,
       S_INFO_PINYIN, CRNCY_CODE, S_INFO_COMPCODE
FROM AShareDescription
ORDER BY S_INFO_WINDCODE"""


def _sql_eod_prices():
    return """
SELECT S_INFO_WINDCODE, TRADE_DT,
       S_DQ_PRECLOSE, S_DQ_OPEN, S_DQ_HIGH, S_DQ_LOW, S_DQ_CLOSE,
       S_DQ_CHANGE, S_DQ_PCTCHANGE, S_DQ_VOLUME, S_DQ_AMOUNT,
       S_DQ_ADJPRECLOSE, S_DQ_ADJOPEN, S_DQ_ADJHIGH, S_DQ_ADJLOW,
       S_DQ_ADJCLOSE, S_DQ_ADJFACTOR, S_DQ_AVGPRICE,
       S_DQ_TRADESTATUS, S_DQ_TRADESTATUSCODE, S_DQ_LIMIT, S_DQ_STOPPING
FROM AShareEODPrices
WHERE TRADE_DT >= :year_start AND TRADE_DT <= :year_end
ORDER BY S_INFO_WINDCODE, TRADE_DT"""


def _sql_bs():
    return """
SELECT * FROM AShareBalanceSheet
WHERE REPORT_PERIOD >= :y0 AND REPORT_PERIOD < :y1
ORDER BY S_INFO_WINDCODE, REPORT_PERIOD, STATEMENT_TYPE"""


def _sql_is():
    return """
SELECT * FROM AShareIncome
WHERE REPORT_PERIOD >= :y0 AND REPORT_PERIOD < :y1
ORDER BY S_INFO_WINDCODE, REPORT_PERIOD, STATEMENT_TYPE"""


def _sql_cf():
    return """
SELECT * FROM AShareCashFlow
WHERE REPORT_PERIOD >= :y0 AND REPORT_PERIOD < :y1
ORDER BY S_INFO_WINDCODE, REPORT_PERIOD, STATEMENT_TYPE"""


def _sql_fin_indicator():
    return """
SELECT * FROM AShareFinancialIndicator
WHERE REPORT_PERIOD >= :y0 AND REPORT_PERIOD < :y1
ORDER BY S_INFO_WINDCODE, REPORT_PERIOD"""


def _sql_eod_derivative():
    return """
SELECT * FROM AShareEODDerivativeIndicator
WHERE TRADE_DT >= :year_start AND TRADE_DT <= :year_end
ORDER BY S_INFO_WINDCODE, TRADE_DT"""


def _sql_fin_derivative():
    """A股财务衍生指标 (AShareFinancialderivative) — 含 FCFF/FCFE/EBIT/营运资金等。

    表 DDL 关键点（与 bs/is/cf 不同）:
    - 无 REPORT_PERIOD 字段，用 ENDDATE VARCHAR2(8) 作为截止日期
    - 无 S_INFO_WINDCODE，仅有 S_INFO_COMPCODE (VARCHAR2(10))，本地 JOIN stock_basic 取 wind_code
    - INTERVAL_LENGTH 区分报告期类型 (3/6/9/12 → 季/中/三季/年报)
    - 物理主键 OBJECT_ID，语义唯一键 COMPCODE+BEGINDATE+ENDDATE+STATEMENT_TYPE+REPORT_TYPE
    """
    return """
SELECT * FROM AShareFinancialderivative
WHERE ENDDATE >= :y0 AND ENDDATE < :y1
ORDER BY S_INFO_COMPCODE, ENDDATE, STATEMENT_TYPE, REPORT_TYPE"""


def _sql_capitalization():
    return """
SELECT * FROM AShareCapitalization
ORDER BY S_INFO_WINDCODE, CHANGE_DT"""


def _sql_freefloat():
    return """
SELECT * FROM AShareFreeFloat
ORDER BY S_INFO_WINDCODE, CHANGE_DT"""


def _sql_dividend():
    # 该表实际字段 EX_DT (除权除息日, VARCHAR8) — 非 EX_DATE; ANN_DT 为最新公告日
    return """
SELECT * FROM AShareDividend
ORDER BY S_INFO_WINDCODE, EX_DT"""


def _sql_industries():
    return """
SELECT * FROM AShareIndustriesClass
ORDER BY S_INFO_WINDCODE, ENTRY_DT"""


def _sql_consensus():
    return """
SELECT * FROM AShareConsensusData
WHERE EST_DT >= :y0 AND EST_DT < :y1
ORDER BY S_INFO_WINDCODE, EST_DT, EST_REPORT_DT"""


def _sql_consensus_rolling():
    """A股滚动一致预测全表 (AShareConsensusRollingData).

    旧基础因子池使用该表的 ROLLING_TYPE='YOY'/'YOY2' 生成 Wind FY1/FY2
    净利润/营收同比预测。这里导出全表，不只取旧因子当前用到的列，避免再次
    因精简字段造成信息降维。
    """
    return """
SELECT * FROM AShareConsensusRollingData
WHERE EST_DT >= :y0 AND EST_DT < :y1
ORDER BY S_INFO_WINDCODE, EST_DT, ROLLING_TYPE"""


def _sql_profit_express():
    return """
SELECT * FROM AShareProfitExpress
WHERE REPORT_PERIOD >= :y0 AND REPORT_PERIOD < :y1
ORDER BY S_INFO_WINDCODE, REPORT_PERIOD"""


def _sql_profit_notice():
    return """
SELECT * FROM AShareProfitNotice
WHERE S_PROFITNOTICE_PERIOD >= :y0 AND S_PROFITNOTICE_PERIOD < :y1
ORDER BY S_INFO_WINDCODE, S_PROFITNOTICE_DATE, S_PROFITNOTICE_PERIOD"""


def _sql_stock_repo():
    """A股股份回购 (ASHARESTOCKREPO, 2026-06-11 接入, 交叉验证米筐/聚源).

    EVENT_ID=事件级关联键; STATUS=进度类型代码; STOCK_REPO_OBJECTIVE_CODE=
    结构化回购目的码; REPURCHASE_FUNDS_RATIO/SHARES_RATIO=占预计比例 (完成率);
    枚举解码走 ASHARETYPECODE (type_code 数据集)。事件表全量小, snapshot。
    """
    return """
SELECT OBJECT_ID, S_INFO_WINDCODE, EVENT_ID,
    ANN_DT, END_DT, EXP_DT, STATUS,
    QTY, AMT, S_DQ_HIGH, S_DQ_LOW, CRNCY_CODE,
    STOCK_REPO_OBJECTIVE_CODE, S_SHARE_LSTTYPECODE,
    TOTAL_SHARE_RATIO, REPURCHASE_FUNDS_RATIO, REPURCHASE_SHARES_RATIO,
    EXP_QTY, OPDATE
FROM ASHARESTOCKREPO
ORDER BY ANN_DT, S_INFO_WINDCODE"""


def _sql_type_code():
    """Wind 全库类型码字典 (ASHARETYPECODE) — 解码 STATUS/OBJECTIVE_CODE 等枚举。"""
    return """
SELECT * FROM ASHARETYPECODE
ORDER BY S_TYPCODE"""


def _sql_index_basic():
    return """
SELECT * FROM AIndexDescription
ORDER BY S_INFO_WINDCODE"""


def _sql_index_eod():
    return """
SELECT * FROM AIndexEODPrices
WHERE TRADE_DT >= :year_start AND TRADE_DT <= :year_end
ORDER BY S_INFO_WINDCODE, TRADE_DT"""


def _sql_index_members():
    return """
SELECT * FROM AIndexMembers
ORDER BY S_INFO_WINDCODE, S_CON_WINDCODE"""


def _sql_index_valuation():
    return """
SELECT * FROM AIndexValuation
WHERE TRADE_DT >= :year_start AND TRADE_DT <= :year_end
ORDER BY S_INFO_WINDCODE, TRADE_DT"""


def _sql_index_wind_industries_eod():
    """Wind 行业/自编指数全量日行情。

    raw 层保持供应商原表结构；总市值等估值字段从 AIndexValuation
    单独导出，消费层按需 JOIN。
    """
    return """
SELECT * FROM AIndexWindIndustriesEOD
WHERE TRADE_DT >= :year_start AND TRADE_DT <= :year_end
ORDER BY S_INFO_WINDCODE, TRADE_DT"""


def _sql_index_members_wind():
    """万得自编指数成分全量快照。"""
    return """
SELECT * FROM AIndexMembersWIND
ORDER BY F_INFO_WINDCODE, S_CON_WINDCODE, S_CON_INDATE"""


def _sql_index_eod_wanda():
    """LEGACY: 万得全A (881001.WI) 日行情 + 总市值。

    新维护入口使用 index_wind_industries_eod / index_all；该数据集仅为旧消费方兼容。
    换手率 = s_dq_amount / mv_total。
    """
    return """
SELECT a.S_INFO_WINDCODE, a.TRADE_DT,
       a.S_DQ_PRECLOSE, a.S_DQ_OPEN, a.S_DQ_HIGH, a.S_DQ_LOW, a.S_DQ_CLOSE,
       a.S_DQ_CHANGE, a.S_DQ_PCTCHANGE, a.S_DQ_VOLUME, a.S_DQ_AMOUNT,
       b.MV_TOTAL
FROM AIndexWindIndustriesEOD a
LEFT JOIN AIndexValuation b
  ON a.S_INFO_WINDCODE = b.S_INFO_WINDCODE AND a.TRADE_DT = b.TRADE_DT
WHERE a.S_INFO_WINDCODE = '881001.WI'
  AND a.TRADE_DT >= :year_start AND a.TRADE_DT <= :year_end
ORDER BY a.TRADE_DT"""


def _sql_hk_stock_basic():
    """港股基本信息 (HKShareDescription) — OV 结构，直接含 S_INFO_WINDCODE。"""
    return """
SELECT * FROM HKShareDescription
ORDER BY S_INFO_WINDCODE"""


def _sql_hk_bs():
    """港股资产负债表 (HKGSDBalanceSheet).

    主键: S_INFO_COMPCODE + REPORT_PERIOD + REPORT_TYPE + STATEMENT_TYPE
    注意: 无 S_INFO_WINDCODE, 下游 JOIN hk_eq_stock_basicinfo 取 wind_code.
    """
    return """
SELECT * FROM HKGSDBalanceSheet
WHERE REPORT_PERIOD >= :y0 AND REPORT_PERIOD < :y1
ORDER BY S_INFO_COMPCODE, REPORT_PERIOD, REPORT_TYPE, STATEMENT_TYPE"""


def _sql_hk_is():
    """港股损益表 (HKGSDIncome).

    主键: S_INFO_COMPCODE + BEGIN_DT + END_DT + REPORT_TYPE + STATEMENT_TYPE
    按 END_DT 年份切分. 无 S_INFO_WINDCODE.
    """
    return """
SELECT * FROM HKGSDIncome
WHERE END_DT >= :y0 AND END_DT < :y1
ORDER BY S_INFO_COMPCODE, END_DT, REPORT_TYPE, STATEMENT_TYPE"""


def _sql_hk_cf():
    """港股现金流量表 (HKGSDCashFlow).

    主键: S_INFO_COMPCODE + BEGIN_DT + END_DT + REPORT_TYPE + STATEMENT_TYPE
    按 END_DT 年份切分. 无 S_INFO_WINDCODE.
    """
    return """
SELECT * FROM HKGSDCashFlow
WHERE END_DT >= :y0 AND END_DT < :y1
ORDER BY S_INFO_COMPCODE, END_DT, REPORT_TYPE, STATEMENT_TYPE"""


def _sql_fund_basic():
    return """
SELECT * FROM ChinaMutualFundDescription
ORDER BY F_INFO_WINDCODE"""


def _sql_fund_nav():
    return """
SELECT * FROM ChinaMutualFundNAV
WHERE PRICE_DATE >= :year_start AND PRICE_DATE <= :year_end
ORDER BY F_INFO_WINDCODE, PRICE_DATE"""


def _sql_fund_stock_portfolio():
    return """
SELECT * FROM ChinaMutualFundStockPortfolio
WHERE F_PRT_ENDDATE >= :y0 AND F_PRT_ENDDATE < :y1
ORDER BY S_INFO_WINDCODE, F_PRT_ENDDATE, S_INFO_STOCKWINDCODE"""


def _sql_fund_asset_portfolio():
    return """
SELECT * FROM ChinaMutualFundAssetPortfolio
WHERE F_PRT_ENDDATE >= :y0 AND F_PRT_ENDDATE < :y1
ORDER BY S_INFO_WINDCODE, F_PRT_ENDDATE"""


def _sql_stock_moneyflow_1d():
    """A股资金流向 (AShareMoneyFlow) — 按年导出, 含主动买卖 *_ACT 字段.

    字段说明:
    - BUY/SELL_VALUE_*_ORDER 系列: 买卖金额 (万元), 含主动+被动
    - BUY/SELL_VALUE_*_ORDER_ACT 系列: 买卖金额 (万元), 仅主动委买 (口径 C 核心)
    - BUY/SELL_VOLUME_*_ORDER 系列: 成交量 (手), 含主动+被动
    - BUY/SELL_VOLUME_*_ORDER_ACT 系列: 成交量 (万股), 仅主动 (单位与基础不同!)
    - TOT_VOLUME_BID / TOT_VOLUME_ASK 有值率 0%, 已排除
    - OBJECT_ID / OPDATE / OPMODE / SEC_ID 由 _post_process 自动剔除

    主键: S_INFO_WINDCODE + TRADE_DT
    分区: by_year (按 TRADE_DT 年份, year_range 方案)
    数据量: ~120万行/年
    """
    return """
SELECT S_INFO_WINDCODE, TRADE_DT,
       BUY_VALUE_EXLARGE_ORDER,    SELL_VALUE_EXLARGE_ORDER,
       BUY_VALUE_LARGE_ORDER,      SELL_VALUE_LARGE_ORDER,
       BUY_VALUE_MED_ORDER,        SELL_VALUE_MED_ORDER,
       BUY_VALUE_SMALL_ORDER,      SELL_VALUE_SMALL_ORDER,
       BUY_VOLUME_EXLARGE_ORDER,   SELL_VOLUME_EXLARGE_ORDER,
       BUY_VOLUME_LARGE_ORDER,     SELL_VOLUME_LARGE_ORDER,
       BUY_VOLUME_MED_ORDER,       SELL_VOLUME_MED_ORDER,
       BUY_VOLUME_SMALL_ORDER,     SELL_VOLUME_SMALL_ORDER,
       TRADES_COUNT,
       BUY_TRADES_EXLARGE_ORDER,   SELL_TRADES_EXLARGE_ORDER,
       BUY_TRADES_LARGE_ORDER,     SELL_TRADES_LARGE_ORDER,
       BUY_TRADES_MED_ORDER,       SELL_TRADES_MED_ORDER,
       BUY_TRADES_SMALL_ORDER,     SELL_TRADES_SMALL_ORDER,
       VOLUME_DIFF_SMALL_TRADER,       VOLUME_DIFF_SMALL_TRADER_ACT,
       VOLUME_DIFF_MED_TRADER,         VOLUME_DIFF_MED_TRADER_ACT,
       VOLUME_DIFF_LARGE_TRADER,       VOLUME_DIFF_LARGE_TRADER_ACT,
       VOLUME_DIFF_INSTITUTE,          VOLUME_DIFF_INSTITUTE_ACT,
       VALUE_DIFF_SMALL_TRADER,        VALUE_DIFF_SMALL_TRADER_ACT,
       VALUE_DIFF_MED_TRADER,          VALUE_DIFF_MED_TRADER_ACT,
       VALUE_DIFF_LARGE_TRADER,        VALUE_DIFF_LARGE_TRADER_ACT,
       VALUE_DIFF_INSTITUTE,           VALUE_DIFF_INSTITUTE_ACT,
       S_MFD_INFLOWVOLUME,             NET_INFLOW_RATE_VOLUME,
       S_MFD_INFLOW_OPENVOLUME,        OPEN_NET_INFLOW_RATE_VOLUME,
       S_MFD_INFLOW_CLOSEVOLUME,       CLOSE_NET_INFLOW_RATE_VOLUME,
       S_MFD_INFLOW,                   NET_INFLOW_RATE_VALUE,
       S_MFD_INFLOW_OPEN,              OPEN_NET_INFLOW_RATE_VALUE,
       S_MFD_INFLOW_CLOSE,             CLOSE_NET_INFLOW_RATE_VALUE,
       MONEYFLOW_PCT_VOLUME,           OPEN_MONEYFLOW_PCT_VOLUME,
       CLOSE_MONEYFLOW_PCT_VOLUME,     MONEYFLOW_PCT_VALUE,
       OPEN_MONEYFLOW_PCT_VALUE,       CLOSE_MONEYFLOW_PCT_VALUE,
       S_MFD_INFLOWVOLUME_LARGE_ORDER, NET_INFLOW_RATE_VOLUME_L,
       S_MFD_INFLOW_LARGE_ORDER,       NET_INFLOW_RATE_VALUE_L,
       MONEYFLOW_PCT_VOLUME_L,         MONEYFLOW_PCT_VALUE_L,
       S_MFD_INFLOW_OPENVOLUME_L,      OPEN_NET_INFLOW_RATE_VOLUME_L,
       S_MFD_INFLOW_OPEN_LARGE_ORDER,  OPEN_NET_INFLOW_RATE_VALUE_L,
       OPEN_MONEYFLOW_PCT_VOLUME_L,    OPEN_MONEYFLOW_PCT_VALUE_L,
       S_MFD_INFLOW_CLOSEVOLUME_L,     CLOSE_NET_INFLOW_RATE_VOLUME_L,
       S_MFD_INFLOW_CLOSE_LARGE_ORDER, CLOSE_NET_INFLOW_RATE_VALU_L,
       CLOSE_MONEYFLOW_PCT_VOLUME_L,   CLOSE_MONEYFLOW_PCT_VALUE_L,
       BUY_VALUE_EXLARGE_ORDER_ACT,    SELL_VALUE_EXLARGE_ORDER_ACT,
       BUY_VALUE_LARGE_ORDER_ACT,      SELL_VALUE_LARGE_ORDER_ACT,
       BUY_VALUE_MED_ORDER_ACT,        SELL_VALUE_MED_ORDER_ACT,
       BUY_VALUE_SMALL_ORDER_ACT,      SELL_VALUE_SMALL_ORDER_ACT,
       BUY_VOLUME_EXLARGE_ORDER_ACT,   SELL_VOLUME_EXLARGE_ORDER_ACT,
       BUY_VOLUME_LARGE_ORDER_ACT,     SELL_VOLUME_LARGE_ORDER_ACT,
       BUY_VOLUME_MED_ORDER_ACT,       SELL_VOLUME_MED_ORDER_ACT,
       BUY_VOLUME_SMALL_ORDER_ACT,     SELL_VOLUME_SMALL_ORDER_ACT
FROM AShareMoneyFlow
WHERE TRADE_DT >= :year_start AND TRADE_DT <= :year_end
ORDER BY S_INFO_WINDCODE, TRADE_DT"""


def _sql_opt_valuation_1d():
    """中国期权估值 (WINDCHINAOPTIONVALUATION) + 合约静态 (CHINAOPTIONDESCRIPTION) JOIN — 按年导出.

    设计目标: 一次性拿到每个期权合约每日的 IV + 5 希腊字母 + 理论价, 并绑定
              合约静态信息 (行权价/到期日/认购认沽/标的系列). 用于 dim4 的 ATM
              合约 IV 直取 + 精准 Delta 筛选, 取代 BSM 反算路径.

    字段说明 (JOIN 后的宽表):
    - TRADE_DT               交易日 (VARCHAR YYYYMMDD)
    - S_INFO_WINDCODE        月合约 Wind 代码 (如 510050C2508M02950.SH)
    - S_INFO_SCCODE          期权 Wind 代码 (标的系列, 如 510050.SH 对应 50ETF 期权系列)
    - S_INFO_CALLPUT         合约类别 (1=认购/Call 2=认沽/Put, 待内网校验)
    - S_INFO_STRIKEPRICE     行权价格
    - S_INFO_MATURITYDATE    到期日 (YYYYMMDD)
    - S_INFO_MONTH           交割月份 (YYYYMM)
    - S_INFO_COUNIT          合约单位 (张/手对应的标的数量)
    - ADJ_SIGN               合约调整标志 (A=已调整, 未调整为空)
    - W_ANAL_UNDERLYINGIMPLIEDVOL  隐含波动率 (十进制, 单位待内网核验)
    - THEORE_PRICE           理论价格
    - W_ANAL_DELTA           Delta
    - W_ANAL_GAMMA           Gamma
    - W_ANAL_VEGA            Vega
    - W_ANAL_THETA           Theta
    - W_ANAL_RHO             Rho

    主键: (wind_code, trade_dt)  -- 单合约单日唯一
    分区: by_year (按 TRADE_DT 年份)
    起始: 2015-02-09 (50ETF 期权上市首日, 与 gild opt_quote_1d 对齐)
    数据量估算: ~300k 行/年 (ETF+股指期权合约数 × 年交易日)
    """
    return """
SELECT
    v.TRADE_DT                           AS trade_dt,
    v.S_INFO_WINDCODE                    AS s_info_windcode,
    d.S_INFO_SCCODE                      AS sccode,
    d.S_INFO_NAME                        AS name,
    d.S_INFO_CALLPUT                     AS callput,
    d.S_INFO_STRIKEPRICE                 AS strike_price,
    d.S_INFO_MATURITYDATE                AS maturity_date,
    d.S_INFO_MONTH                       AS maturity_month,
    d.S_INFO_FTDATE                      AS first_trade_date,
    d.S_INFO_LASTTRADINGDATE             AS last_trading_date,
    d.S_INFO_EXERCISINGEND               AS exercising_end,
    d.S_INFO_EXCODE                      AS excode,
    d.S_INFO_EXNAME                      AS exname,
    d.S_INFO_COUNIT                      AS contract_unit,
    d.ADJ_SIGN                           AS adj_sign,
    v.W_ANAL_UNDERLYINGIMPLIEDVOL        AS iv,
    v.THEORE_PRICE                       AS theore_price,
    v.W_ANAL_DELTA                       AS delta,
    v.W_ANAL_GAMMA                       AS gamma,
    v.W_ANAL_VEGA                        AS vega,
    v.W_ANAL_THETA                       AS theta,
    v.W_ANAL_RHO                         AS rho
FROM WIND.WINDCHINAOPTIONVALUATION v
LEFT JOIN WIND.CHINAOPTIONDESCRIPTION d
    ON v.S_INFO_WINDCODE = d.S_INFO_WINDCODE
WHERE v.TRADE_DT >= :year_start AND v.TRADE_DT <= :year_end
ORDER BY v.TRADE_DT, v.S_INFO_WINDCODE"""


def _sql_opt_iv_1d():
    """中国期权隐含波动率 (COPTIONIMPLIEDVOLATILITY) — 按年导出.

    字段说明:
    - CONTRACT_ID        期权合约内部 ID
    - S_INFO_SCCODE      标准合约代码 (如 10000001.SH)
    - VOLATILITY_TYPE    波动率类型 (NUMBER(9,0), 枚举待内网确认)
    - TERM               期限字符串 (VARCHAR, 如 '30D' / '60D' / '90D')
    - W_ANAL_UNDERLYINGIMPLIEDVOL  隐含波动率 (NUMBER(20,4), 单位待确认: 小数 or 百分比)
    - APPLY_MODEL        定价模型 (VARCHAR, 枚举待内网确认)
    - SOURCE1            数据来源 (VARCHAR, 枚举待内网确认)
    - TRADE_DT           交易日 YYYYMMDD
    - OBJECT_ID / OPDATE / OPMODE 由 _post_process 自动剔除

    主键: (S_INFO_SCCODE, VOLATILITY_TYPE, TERM, TRADE_DT)
    分区: by_year (按 TRADE_DT 年份, year_range 方案)
    起始: 2015-02-09 (50ETF 期权上市首日)
    数据量: 估算数万~数十万行/年 (取决于品种覆盖和 TERM×VOLATILITY_TYPE 组合数)
    """
    return """
SELECT CONTRACT_ID, S_INFO_SCCODE, VOLATILITY_TYPE, TERM,
       W_ANAL_UNDERLYINGIMPLIEDVOL, APPLY_MODEL, SOURCE1, TRADE_DT
FROM WIND.COPTIONIMPLIEDVOLATILITY
WHERE TRADE_DT >= :year_start AND TRADE_DT <= :year_end
ORDER BY TRADE_DT, CONTRACT_ID, VOLATILITY_TYPE, TERM"""


def _sql_margintrade():
    """A股融资融券余量 (AShareMarginTrade) — 个股级日频, 2010-03-31 起.

    用途:
    - dim1 情绪维度账户数还原: 日频 S_MARGIN_TRADINGBALANCE 聚合全市场 -> M(t)
      与 iFinD EDB 年度开立信用证券账户数 C(t) 做回归, 拟合日频账户数
    - SPEC 2.2.1 S_MARGIN_PURCHWITHBORROWMONEY 因子直接消费 (全市场融资买入额)

    字段口径 (Wind 原文注释):
    - S_MARGIN_TRADINGBALANCE        融资余额(元)
    - S_MARGIN_PURCHWITHBORROWMONEY  融资买入额(元)
    - S_MARGIN_REPAYMENTTOBROKER     融资偿还额(元)
    - S_MARGIN_SECLENDINGBALANCE     融券余额(元)
    - S_MARGIN_SECLENDINGBALANCEVOL  融券余量(股)
    - S_MARGIN_SALESOFBORROWEDSEC    融券卖出量(股)
    - S_MARGIN_REPAYMENTOFBORROWSEC  融券偿还量(股)
    - S_MARGIN_MARGINTRADEBALANCE    两融余额合计(元)

    不纳入: 转融券(S_REFIN_*) 字段, 用途较窄且增加约 14 列宽度

    主键: (wind_code, trade_dt)
    分区: by_year (TRADE_DT 年度, year_range 方案)
    """
    return """
SELECT S_INFO_WINDCODE, TRADE_DT,
       S_MARGIN_TRADINGBALANCE,
       S_MARGIN_PURCHWITHBORROWMONEY,
       S_MARGIN_REPAYMENTTOBROKER,
       S_MARGIN_SECLENDINGBALANCE,
       S_MARGIN_SECLENDINGBALANCEVOL,
       S_MARGIN_SALESOFBORROWEDSEC,
       S_MARGIN_REPAYMENTOFBORROWSEC,
       S_MARGIN_MARGINTRADEBALANCE
FROM AShareMarginTrade
WHERE TRADE_DT >= :year_start AND TRADE_DT <= :year_end
ORDER BY S_INFO_WINDCODE, TRADE_DT"""


def _sql_strange_trade():
    """A股异动股票上榜 (ASHARESTRANGETRADE) — 全量快照, A股三所过滤。

    注意:
    - S_STRANGE_VOLUME 单位: 万股 (非手)
    - S_STRANGE_BGDATE / ENDDATE 为 YYYYMMDD 字符串 (structurer 负责转 date)
    - OBJECT_ID / OPDATE / OPMODE 由 _post_process 自动剔除
    - 分区策略: 按 S_STRANGE_ENDDATE 年度分区 (structurer 层处理)
    """
    return """
SELECT
    S_INFO_WINDCODE,
    S_STRANGE_BGDATE,
    S_STRANGE_ENDDATE,
    S_STRANGE_RANGE,
    S_STRANGE_VOLUME,
    S_STRANGE_AMOUNT,
    S_STRANGE_TRADERNAME,
    S_STRANGE_TRADERAMOUNT,
    S_STRANGE_BUYAMOUNT,
    S_STRANGE_SELLAMOUNT,
    S_VARIANT_TYPE
FROM WIND.ASHARESTRANGETRADE
WHERE S_INFO_WINDCODE LIKE '%.SH'
   OR S_INFO_WINDCODE LIKE '%.SZ'
   OR S_INFO_WINDCODE LIKE '%.BJ'
ORDER BY S_STRANGE_ENDDATE, S_INFO_WINDCODE"""


# =============================================================================
# 数据集注册表
# =============================================================================
# 参数方案:
#   "year_range" — 传 year_start/year_end (VARCHAR 日期范围，如 TRADE_DT)
#   "year_substr" — 传 year (SUBSTR 匹配，如 REPORT_PERIOD)
DATASETS = {
    "stock_basic": {
        "desc": "A股基本信息 (AShareDescription)",
        "type": "snapshot",
        "sql_fn": _sql_stock_basic,
        "path": "cn_eq_stock_basicinfo/all",
    },
    "eod_prices": {
        "desc": "A股日行情 (AShareEODPrices, 25列, 131万/年)",
        "type": "by_year",
        "sql_fn": _sql_eod_prices,
        "path": "cn_eq_stock_mktinfo_1d/{year}",
        "params": "year_range",
    },
    "bs": {
        "desc": "资产负债表 (AShareBalanceSheet)",
        "type": "by_year",
        "sql_fn": _sql_bs,
        "path": "cn_eq_stock_fininfo/bs/MRQ/{year}",
        "params": "year_substr",
        "incr_pub_col": "ANN_DT",  # 增量按公告日, 含跨年披露的年报
        "date_col": "report_period",
    },
    "is": {
        "desc": "利润表 (AShareIncome)",
        "type": "by_year",
        "sql_fn": _sql_is,
        "path": "cn_eq_stock_fininfo/is/MRQ/{year}",
        "params": "year_substr",
        "incr_pub_col": "ANN_DT",
        "date_col": "report_period",
    },
    "cf": {
        "desc": "现金流量表 (AShareCashFlow)",
        "type": "by_year",
        "sql_fn": _sql_cf,
        "path": "cn_eq_stock_fininfo/cf/MRQ/{year}",
        "params": "year_substr",
        "incr_pub_col": "ANN_DT",
        "date_col": "report_period",
    },
    "fin_indicator": {
        "desc": "财务指标 (AShareFinancialIndicator)",
        "type": "by_year",
        "sql_fn": _sql_fin_indicator,
        "path": "cn_eq_stock_finind/{year}",
        "params": "year_substr",
        "incr_pub_col": "ANN_DT",
        "date_col": "report_period",
    },
    "eod_derivative": {
        "desc": "估值指标 (AShareEODDerivativeIndicator)",
        "type": "by_year",
        "sql_fn": _sql_eod_derivative,
        "path": "cn_eq_stock_valinfo/{year}",
        "params": "year_range",
        "chunksize": 300000,  # 流式读写，防止 OOM
    },
    "fin_derivative": {
        "desc": "财务衍生指标 (AShareFinancialderivative, 含 FCFF/FCFE/EBIT/营运资金)",
        "type": "by_year",
        "sql_fn": _sql_fin_derivative,
        "path": "cn_eq_stock_finderiv/{year}",
        "params": "year_substr",
        # 注: 该表 DDL 无 ANN_DT 公告日字段 (只有 BEGINDATE/ENDDATE/FISCALYEAR)
        # 增量无法按公告日真增量, 退化为重拉 [当年-1, 当年] 2 年报告期 (含跨年披露)
        "incr_years": 2,
        "date_col": "enddate",
    },
    "capitalization": {
        "desc": "股本 (AShareCapitalization)",
        "type": "snapshot",
        "sql_fn": _sql_capitalization,
        "path": "cn_eq_stock_capitalization/all",
    },
    "freefloat": {
        "desc": "自由流通股本 (AShareFreeFloat)",
        "type": "snapshot",
        "sql_fn": _sql_freefloat,
        "path": "cn_eq_stock_freefloat/all",
    },
    "dividend": {
        "desc": "分红 (AShareDividend)",
        "type": "snapshot",
        "sql_fn": _sql_dividend,
        "path": "cn_eq_stock_dividinfo/all",
    },
    "industries": {
        "desc": "行业分类 (AShareIndustriesClass)",
        "type": "snapshot",
        "sql_fn": _sql_industries,
        "path": "cn_eq_stock_industries/all",
    },
    "consensus": {
        "desc": "一致预测汇总 (AShareConsensusData, 80+列, 91万/年)",
        "type": "by_year",
        "sql_fn": _sql_consensus,
        "path": "cn_eq_stock_consensus/{year}",
        "params": "year_substr",
        "chunksize": 200000,  # 流式读写，防止 OOM
        "incr_pub_col": "EST_DT",  # 预测发布日
        "date_col": "est_dt",
    },
    "consensus_rolling": {
        "desc": "A股滚动一致预测全表 (AShareConsensusRollingData, legacy YOY/YOY2)",
        "type": "by_year",
        "sql_fn": _sql_consensus_rolling,
        "path": "cn_eq_stock_consensus_rolling/{year}",
        "params": "year_substr",
        "chunksize": 200000,
        "incr_pub_col": "EST_DT",
        "date_col": "est_dt",
    },
    "profit_express": {
        "desc": "业绩快报 (AShareProfitExpress)",
        "type": "by_year",
        "sql_fn": _sql_profit_express,
        "path": "cn_eq_stock_profitexpress/{year}",
        "params": "year_substr",
        "incr_pub_col": "ANN_DT",  # 公告日
        "date_col": "report_period",
    },
    "profit_notice": {
        "desc": "业绩预告 (AShareProfitNotice)",
        "type": "by_year",
        "sql_fn": _sql_profit_notice,
        "path": "cn_eq_stock_profitnotice/{year}",
        "params": "year_substr",
        "incr_pub_col": "S_PROFITNOTICE_DATE",  # 预告发布日
        "date_col": "s_profitnotice_period",
    },
    "stock_repo": {
        "desc": "A股股份回购 (ASHARESTOCKREPO, EVENT_ID+结构化目的码+完成率比例, 交叉验证米筐/聚源)",
        "type": "snapshot",
        "sql_fn": _sql_stock_repo,
        "path": "cn_eq_stock_repo/all",
        "incr_pub_col": "OPDATE",
    },
    "type_code": {
        "desc": "Wind 类型码字典 (ASHARETYPECODE, 解码 STATUS/OBJECTIVE_CODE 枚举)",
        "type": "snapshot",
        "sql_fn": _sql_type_code,
        "path": "cn_meta_wind_typecode/all",
    },
    "index_basic": {
        "desc": "指数基本信息 (AIndexDescription)",
        "type": "snapshot",
        "sql_fn": _sql_index_basic,
        "path": "cn_eq_index_basicinfo/all",
    },
    "index_eod": {
        "desc": "指数日行情 (AIndexEODPrices)",
        "type": "by_year",
        "sql_fn": _sql_index_eod,
        "path": "cn_eq_index_mktinfo_1d/{year}",
        "params": "year_range",
        "merge_key": ["wind_code", "trade_dt"],
    },
    "index_members": {
        "desc": "指数成分 (AIndexMembers)",
        "type": "snapshot",
        "sql_fn": _sql_index_members,
        "path": "cn_eq_index_members/all",
    },
    "index_valuation": {
        "desc": "指数估值 (AIndexValuation)",
        "type": "by_year",
        "sql_fn": _sql_index_valuation,
        "path": "cn_eq_index_valinfo/{year}",
        "params": "year_range",
        "merge_key": ["wind_code", "trade_dt"],
    },
    "index_wind_industries_eod": {
        "desc": "Wind行业/自编指数日行情全表 (AIndexWindIndustriesEOD)",
        "type": "by_year",
        "sql_fn": _sql_index_wind_industries_eod,
        "path": "cn_eq_index_wind_industries_mktinfo_1d/{year}",
        "params": "year_range",
        "merge_key": ["wind_code", "trade_dt"],
    },
    "index_wind_members": {
        "desc": "万得自编指数成分全量 (AIndexMembersWIND)",
        "type": "snapshot",
        "sql_fn": _sql_index_members_wind,
        "path": "cn_eq_index_wind_members/all",
    },
    "index_eod_wanda": {
        "desc": "LEGACY 万得全A日行情+总市值 (881001.WI, 旧策略兼容; 新维护用 index_all)",
        "type": "by_year",
        "sql_fn": _sql_index_eod_wanda,
        "path": "cn_eq_index_wanda/{year}",
        "params": "year_range",
        "merge_key": ["wind_code", "trade_dt"],
    },
    "hk_stock_basic": {
        "desc": "港股基本信息 (HKShareDescription, 含 compcode JOIN 键)",
        "type": "snapshot",
        "sql_fn": _sql_hk_stock_basic,
        "path": "hk_eq_stock_basicinfo/all",
    },
    "hk_bs": {
        "desc": "港股资产负债表 (HKGSDBalanceSheet, 1.09万/年, 74列, 保留 object_id 区分多版本)",
        "type": "by_year",
        "sql_fn": _sql_hk_bs,
        "path": "hk_eq_stock_fininfo/bs/MRQ/{year}",
        "params": "year_substr",
        "preserve_cols": ["OBJECT_ID"],  # 源端同业务键多版本, 保留物理主键
    },
    "hk_is": {
        "desc": "港股损益表 (HKGSDIncome, 1.26万/年, 68列, 保留 object_id 区分多版本)",
        "type": "by_year",
        "sql_fn": _sql_hk_is,
        "path": "hk_eq_stock_fininfo/is/MRQ/{year}",
        "params": "year_substr",
        "preserve_cols": ["OBJECT_ID"],
    },
    "hk_cf": {
        "desc": "港股现金流量表 (HKGSDCashFlow, 0.80万/年, 35列, 保留 object_id 区分多版本)",
        "type": "by_year",
        "sql_fn": _sql_hk_cf,
        "path": "hk_eq_stock_fininfo/cf/MRQ/{year}",
        "params": "year_substr",
        "preserve_cols": ["OBJECT_ID"],
    },
    "fund_basic": {
        "desc": "基金基本信息 (ChinaMutualFundDescription)",
        "type": "snapshot",
        "sql_fn": _sql_fund_basic,
        "path": "cn_fund_basicinfo/all",
    },
    "fund_nav": {
        "desc": "基金净值 (ChinaMutualFundNAV)",
        "type": "by_year",
        "sql_fn": _sql_fund_nav,
        "path": "cn_fund_nav/{year}",
        "params": "year_range",
    },
    "fund_stock_portfolio": {
        "desc": "基金股票持仓 (ChinaMutualFundStockPortfolio)",
        "type": "by_year",
        "sql_fn": _sql_fund_stock_portfolio,
        "path": "cn_fund_stock_portfolio/{year}",
        "params": "year_substr",
    },
    "fund_asset_portfolio": {
        "desc": "基金资产配置 (ChinaMutualFundAssetPortfolio)",
        "type": "by_year",
        "sql_fn": _sql_fund_asset_portfolio,
        "path": "cn_fund_asset_portfolio/{year}",
        "params": "year_substr",
    },
    "stock_moneyflow_1d": {
        "desc": "A股资金流向 (AShareMoneyFlow, 约90列, 含*_ACT主动字段, ~120万/年, 口径C实验用)",
        "type": "by_year",
        "sql_fn": _sql_stock_moneyflow_1d,
        "path": "cn_eq_stock_moneyflow_1d/{year}",
        "params": "year_range",
        "chunksize": 200000,  # 流式读写防 OOM (90列×120万行约 2GB/年内存)
    },
    "strange_trade": {
        "desc": "A股异动上榜 (ASHARESTRANGETRADE, 全量快照, 按ENDDATE年度分区由structurer处理)",
        "type": "snapshot",
        "sql_fn": _sql_strange_trade,
        # 导出为单一全量文件, structurer 负责按 s_strange_enddate 年度拆分
        "path": "cn_eq_strange_trade_1d_raw/all",
    },
    "margintrade": {
        "desc": "A股融资融券余量 (AShareMarginTrade, 2010-03-31+, 个股日频)",
        "type": "by_year",
        "sql_fn": _sql_margintrade,
        "path": "cn_eq_margin_1d/{year}",
        "params": "year_range",
    },
    "opt_iv_1d": {
        "desc": "中国期权隐含波动率 (COPTIONIMPLIEDVOLATILITY, 2015-02-09+, ETF期权+股指期权)",
        "type": "by_year",
        "sql_fn": _sql_opt_iv_1d,
        "path": "cn_eq_opt_iv_1d/{year}",
        "params": "year_range",
    },
    "opt_valuation_1d": {
        "desc": "中国期权每日估值+合约静态 (WINDCHINAOPTIONVALUATION JOIN CHINAOPTIONDESCRIPTION, IV+5 Greeks+理论价+行权价/到期日, 2015-02-09+)",
        "type": "by_year",
        "sql_fn": _sql_opt_valuation_1d,
        "path": "cn_eq_opt_valuation_1d/{year}",
        "params": "year_range",
    },
}


DATASET_GROUPS = {
    "index_all": {
        "desc": "全量指数基础信息 + 普通指数行情/估值/成分 + Wind行业/自编指数行情/成分",
        "members": [
            "index_basic",
            "index_eod",
            "index_valuation",
            "index_members",
            "index_wind_industries_eod",
            "index_wind_members",
        ],
    },
    "index_core": {
        "desc": "普通指数基础信息 + 行情 + 估值 + 成分 (不含 Wind行业/自编指数扩展)",
        "members": ["index_basic", "index_eod", "index_valuation", "index_members"],
    },
    "legacy_single_factors_daily": {
        "desc": "旧版基础因子池 Wind 全量依赖: AShareEODDerivativeIndicator + AShareFinancialIndicator + AShareConsensusRollingData + 全量指数包",
        "members": [
            "eod_derivative",
            "fin_indicator",
            "consensus_rolling",
            "index_basic",
            "index_eod",
            "index_valuation",
            "index_members",
            "index_wind_industries_eod",
            "index_wind_members",
        ],
    },
}


def _expand_dataset_tokens(tokens: list[str] | None, *, default_all: bool = False) -> tuple[list[str], list[str]]:
    if not tokens:
        return (list(DATASETS.keys()) if default_all else []), []

    expanded: list[str] = []
    invalid: list[str] = []
    for token in tokens:
        if token in DATASETS:
            members = [token]
        elif token in DATASET_GROUPS:
            members = DATASET_GROUPS[token]["members"]
        else:
            invalid.append(token)
            continue
        for member in members:
            if member not in expanded:
                expanded.append(member)
    return expanded, invalid


# =============================================================================
# 导出引擎
# =============================================================================
#: 写 parquet 的临时后缀。先写 `<名>.__writing__` 再原子改名 ——
#: 按年分片的 --resume 是靠"这一年的文件在不在"判断的, 写到一半被杀留下的半截文件
#: 会被当成"已导完"直接跳过, 那一年就静默少了数据。_save_scan_split 早就这么做了,
#: 按年分片这条路径一直没有。
_WRITING = ".__writing__"

def _save_parquet(df: pd.DataFrame, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + _WRITING)
    try:
        try:
            df.to_parquet(tmp, engine="pyarrow", compression="zstd", index=False)
        except Exception:
            try:
                df.to_parquet(tmp, engine="pyarrow", compression="gzip", index=False)
            except Exception:
                df.to_parquet(tmp, compression="snappy", index=False)
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _post_process(df: pd.DataFrame, preserve_cols: set[str] | None = None) -> pd.DataFrame:
    """Wind 通用后处理: 剔除内部字段 → 小写列名 → 重命名 wind_code → 日期转换。

    preserve_cols: 需强制保留的 Wind 内部字段 (大写), 用于存在同业务键多版本的表
        (如 HKGSD 三表需保留 OBJECT_ID 作为物理主键区分重复)。
    """
    preserve = {c.upper() for c in (preserve_cols or set())}
    effective_drop = WIND_DROP_COLS - preserve
    # 1. 剔除 Wind 内部管理字段 (大小写不敏感)
    drop = [c for c in df.columns if c.upper() in effective_drop]
    if drop:
        df = df.drop(columns=drop, errors="ignore")
    # 2. 列名小写
    df.columns = [c.lower() for c in df.columns]
    # 3. 重命名 s_info_windcode → wind_code
    if "s_info_windcode" in df.columns:
        df = df.rename(columns={"s_info_windcode": "wind_code"})
    # 基金表的 f_info_windcode → wind_code
    if "f_info_windcode" in df.columns:
        df = df.rename(columns={"f_info_windcode": "wind_code"})
    # 4. VARCHAR(8) 日期列转 datetime
    df = _convert_dates(df)
    # 5. 去重列名 (SELECT * 可能导致)
    if df.columns.duplicated().any():
        df = df.loc[:, ~df.columns.duplicated()]
    return df


def _make_params(dataset: dict, year: int) -> dict:
    """按年分片的绑定参数。

    2026-09-10: SQL 从 `SUBSTR(col,1,4) = :year` 改成 sargable 的半开区间
    `col >= :y0 AND col < :y1` (对列套函数会让索引失效, 每片都退化成全表扫描),
    参数必须跟着改, 否则绑定变量对不上直接报错。
    日期列是定长零填充的 VARCHAR 'YYYYMMDD', 字符串比较即时间序。
    """
    scheme = dataset.get("params", "year_substr")
    if scheme == "year_range":
        # 这一支本来就是范围条件 (>= :year_start AND <= :year_end), 保持原样
        return {"year_start": f"{year}0101", "year_end": f"{year}1231"}
    return {"y0": f"{year}0101", "y1": f"{year + 1}0101"}


def _sql_to_incremental_by_pub_date(sql: str, pub_col: str, lookback_days: int) -> tuple[str, str] | None:
    """将 year_substr SQL (WHERE date_col >= :y0 AND date_col < :y1 ...) 替换为
    披露日过滤 (WHERE pub_col >= TO_CHAR(SYSDATE - N, 'YYYYMMDD'))。

    财报增量必须按公告日(ANN_DT/S_PROFITNOTICE_DATE)而非报告期, 否则错过跨年披露。

    Args:
        sql: 原 by_year SQL (含 WHERE SUBSTR(..., 1, 4) = :year)
        pub_col: 披露日列名 (如 'ANN_DT', 'S_PROFITNOTICE_DATE')
        lookback_days: 回溯天数

    Returns (new_sql, pub_col_snake) 或 None (SQL 不匹配模式).
    """
    pattern = re.compile(r"SUBSTR\(\s*\w+\s*,\s*1\s*,\s*4\s*\)\s*=\s*:year", re.IGNORECASE)
    if not pattern.search(sql):
        return None
    new_sql = pattern.sub(
        f"{pub_col} >= TO_CHAR(SYSDATE - {lookback_days}, 'YYYYMMDD')", sql
    )
    return new_sql, pub_col.lower()


def _manifest_col(name: str | None) -> str | None:
    if not name:
        return None
    return name.split(".")[-1].lower()


def _sql_to_incremental_year_range(sql: str, lookback_days: int) -> tuple[str, str] | None:
    """将 year_range SQL (TRADE_DT >= :year_start AND TRADE_DT <= :year_end)
    替换为 TRADE_DT >= TO_CHAR(SYSDATE - N, 'YYYYMMDD'), 移除上界。

    匹配多种字段名 (TRADE_DT / PRICE_DATE / a.TRADE_DT / v.TRADE_DT 等)。
    返回 (new_sql, date_col_snake) 或 None。
    """
    pattern = re.compile(
        r"(\w+(?:\.\w+)?)\s*>=\s*:year_start\s+AND\s+\1\s*<=\s*:year_end",
        re.IGNORECASE,
    )
    m = pattern.search(sql)
    if not m:
        return None
    date_col_raw = m.group(1)
    new_sql = pattern.sub(
        f"{date_col_raw} >= TO_CHAR(SYSDATE - {lookback_days}, 'YYYYMMDD')", sql
    )
    # 取列名部分 (去掉 alias 前缀) 并转 snake_case 供 merge 脚本用
    date_col = date_col_raw.split(".")[-1].lower()
    return new_sql, date_col


def export_snapshot(engine, name, dataset, staging, dry_run=False):
    sql = dataset["sql_fn"]()
    rel_path = dataset["path"] + ".parquet"
    out_path = staging / rel_path
    preserve_cols = dataset.get("preserve_cols")

    if dry_run:
        print(f"  [DRY-RUN] SQL:\n{sql[:500]}...")
        return [(rel_path, 0)]

    print(f"  查询中...", end="", flush=True)
    t0 = time.time()
    try:
        df = pd.read_sql(sql, engine)
    except Exception as e:
        print(f" 失败: {e}")
        return []

    df = _post_process(df, preserve_cols)
    rows = len(df)
    print(f" {rows:,} 行 ({time.time()-t0:.1f}s)")
    if rows == 0:
        print(f"  WARNING: 无数据，跳过")
        return []

    _save_parquet(df, out_path)
    size_mb = out_path.stat().st_size / 1024 / 1024
    print(f"  -> {rel_path} ({size_mb:.1f} MB)")
    return [(rel_path, rows)]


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
#: scan 模式完成标记 —— --resume 判断"这个数据集导完了没"的唯一依据。
#: 不能用"目录里有 parquet"代替: 那可能是导到一半的残留, 认它就会静默跳过缺失年份。
SCAN_DONE = "_scan_done.json"
_LOCK = threading.Lock()
#: Ctrl+C 后置位。worker 在任务与 chunk 边界主动退出 —— 光靠 KeyboardInterrupt 不够:
#: 它只送到主线程, worker 阻塞在 pandas.read_sql 的 C 层。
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
        print("\n[中断] 收到 Ctrl+C —— 正在跑的分片会在下一个 chunk 边界停下, "
              "已完成的保留。再按一次立即强退。", flush=True)

    try:
        signal.signal(signal.SIGINT, handler)
    except Exception:  # noqa: BLE001
        pass


#: 各 by_year 数据集的日期列 —— 一次扫描分流时按它取年份。
#: ★ wind 的日期是**字符串** (TRADE_DT/REPORT_PERIOD 都是 VARCHAR8 '20240101'),
#:   取年份直接切前 4 位, 不要走 pd.to_datetime (格式杂且慢)。
DATE_COL = {
    "eod_prices": "TRADE_DT",
    "bs": "REPORT_PERIOD",
    "is": "REPORT_PERIOD",
    "cf": "REPORT_PERIOD",
    "fin_indicator": "REPORT_PERIOD",
    "eod_derivative": "TRADE_DT",
    "fin_derivative": "ENDDATE",
    "consensus": "EST_DT",
    "consensus_rolling": "EST_DT",
    "profit_express": "REPORT_PERIOD",
    "profit_notice": "S_PROFITNOTICE_PERIOD",
    "index_eod": "TRADE_DT",
    "index_valuation": "TRADE_DT",
    "index_wind_industries_eod": "TRADE_DT",
    "hk_bs": "REPORT_PERIOD",
    "hk_is": "END_DT",
    "hk_cf": "END_DT",
    "fund_nav": "PRICE_DATE",
    "fund_stock_portfolio": "F_PRT_ENDDATE",
    "fund_asset_portfolio": "F_PRT_ENDDATE",
    "stock_moneyflow_1d": "TRADE_DT",
    "margintrade": "TRADE_DT",
    "opt_iv_1d": "TRADE_DT",
    "index_eod_wanda": "TRADE_DT",
    "opt_valuation_1d": "TRADE_DT"
}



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


# =============================================================================
# 按表选分片策略 (2026-09-11, 依据 probe_index --src wind --timing 实测)
# =============================================================================
# 默认按年分片 (sargable 半开区间), 因为 DBA 对全表扫描告警。但**前提是日期列走得上
# 索引** —— 走不上的话, 按年分片等于把同一次全表扫描做 N 遍, 对库的压力反而是 N 倍。
#
# 下面这些表实测/推断日期列用不上索引 (它们多半只有 SYS_C00xxx 这个 OBJECT_ID 主键,
# 业务列一个索引都没有), 故单独走"一次全表扫描 + 内部按年分流":
#   AShareConsensusRollingData  3727 万行  est_dt 不在任何索引里, 实测 ratio=0.78
#                                          (空年份和有数据年份一样慢 = 没走索引)
#   HKGSDIncome / AShareIncome / AShareCashFlow   只有 OBJECT_ID 主键, 按静态推断
#
# 改这张表要有依据: 跑 probe_index --src wind --timing 看 verdict, 别凭感觉加减。
SCAN_ONLY_TABLES = {
    "AShareConsensusRollingData",
    "HKGSDIncome",
    "AShareIncome",
    "AShareCashFlow",
}


def _table_of(dataset: dict) -> str:
    """数据集对应的 wind 原表名。配置里没写就从 SQL 的 FROM 子句里取。"""
    table = (dataset.get("table") or "").strip()
    if not table and dataset.get("sql_fn"):
        m = re.search(r"(?i)\bFROM\s+([A-Za-z_]\w*)", dataset["sql_fn"]())
        table = m.group(1) if m else ""
    return table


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


def _use_scan(dataset: dict, force_scan: bool) -> bool:
    """这张表该用一次扫描还是按年分片。--scan 是全局强制开关, 优先级最高。"""
    if force_scan:
        return True
    return _table_of(dataset) in SCAN_ONLY_TABLES


def _save_scan_split(engine, key, dataset, staging, chunksize):
    """**一次全表扫描**, 边读边按年份分流写各自的 parquet。

    替代"每年一次查询"。wind 有两种旧写法, 都有问题:
      · `REPORT_PERIOD >= :y0 AND REPORT_PERIOD < :y1` —— 对列套函数, **索引直接失效**, 14 个数据集中招
      · `TRADE_DT >= :y0 AND <= :y1` —— 虽然 sargable, 但取一整年往往仍走全表扫描
    gild 侧按库快照算过总账: 分年 592.8 亿行 vs 一次扫描 19.6 亿行, **30.2 倍**。

    日期列为 NULL/空的行单独落 `_null_<列>.parquet` —— 旧写法下它们在任何年份分片
    里都取不到, 是静默丢数据。
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    ycol = DATE_COL.get(key)
    if not ycol:
        raise KeyError(f"{key} 未登记日期列, 无法分流 (见 DATE_COL)")
    table = _base_table_of(dataset)
    out_dir = staging / dataset["path"].split("/{year}")[0].replace("/all", "")
    if out_dir.exists():
        stale = [f for f in out_dir.rglob("*") if f.is_file()]
        if stale:
            _log(f"  [清理] {key} 有 {len(stale)} 个未完成的旧分片, 重导前清空")
            for f in stale:
                f.unlink()
    out_dir.mkdir(parents=True, exist_ok=True)

    dbtypes = _db_column_types(engine, table)
    writers, schema, counts = {}, None, {}
    TMP = ".__writing__"
    try:
        for chunk in pd.read_sql(f"SELECT * FROM {table}", engine, chunksize=chunksize):
            if _STOP.is_set():
                raise KeyboardInterrupt("用户中断")
            chunk = _coerce_by_db_types(chunk, dbtypes)
            col = next((c for c in chunk.columns if c.upper() == ycol.upper()), None)
            if col is None:
                raise KeyError(f"{table} 无日期列 {ycol}; 实际列 {list(chunk.columns)[:10]}")
            # 字符串日期取前 4 位; 非字符串 (少数表是 DATE) 回退到 to_datetime
            ser = chunk[col]
            if pd.api.types.is_string_dtype(ser) or ser.dtype == object:
                yr = ser.astype("string").str.slice(0, 4)
            else:
                yr = pd.to_datetime(ser, errors="coerce").dt.year.astype("string")
            keys = yr.where(yr.str.fullmatch(r"\d{4}", na=False),
                            other=f"_null_{ycol.lower()}")
            for kk, sub in chunk.groupby(keys, sort=False, dropna=False):
                tb = pa.Table.from_pandas(sub, preserve_index=False)
                if schema is None:
                    schema = pa.schema([pa.field(f.name, pa.float64(), nullable=True)
                                        if pa.types.is_null(f.type) else f
                                        for f in tb.schema], metadata=tb.schema.metadata)
                tb = tb.cast(schema)
                if kk not in writers:
                    fp = out_dir / f"{kk}.parquet"
                    writers[kk] = pq.ParquetWriter(str(fp) + TMP, schema, compression="zstd")
                    counts[kk] = 0
                writers[kk].write_table(tb)
                counts[kk] += len(sub)
    finally:
        for w in writers.values():
            w.close()

    out = {}
    for kk, n in counts.items():
        fp = out_dir / f"{kk}.parquet"
        pathlib.Path(str(fp) + TMP).replace(fp)
        out[str(fp.relative_to(staging))] = n
    (out_dir / SCAN_DONE).write_text(json.dumps({
        "dataset": key, "table": table, "date_col": ycol, "mode": "scan",
        "rows": sum(out.values()), "files": len(out),
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False), encoding="utf-8")
    return out


def _base_table_of(dataset) -> str:
    """从数据集 SQL 里取主表名 —— 一次扫描要的是 `SELECT * FROM <主表>`。

    不要求 FROM 在行首: wind 的 SQL 多写成 `SELECT * FROM AShareCashFlow` 一行,
    按行首匹配会全军覆没。取**第一个** FROM 即主表 (JOIN 的对手表在其后)。
    """
    import re as _re
    sql = dataset["sql_fn"]()
    mm = _re.search(r"(?is)\bFROM\s+([A-Za-z_][\w.]*)", sql)
    if not mm:
        raise ValueError(f"无法从 SQL 解析主表: {sql[:120]}")
    return mm.group(1)


def _save_parquet_chunked(engine, sql, params, out_path, chunksize, preserve_cols=None,
                          src_table=None):
    """流式读取 + 流式写入 parquet，内存占用 ≈ 1 chunk。

    ★ 按库类型校正全 NULL 列 (原先只做在 _save_scan_split 里, 而默认模式是按年分片):
    某个 chunk 里该列恰好全空, pyarrow 会推成 null 类型, 与后续 chunk 的真实类型
    不一致 —— 这里 writer 的 schema 是首个 chunk 定死的, 类型一漂 write_table 直接抛。
    跨年也一样: 空年份写出 null 列, 消费端整目录读就炸。
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(out_path.name + _WRITING)
    writer = None
    schema = None
    total_rows = 0
    dbtypes = _dbtypes_cached(engine, src_table) if src_table else {}
    try:
        for chunk in pd.read_sql(sql, engine, params=params, chunksize=chunksize):
            chunk = _coerce_by_db_types(_post_process(chunk, preserve_cols), dbtypes)
            table = pa.Table.from_pandas(chunk, preserve_index=False)
            if schema is None:
                fields = [pa.field(f.name, pa.float64(), nullable=True)
                          if pa.types.is_null(f.type) else f for f in table.schema]
                schema = pa.schema(fields, metadata=table.schema.metadata)
                table = table.cast(schema)
                writer = pq.ParquetWriter(str(tmp_path), schema, compression="zstd")
            else:
                table = table.cast(schema)
            writer.write_table(table)
            total_rows += len(chunk)
            print(".", end="", flush=True)
    except BaseException:
        if writer is not None:
            writer.close()
            writer = None
        tmp_path.unlink(missing_ok=True)
        raise
    finally:
        if writer is not None:
            writer.close()
    tmp_path.replace(out_path)
    return total_rows


def export_incremental(engine, name, dataset, staging, lookback_days, dry_run=False):
    """增量模式: 仅导出最近 N 天 (by_year 类型专用)。

    - year_range: 输出 {dataset_dir}/incr.parquet，由本地 wind_merge_incr.py 合并到缓存。
    - year_substr: 退化为重拉本年单年文件 (财报按报告期编排，30 天增量 = "本年最新版本")。
    """
    sql_template = dataset["sql_fn"]()
    chunksize = dataset.get("chunksize")
    preserve_cols = dataset.get("preserve_cols")
    scheme = dataset.get("params", "year_substr")
    cur_year = datetime.now().year

    if scheme == "year_range":
        result = _sql_to_incremental_year_range(sql_template, lookback_days)
        if result is None:
            print(f"  WARNING: SQL 未匹配 year_range 增量改写, 跳过 (走全量 by_year 重拉本年)")
            return export_by_year(engine, name, dataset, staging, cur_year, cur_year, dry_run)

        new_sql, date_col = result
        base_path = dataset["path"].split("{year}")[0].rstrip("/")
        rel_path = f"{base_path}/incr.parquet"
        out_path = staging / rel_path

        _INCR_META[name] = {
            "schema_version": "raw_incremental_v2",
            "date_col": date_col,  # legacy
            "partition_col": dataset.get("partition_col") or dataset.get("date_col") or date_col,
            "biz_date_col": dataset.get("biz_date_col") or dataset.get("date_col") or date_col,
            "pit_col": dataset.get("pit_col") or dataset.get("ann_date_col") or date_col,
            "watermark_col": dataset.get("watermark_col") or date_col,
            "merge_key": dataset.get("merge_key") or dataset.get("dedup_keys") or [],
            "path_tmpl": dataset["path"] + ".parquet",
        }

        if dry_run:
            print(f"  [DRY-RUN] 增量 SQL (year_range, lookback={lookback_days} 天):\n{new_sql[:500]}...")
            return [(rel_path, 0)]

        print(f"  增量模式 (year_range, → incr.parquet): 最近 {lookback_days} 天")
        print(f"  执行查询...", end="", flush=True)
        t0 = time.time()
        try:
            df = pd.read_sql(new_sql, engine)
        except Exception as e:
            print(f" 失败: {e}")
            return []

        if len(df) == 0:
            print(" 无数据")
            return []
        print(f" {len(df):,} 行 ({time.time()-t0:.1f}s)")

        df = _post_process(df, preserve_cols)
        _save_parquet(df, out_path)
        size_mb = out_path.stat().st_size / 1024 / 1024
        print(f"  → {rel_path} ({size_mb:.1f} MB, {len(df):,} 行)")
        return [(rel_path, len(df))]

    # year_substr 类型: 优先用披露日 (incr_pub_col) 真增量, 否则退化为重拉本年
    incr_pub_col = dataset.get("incr_pub_col")
    if incr_pub_col:
        result = _sql_to_incremental_by_pub_date(sql_template, incr_pub_col, lookback_days)
        if result is None:
            print(f"  WARNING: SQL 未匹配 year_substr 增量改写, 退化重拉本年")
            return export_by_year(engine, name, dataset, staging, cur_year, cur_year, dry_run)
        new_sql, pub_col_snake = result
        base_path = dataset["path"].split("{year}")[0].rstrip("/")
        rel_path = f"{base_path}/incr.parquet"
        out_path = staging / rel_path

        # 落地 date_col 仍是原报告期列 (REPORT_PERIOD/ENDDATE/EST_DT/S_PROFITNOTICE_PERIOD)
        # 由 wind_merge_incr.py 按 date_col 年份合并到对应年度文件
        _INCR_META[name] = {
            "schema_version": "raw_incremental_v2",
            "date_col": dataset.get("date_col", "report_period"),  # legacy
            "partition_col": dataset.get("partition_col") or dataset.get("date_col", "report_period"),
            "biz_date_col": dataset.get("biz_date_col") or dataset.get("date_col", "report_period"),
            "pit_col": dataset.get("pit_col") or dataset.get("ann_date_col") or _manifest_col(incr_pub_col),
            "watermark_col": dataset.get("watermark_col") or _manifest_col(incr_pub_col),
            "merge_key": dataset.get("merge_key") or dataset.get("dedup_keys") or [],
            "path_tmpl": dataset["path"] + ".parquet",
        }

        if dry_run:
            print(f"  [DRY-RUN] 增量 SQL (year_substr → by_pub_date {incr_pub_col}, lookback={lookback_days} 天):\n{new_sql[:500]}...")
            return [(rel_path, 0)]

        print(f"  增量模式 (year_substr → 披露日 {incr_pub_col}, → incr.parquet): 最近 {lookback_days} 天")
        print(f"  执行查询...", end="", flush=True)
        t0 = time.time()
        try:
            df = pd.read_sql(new_sql, engine)
        except Exception as e:
            print(f" 失败: {e}")
            return []

        if len(df) == 0:
            print(" 无数据")
            return []
        print(f" {len(df):,} 行 ({time.time()-t0:.1f}s)")

        df = _post_process(df, preserve_cols)
        _save_parquet(df, out_path)
        size_mb = out_path.stat().st_size / 1024 / 1024
        print(f"  → {rel_path} ({size_mb:.1f} MB, {len(df):,} 行)")
        return [(rel_path, len(df))]

    # 无 incr_pub_col: 退化为重拉报告期 (可扩展 incr_years 多年覆盖跨年披露)
    # 适用于无公告日字段的派生表 (如 AShareFinancialderivative 只有 ENDDATE 无 ANN_DT)
    incr_years = dataset.get("incr_years", 1)  # 默认仅当年; 派生表设 2 含跨年披露
    yr_start = cur_year - incr_years + 1
    print(f"  增量模式 (year_substr, 无公告日字段): 重拉 [{yr_start}-{cur_year}] {incr_years} 年报告期")
    return export_by_year(engine, name, dataset, staging, yr_start, cur_year, dry_run)


def _probe_min_year(engine, sql_template):
    """查主表日期列的真实起点 —— 起点不靠猜, 去库里问。

    ★ 本脚本没有 year_start 配置项 (2026-09-06 用户裁定): 人工设定的起点等于范围截断,
      会静默丢历史。从 SQL 的 `<col> >= :<绑定名>` 反解列名与主表。
      探测失败返回 None, 调用方**报错中止该数据集**, 绝不回退到默认年份。

    ★ 绑定名不能写死: 2026-09-10 (fe4768d8) 把条件改成 sargable 半开区间后,
      year_substr 那一支的绑定名从 :year_start 变成了 :y0, 而这里的正则没跟着改 ——
      14 个数据集的探测从此必然返回 None, 连同 export_by_year 的静默 return [],
      导致 2026-09-11 那轮 wind 导出整整 21 个数据集无声消失。
    """
    m = re.search(r"(?:WHERE|AND)\s+([\w.]+)\s*>=\s*:\w+", sql_template, re.I)
    if not m:
        return None
    expr = m.group(1)
    alias, col = (expr.split(".", 1) if "." in expr else (None, expr))
    if alias:
        tm = re.search(rf"(?:FROM|JOIN)\s+([\w.]+)\s+{re.escape(alias)}\b", sql_template, re.I)
    else:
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
    s = str(v)
    m2 = re.match(r"(\d{4})", s)          # wind 日期多为 YYYYMMDD 字符串
    return int(m2.group(1)) if m2 else getattr(v, "year", None)


def export_by_year(engine, name, dataset, staging, year_end, dry_run=False, resume=False):
    sql_template = dataset["sql_fn"]()
    chunksize = dataset.get("chunksize")
    preserve_cols = dataset.get("preserve_cols")
    results = []

    if dry_run:
        print(f"  [DRY-RUN] SQL (per year):\n{sql_template[:500]}...")
        if chunksize:
            print(f"  (流式模式, chunksize={chunksize})")
        return [(dataset["path"].format(year="YYYY") + ".parquet", 0)]

    # ★ 起点唯一合法来源 = 库实测, 不猜不用默认值。
    #   探测不出来必须**抛错**而不是 return [] —— 调用方 _one 只看返回值真假,
    #   空列表既不记 _FAILURES 也不进 failed 列表, 整个数据集就这么无声消失了。
    year_start = _probe_min_year(engine, sql_template)
    if year_start is None:
        raise RuntimeError(
            "无法从库中探测数据起点 (SQL 里找不到 `<列> >= :<绑定名>` 形态, "
            "或表不存在/无权限)。不猜起点以免静默截断")
    print(f"  年份范围: [{year_start}-{year_end}]  (起点由库实测)")
    empty_streak = 0
    year_errors: list[str] = []
    for year in range(year_start, year_end + 1):
        rel_path = dataset["path"].format(year=year) + ".parquet"
        out_path = staging / rel_path

        params = _make_params(dataset, year)

        # --resume: 这一年已经有成品就不重查。写入是原子的 (先 .__writing__ 再改名),
        # 所以"文件在"等于"这一年导完了", 不会踩到半截文件。
        if resume and out_path.exists():
            try:
                import pyarrow.parquet as _pq
                n = _pq.ParquetFile(out_path).metadata.num_rows
                print(f"  [{year}] 已有 {n:,} 行, 跳过")
                results.append((rel_path, n))
                empty_streak = 0
                continue
            except Exception:
                print(f"  [{year}] 已有文件读不出 (疑似损坏), 重导")
                out_path.unlink(missing_ok=True)

        print(f"  [{year}] ", end="", flush=True)
        t0 = time.time()

        if chunksize:
            # 大表流式读写：内存占用 ≈ chunksize 行
            try:
                rows = _save_parquet_chunked(
                    engine, sql_template, params, out_path, chunksize, preserve_cols,
                    src_table=_table_of(dataset),
                )
            except Exception as e:
                print(f"失败: {e}")
                year_errors.append(f"{year}: {type(e).__name__}: {str(e)[:120]}")
                continue
            if rows == 0:
                print("无数据")
                empty_streak += 1
                if empty_streak > 5 and year > 2000:
                    print(f"  (连续 {empty_streak} 年无数据)")
                continue
            empty_streak = 0
            size_mb = out_path.stat().st_size / 1024 / 1024
            print(f" {rows:,} 行, {size_mb:.1f} MB ({time.time()-t0:.1f}s)")
            results.append((rel_path, rows))
            continue

        try:
            df = pd.read_sql(sql_template, engine, params=params)
        except Exception as e:
            print(f"失败: {e}")
            year_errors.append(f"{year}: {type(e).__name__}: {str(e)[:120]}")
            continue

        if len(df) == 0:
            print("无数据")
            empty_streak += 1
            if empty_streak > 5 and year > 2000:
                print(f"  (连续 {empty_streak} 年无数据)")
            continue
        empty_streak = 0

        # ★ 与流式分支同理: 某一年该列全空会写出 null 类型列, 跨年整目录读就炸
        df = _coerce_by_db_types(_post_process(df, preserve_cols),
                                 _dbtypes_cached(engine, _table_of(dataset)))
        rows = len(df)
        _save_parquet(df, out_path)
        size_mb = out_path.stat().st_size / 1024 / 1024
        print(f"{rows:,} 行, {size_mb:.1f} MB ({time.time()-t0:.1f}s)")
        results.append((rel_path, rows))

    # 一片都没产出 = 这个数据集事实上没导出来, 必须让调用方知道
    if not results:
        detail = ("; ".join(year_errors[:5]) + (" …" if len(year_errors) > 5 else "")
                  if year_errors else
                  f"[{year_start}-{year_end}] 每一年都查到 0 行 (条件/绑定变量可疑)")
        raise RuntimeError(f"{year_end - year_start + 1} 个年份全部未产出: {detail}")
    if year_errors:
        print(f"  ⚠ {name}: {len(year_errors)} 个年份失败, 已产出 {len(results)} 片 —— "
              f"{'; '.join(year_errors[:3])}")
    return results


# =============================================================================
# 打包 + 分片
# =============================================================================
def create_manifest(staging, file_results, incremental=False, lookback_days=None):
    manifest = {
        "export_time": datetime.now().isoformat(),
        "incremental": incremental,
        "lookback_days": lookback_days if incremental else None,
        "incr_meta": dict(_INCR_META) if incremental else {},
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
        ds_name = rel_path.split("/")[0]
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
    tar_gz_path = output / "wind_export.tar.gz"
    print(f"\n[打包] 创建 tar.gz...", end="", flush=True)
    t0 = time.time()
    with tarfile.open(tar_gz_path, "w:gz", compresslevel=9) as tar:
        tar.add(str(staging), arcname="wind")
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
            part_path = output / f"wind_export.part{i:03d}.bin"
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
    parser = argparse.ArgumentParser(description="Wind 数据库一键导出")
    parser.add_argument("--list", action="store_true", help="列出可用数据集")
    parser.add_argument("--only", nargs="+", help="仅导出指定数据集")
    parser.add_argument("--exclude", nargs="+", help="排除指定数据集")
    parser.add_argument("--no-package", action="store_true",
                        help="只导出不打包 (产物留在 staging, 便于检查)")
    parser.add_argument("--workers", type=int, default=2,
                        help="并发连接数 (默认 2)。Wind 是共享库, 调高前确认不挤占他人")
    parser.add_argument("--arraysize", type=int, default=50000,
                        help="每次网络往返取回行数 (oracledb 原生默认才 100)")
    parser.add_argument("--resume", action="store_true", help="跳过已完成的数据集")
    parser.add_argument("--scan", action="store_true",
                        help="强制**所有**表都用一次全表扫描。平时不用 —— 日期列走得上索引的表"
                             "按年分片对库更友好 (DBA 对全表扫描告警)。SCAN_ONLY_TABLES 里的"
                             "几张表本来就会自动走扫描, 不需要这个开关。")
    parser.add_argument("--conn-str", help="连接串 (最高优先级)")
    parser.add_argument("--config", help=f"凭据配置文件 (默认找 {CONFIG_FILE_NAME})")
    parser.add_argument("--max-mb", type=int, default=MAX_MB)
    parser.add_argument("--year-end", type=int, default=YEAR_END)
    parser.add_argument("--dry-run", action="store_true", help="仅打印 SQL")
    parser.add_argument("--incremental", "-i", type=int, nargs="?", const=10,
                        default=None, metavar="DAYS",
                        help="增量模式: 仅导出最近 N 天 (默认 10). by_year/year_range 真增量, year_substr 退化为重拉本年")
    args = parser.parse_args()

    if args.list:
        print("\n可用数据集:\n")
        for key, ds in DATASETS.items():
            print(f"  {key:25s} {ds['desc']}")
        print("\n可用分组:\n")
        for key, group in DATASET_GROUPS.items():
            members = ", ".join(group["members"])
            print(f"  {key:25s} {group['desc']}")
            print(f"  {'':25s} -> {members}")
        return

    targets, invalid = _expand_dataset_tokens(args.only, default_all=True)
    if invalid:
        print(f"WARNING: 未知数据集/分组 {invalid}")
    if args.exclude:
        excluded, invalid_excluded = _expand_dataset_tokens(args.exclude)
        if invalid_excluded:
            print(f"WARNING: 未知排除数据集/分组 {invalid_excluded}")
        exclude_set = set(excluded)
        targets = [k for k in targets if k not in exclude_set]

    max_bytes = args.max_mb * 1024 * 1024

    is_incr = args.incremental is not None
    print("=" * 60)
    print(f"Wind 数据库导出")
    print(f"  数据集: {', '.join(targets)}")
    if is_incr:
        print(f"  模式: 增量 (最近 {args.incremental} 天)")
    else:
        print(f"  年份: 起点由库实测 (无 year_start 配置) - {args.year_end}")
    print(f"  分片: {args.max_mb} MB")
    print("=" * 60)

    # --resume 时必须保留 staging, 否则完成标记连同已导数据一起被删,
    # "续跑"变成"从头再来"且毫无提示。
    if STAGING_DIR.exists() and not args.resume:
        shutil.rmtree(STAGING_DIR)
    STAGING_DIR.mkdir(parents=True, exist_ok=True)

    _install_sigint()
    if not args.dry_run:
        import oracledb
        from sqlalchemy import create_engine, text
        if ORACLE_CLIENT_DIR:
            oracledb.init_oracle_client(config_dir=ORACLE_CLIENT_DIR)
        else:
            oracledb.init_oracle_client()
        # 每个 worker 一条连接; max_overflow=0 防止意外超发
        engine = create_engine(resolve_conn_str(args.conn_str, args.config),
                               pool_size=args.workers, max_overflow=0)
        _tune_fetch(engine, args.arraysize)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM DUAL"))
        print(f"[Oracle] 已连接 (并发 {args.workers} / arraysize {args.arraysize:,})")
    else:
        engine = None
        print("[DRY-RUN 模式]")

    all_results = []
    failed = []

    def _one(key):
        """跑一个数据集。全量 by_year 走一次扫描分流, 其余沿用原路径。"""
        if _STOP.is_set():
            return None
        ds = DATASETS[key]
        t0 = time.time()
        try:
            if is_incr and ds["type"] == "by_year":
                return export_incremental(engine, key, ds, STAGING_DIR,
                                          args.incremental, args.dry_run)
            if ds["type"] == "snapshot":
                # snapshot 增量退化为全表覆盖 (Wind snapshot 多为基础信息/分红/股本
                # 变动等低频数据, 全量重拉成本可控)
                r = export_snapshot(engine, key, ds, STAGING_DIR, args.dry_run)
                if not args.dry_run:
                    d = STAGING_DIR / ds["path"].split("/{year}")[0].replace("/all", "")
                    d.mkdir(parents=True, exist_ok=True)
                    (d / SCAN_DONE).write_text(
                        json.dumps({"dataset": key, "mode": "snapshot"},
                                   ensure_ascii=False), encoding="utf-8")
                return r
            if ds["type"] == "by_year":
                if args.dry_run or not _use_scan(ds, args.scan):
                    r = export_by_year(engine, key, ds, STAGING_DIR,
                                       args.year_end, args.dry_run, resume=args.resume)
                    # 按年分片这条路径原先不写完成标记, 于是 --resume 的数据集级
                    # 跳过对它完全无效, 每次续跑都要把所有年份重查一遍。
                    if not args.dry_run:
                        d = STAGING_DIR / ds["path"].split("/{year}")[0].replace("/all", "")
                        d.mkdir(parents=True, exist_ok=True)
                        (d / SCAN_DONE).write_text(
                            json.dumps({"dataset": key, "mode": "by_year",
                                        "files": len(r)}, ensure_ascii=False),
                            encoding="utf-8")
                    return r
                got = _save_scan_split(engine, key, ds, STAGING_DIR,
                                       ds.get("chunksize") or 200000)
                _log(f"  ✓ {key} [一次扫描] {sum(got.values()):,} 行 → "
                     f"{len(got)} 片 ({time.time()-t0:.0f}s)")
                return list(got.items())
            return []
        except KeyboardInterrupt:
            return None          # 中断不算失败: 没有完成标记, 下次自然重导
        except Exception as e:  # noqa: BLE001
            with _LOCK:
                capture_failure(engine, key, ds["sql_fn"]() if ds.get("sql_fn") else "",
                                e, STAGING_DIR)
            _log(f"  ✗ {key} 失败: {type(e).__name__}: {str(e)[:120]}")
            failed.append(key)
            return None

    todo = [k for k in targets
            if not (args.resume and (
                STAGING_DIR / DATASETS[k]["path"].split("/{year}")[0].replace("/all", "")
                / SCAN_DONE).exists())]
    if len(targets) - len(todo):
        print(f"[续跑] 跳过已完成的 {len(targets) - len(todo)} 个数据集")
    print(f"[导出] {len(todo)} 个数据集")

    if args.dry_run or args.workers <= 1:
        for k in todo:
            r = _one(k)
            if r:
                all_results.extend(r)
    else:
        # 不用 `with ThreadPoolExecutor`: 那样退出时 shutdown(wait=True) 会等完
        # 所有排队任务, 表现就是"Ctrl+C 按了没反应"。
        ex = ThreadPoolExecutor(max_workers=args.workers)
        interrupted, done = False, 0
        try:
            futs = {ex.submit(_one, k): k for k in todo}
            for f in as_completed(futs):
                done += 1
                try:
                    r = f.result()
                    if r:
                        all_results.extend(r)
                except KeyboardInterrupt:
                    pass
                except Exception as e:  # noqa: BLE001
                    _log(f"  ✗ {futs[f]} worker 异常: {type(e).__name__}: {e}")
                if done % 5 == 0 or done == len(todo):
                    _log(f"  ── {done}/{len(todo)} 个数据集")
                if _STOP.is_set():
                    interrupted = True
                    break
        except KeyboardInterrupt:
            interrupted = True
            _STOP.set()
        finally:
            ex.shutdown(wait=True, cancel_futures=True)
        write_failure_log(STAGING_DIR)
        if interrupted:
            print(f"\n[已中断] staging 保留在 {STAGING_DIR}, 下次加 --resume 接着跑。"
                  f"\n          **不打包** —— 半成品 tar.gz 装到本地会被当成完整包。")
            return 130

    if args.dry_run:
        print("\n[DRY-RUN] 完成。")
        return

    if engine:
        engine.dispose()

    if not all_results:
        print("\nERROR: 未导出任何数据。")
        sys.exit(1)

    manifest = create_manifest(STAGING_DIR, all_results,
                               incremental=is_incr,
                               lookback_days=args.incremental)
    total_mb = manifest["total_size"] / 1024 / 1024
    print(f"\n{'─'*50}")
    print(f"[清单] {len(manifest['files'])} 文件, {manifest['total_rows']:,} 行, {total_mb:.1f} MB")
    for ds_name, info in manifest["datasets"].items():
        print(f"  {ds_name}: {info['files']} 文件, {info['rows']:,} 行, {info['size']/1024/1024:.1f} MB")

    if args.no_package:
        print(f"\n[--no-package] 只导出不打包, 产物留在 {STAGING_DIR}")
        return 0

    parts = package_and_split(STAGING_DIR, OUTPUT_DIR, max_bytes)

    print(f"\n{'='*60}")
    print(f"导出完成!")
    total_pkg = sum(p.stat().st_size for p in parts)
    print(f"  压缩包: {len(parts)} 个, 共 {total_pkg / 1024 / 1024:.1f} MB")
    print(f"\n输出: {OUTPUT_DIR}/")
    for p in parts:
        print(f"  {p.name} ({p.stat().st_size / 1024 / 1024:.1f} MB)")
    if failed:
        print(f"\nWARNING: 失败: {failed}")
    print(f"\n请将上述文件逐个邮件发送。")

    # 有失败就保留 staging —— 删了的话下次 --resume 连成功的那些也要重导。
    # 全成功时才清理 (打包已完成, staging 是冗余副本)。
    if failed:
        print(f"[保留] {STAGING_DIR} 未清理, 失败的 {len(failed)} 个可用 --resume 续跑")
    else:
        shutil.rmtree(STAGING_DIR)


if __name__ == "__main__":
    sys.exit(main())
