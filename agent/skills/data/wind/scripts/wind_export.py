#!/usr/bin/env python3
"""Wind 落地库导出 — 按数据字典**原表原样**搬运 (自包含单文件, 在 Wind Oracle 环境执行)。

这个脚本只做一件事: `SELECT * FROM <表>`。没有 JOIN、没有列裁剪、没有行过滤、
不改列名 —— 那些都是上一代 export 的东西, 已全部删除。

为什么推翻上一代 (用户 2026-09-15 裁定):
  上一代 raw 是**按需求**组织的: 目录名按业务取 (cn_eq_index_mktinfo_1d),
  SQL 按当时的用途裁列、过滤、JOIN。代价在对账时集中暴露:
    · index_eod_wanda = AIndexWindIndustriesEOD 过滤 881001.WI 再 JOIN 估值表 ——
      同一张原表被拆成两个数据集, 其中一个只有一个代码
    · 885001.WI (偏股混合型基金指数) 在任何数据集里都是 0 行 —— 它在 CMFIndexEOD,
      而那张表因为"当时没人要"从没导过
    · strange_trade 的 LIKE '%.SH' 把其它后缀一并挡了
    · 9 个数据集导出时就裁了列 (AShareEODPrices 只取 22/25 列)
    · _post_process 小写列名并把 S_INFO_WINDCODE 改成 wind_code, 与字典对不上
  结论: 原始表怎么长的就怎么落, 需要什么在消费层自己筛。**这是本脚本存在的全部理由。**

表清单来自本地 Wind 数据字典 (89 张, browse_winddict.py extract-all 提取),
剔除债券 5 张与 AShareL2Indicators (用户 2026-09-15 定), 另补 7 张字典未收录
但实例确实存在的表 (期权三表 / 融资融券 / 龙虎榜 / 回购 / 滚动一致预期)。

★ 分片列都是 VARCHAR2 的 'YYYYMMDD' 字符串 (字典实测 53 张分片表无一例外),
  所以绑定值是字符串而不是 datetime —— 与聚源那边不同, 见 _year_binds。

用法:
    python3 wind_export.py --list
    python3 wind_export.py                      # 全部
    python3 wind_export.py --only AShareEODPrices CMFIndexEOD
    python3 wind_export.py --years 2020-2024    # 只补某几年 (分年表)
    python3 wind_export.py --resume             # 断点续跑, 跳过已导出的文件

依赖 (仅远端): pip install oracledb sqlalchemy pandas pyarrow
凭据: 与 snapshot_wind_db.py 共用 wind_export_config.json / WIND_ORACLE_* 环境变量
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus

import pandas as pd

try:
    import oracledb
    from sqlalchemy import create_engine, text
    _HAS_ORACLE = True
except ImportError:
    oracledb = None
    create_engine = None
    text = None
    _HAS_ORACLE = False

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

# =============================================================================
# 配置
# =============================================================================

# ★ thin vs thick (2026-09-11 wind 实测): python-oracledb 默认 thin 模式 (纯 Python,
# 不需要客户端), 但它**不支持较老的 Oracle 服务端**, 会报 DPY-3010。
# 这里的 init 只在客户端目录存在时才执行 —— 在没有该目录的机器 (如 Windows) 上
# 会静默留在 thin 模式, 遇到老服务端就连不上。故连接处再做一次失败回退。
ORACLE_CLIENT_DIR = os.environ.get(
    "ORACLE_CLIENT_DIR", "/Volumes/panyue_ssd/oracle/instantclient_23_3")
if _HAS_ORACLE and os.path.isdir(ORACLE_CLIENT_DIR):
    try:
        oracledb.init_oracle_client(config_dir=ORACLE_CLIENT_DIR)
    except Exception:  # noqa: BLE001
        pass

YEAR_END = datetime.now().year + 1
OUTPUT_DIR = Path("./wind_packages")
STAGING_DIR = Path("./wind_staging")
MAX_MB = 48
TABLE_SCHEMA = ""          # 不用全局前缀: 需要 WIND. 的表把前缀写进 TABLES 的键
_FAILURES: list[dict] = []
#: 并行时护住 _FAILURES 追加与 print —— 多 worker 同时输出会把行搅在一起
#: scan 模式的完成标记文件名 —— --resume 判断"这张表导完了没"的唯一依据
SCAN_DONE = "_scan_done.json"
_LOCK = threading.Lock()
#: Ctrl+C 后置位。worker 在每个任务、每个 chunk 边界检查它主动退出 ——
#: 单靠 KeyboardInterrupt 是不够的: 它只送到主线程, 而 worker 阻塞在
#: pandas.read_sql 的 C 层, 且 ThreadPoolExecutor 退出 with 块时会
#: shutdown(wait=True) 等完剩下的两千多个任务。
_STOP = threading.Event()


def _install_sigint():
    """第一次 Ctrl+C 优雅停, 第二次强杀。"""
    import signal

    def handler(sig, frame):  # noqa: ANN001, ARG001
        if _STOP.is_set():
            print("\n[中断] 再次收到 Ctrl+C, 强制退出。分片是先写 .__writing__ 再原子改名的, "
                  "所以不会留下半成品成品名; --resume 按分片续跑, 没写完的那片下次重来",
                  flush=True)
            os._exit(130)
        _STOP.set()
        print("\n[中断] 收到 Ctrl+C —— 正在跑的分片会在下一个 chunk 边界停下, "
              "已完成的表保留。再按一次立即强退。", flush=True)

    try:
        signal.signal(signal.SIGINT, handler)
    except Exception:  # noqa: BLE001
        pass          # 非主线程 / 某些环境不支持, 退化成默认行为


def _log(msg: str) -> None:
    with _LOCK:
        print(msg, flush=True)


def T(name: str) -> str:
    return f"{TABLE_SCHEMA}{name}" if TABLE_SCHEMA else name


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
        raise FileNotFoundError(f"Wind 导出配置文件不存在: {path}")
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


# =============================================================================
# 要搬的表 —— 唯一需要维护的地方
# =============================================================================
# year_col: 按该列的年份分片导出 (大表必须, 否则单次查询打满内存/带宽);
#           None = 整表一次导出。
# chunksize: 流式读取的批大小, 按列数分级 (≥150 列 5 万 / ≥80 列 8 万 /
#            ≥30 列 15 万 / 其余 30 万), 目标单批峰值 < ~300MB。
# 列数/年更新量注释来自本地 Wind 数据字典, 仅供估算, 不参与逻辑。
#
# ★ 新增表的做法: browse_winddict.py list 查到表名 → 在这里加一行 → 跑 --only <表名>。
#   不需要写 SQL, 不需要考虑 JOIN, 不需要挑列。
TABLES = {
    "AIndexDescription": {"year_col": None, "chunksize": 150000},               # 24 列
    "AIndexEODPrices": {"year_col": 'TRADE_DT', "chunksize": 300000},           # 13 列, 年更新 160 万
    "AIndexFinancialderivative": {"year_col": 'REPORT_PERIOD', "chunksize": 80000},  # 137 列, 年更新 2 万
    "AIndexHS300FreeWeight": {"year_col": 'TRADE_DT', "chunksize": 300000},     # 4 列, 年更新 922 万
    "AIndexMembers": {"year_col": None, "chunksize": 300000},                   # 6 列, 年更新 8 万
    "AIndexMembersWIND": {"year_col": None, "chunksize": 300000},               # 5 列
    "AIndexValuation": {"year_col": 'TRADE_DT', "chunksize": 150000},           # 34 列, 年更新 209 万
    "AIndexWindIndustriesEOD": {"year_col": 'TRADE_DT', "chunksize": 300000},   # 12 列, 年更新 41 万
    "AShareANNFinancialIndicator": {"year_col": 'REPORT_PERIOD', "chunksize": 150000},  # 44 列, 年更新 2 万
    "AShareBalanceSheet": {"year_col": 'REPORT_PERIOD', "chunksize": 80000},    # 189 列, 年更新 3 万
    "AShareBankIndicator": {"year_col": 'REPORT_PERIOD', "chunksize": 80000},   # 75 列, 年更新 0 万
    "AShareCalendar": {"year_col": None, "chunksize": 300000},                  # 2 列
    "AShareCalendarZL": {"year_col": None, "chunksize": 300000},                # 2 列
    "AShareCapitalization": {"year_col": 'ANN_DT', "chunksize": 80000},         # 55 列, 年更新 1 万
    "AShareCashFlow": {"year_col": 'REPORT_PERIOD', "chunksize": 80000},        # 123 列, 年更新 5 万
    "AShareCJZQIndustriesClass": {"year_col": None, "chunksize": 300000},       # 5 列
    "AShareCompRestricted": {"year_col": 'ANN_DT', "chunksize": 300000},        # 11 列, 年更新 93 万
    "AShareConsensusData": {"year_col": 'EST_DT', "chunksize": 80000},          # 93 列, 年更新 91 万
    "AShareConsensusindex": {"year_col": 'ANN_DT', "chunksize": 80000},         # 82 列, 年更新 23 万
    "AShareConsensusRollingData": {"year_col": 'EST_DT', "chunksize": 150000},  # 字典未收录
    "AShareConseption": {"year_col": None, "chunksize": 300000},                # 8 列
    "AShareConseptionZL": {"year_col": None, "chunksize": 300000},              # 8 列
    "AShareDescription": {"year_col": None, "chunksize": 300000},               # 18 列
    "AShareDividend": {"year_col": 'REPORT_PERIOD', "chunksize": 150000},       # 40 列
    "AShareEODDerivativeIndicator": {"year_col": 'TRADE_DT', "chunksize": 150000},  # 41 列, 年更新 198 万
    "AShareEODPrices": {"year_col": 'TRADE_DT', "chunksize": 150000},           # 25 列, 年更新 132 万
    "AShareEXRightDividendRecord": {"year_col": 'EX_DATE', "chunksize": 300000},  # 13 列, 年更新 0 万
    "AShareFinancialderivative": {"year_col": 'ENDDATE', "chunksize": 80000},   # 125 列, 年更新 2 万
    "AShareFinancialExpense": {"year_col": 'REPORT_PERIOD', "chunksize": 300000},  # 12 列, 年更新 1 万
    "AShareFinancialIndicator": {"year_col": 'REPORT_PERIOD', "chunksize": 80000},  # 170 列, 年更新 2 万
    "AShareFreeFloat": {"year_col": 'ANN_DT', "chunksize": 300000},             # 6 列, 年更新 2 万
    "AShareIncome": {"year_col": 'REPORT_PERIOD', "chunksize": 80000},          # 111 列, 年更新 5 万
    "AShareIndustriesClass": {"year_col": None, "chunksize": 300000},           # 7 列
    "AShareIndustriesClassZL": {"year_col": None, "chunksize": 300000},         # 6 列
    "AShareIndustriesCode": {"year_col": None, "chunksize": 300000},            # 12 列
    "AShareIssuingDatePredict": {"year_col": 'REPORT_PERIOD', "chunksize": 300000},  # 8 列, 年更新 2 万
    "AShareMarginTrade": {"year_col": 'TRADE_DT', "chunksize": 150000},         # 字典未收录
    "AShareMoneyFlow": {"year_col": 'TRADE_DT', "chunksize": 80000},            # 98 列, 年更新 125 万
    "AShareMonthlyReportsofBrokers": {"year_col": 'REPORT_PERIOD', "chunksize": 300000},  # 13 列
    "ASharePreviousName": {"year_col": 'ENDDATE', "chunksize": 300000},         # 8 列
    "AShareProfitExpress": {"year_col": 'REPORT_PERIOD', "chunksize": 150000},  # 35 列, 年更新 0 万
    "AShareProfitNotice": {"year_col": 'S_PROFITNOTICE_PERIOD', "chunksize": 150000},  # 35 列, 年更新 1 万
    "AShareRegInv": {"year_col": None, "chunksize": 300000},                    # 8 列
    "AShareRightIssue": {"year_col": 'ANN_DT', "chunksize": 80000},             # 52 列, 年更新 0 万
    "AShareSECIndustriesClass": {"year_col": None, "chunksize": 300000},        # 6 列
    "AShareSECNIndustriesClass": {"year_col": None, "chunksize": 300000},       # 6 列
    "AShareSEO": {"year_col": 'ANN_DT', "chunksize": 80000},                    # 79 列, 年更新 0 万
    "AShareST": {"year_col": 'ANN_DT', "chunksize": 300000},                    # 8 列
    "ASHARESTOCKREPO": {"year_col": None, "chunksize": 150000},                 # 字典未收录
    "WIND.ASHARESTRANGETRADE": {"year_col": None, "chunksize": 150000},         # 字典未收录
    "AShareTradingSuspension": {"year_col": None, "chunksize": 300000},         # 8 列
    "AShareTTMAndMRQ": {"year_col": 'REPORT_PERIOD', "chunksize": 80000},       # 73 列, 年更新 1 万
    "AShareTTMHis": {"year_col": 'REPORT_PERIOD', "chunksize": 80000},          # 82 列, 年更新 2 万
    "ASHARETYPECODE": {"year_col": None, "chunksize": 300000},                  # 4 列
    "CDREODPrices": {"year_col": 'TRADE_DT', "chunksize": 300000},              # 10 列, 年更新 0 万
    "CFundPchRedm": {"year_col": None, "chunksize": 150000},                    # 26 列
    "ChinaClosedFundEODPrice": {"year_col": 'TRADE_DT', "chunksize": 150000},   # 25 列, 年更新 41 万
    "ChinaETFPchRedmList": {"year_col": 'TRADE_DT', "chunksize": 150000},       # 21 列, 年更新 29 万
    "ChinaFeederFund": {"year_col": None, "chunksize": 300000},                 # 6 列
    "ChinaFeederFundZL": {"year_col": None, "chunksize": 300000},               # 3 列
    "ChinaMFMPerformanceEvaluation": {"year_col": 'TRADE_DATE', "chunksize": 300000},  # 12 列
    "ChinaMFPerformance": {"year_col": 'TRADE_DT', "chunksize": 80000},         # 116 列, 年更新 869 万
    "ChinaMutualFundAssetPortfolio": {"year_col": 'F_PRT_ENDDATE', "chunksize": 80000},  # 94 列, 年更新 10 万
    "ChinaMutualFundBenchMark": {"year_col": 'ANN_DT', "chunksize": 300000},    # 19 列
    "ChinaMutualFundBenchmarkEOD": {"year_col": 'TRADE_DT', "chunksize": 300000},  # 5 列, 年更新 570 万
    "ChinaMutualFundDescription": {"year_col": None, "chunksize": 80000},       # 80 列
    "ChinaMutualFundIssue": {"year_col": None, "chunksize": 150000},            # 41 列
    "ChinaMutualFundManager": {"year_col": 'ANN_DATE', "chunksize": 300000},    # 19 列
    "ChinaMutualFundNAV": {"year_col": 'PRICE_DATE', "chunksize": 300000},      # 19 列, 年更新 568 万
    "ChinaMutualFundSector": {"year_col": None, "chunksize": 300000},           # 9 列
    "ChinaMutualFundSectorZL": {"year_col": None, "chunksize": 300000},         # 9 列
    "ChinaMutualFundShare": {"year_col": 'END_DT', "chunksize": 300000},        # 15 列, 年更新 37 万
    "ChinaMutualFundStockPortfolio": {"year_col": 'F_PRT_ENDDATE', "chunksize": 150000},  # 23 列, 年更新 178 万
    "ChinaMutualFundTrackingIndex": {"year_col": None, "chunksize": 300000},    # 7 列
    "ChinaMutualFundTrackingIndexZL": {"year_col": None, "chunksize": 300000},  # 7 列
    "WIND.CHINAOPTIONDESCRIPTION": {"year_col": None, "chunksize": 150000},     # 字典未收录
    "CMFConseption": {"year_col": None, "chunksize": 300000},                   # 10 列
    "CMFIndexDescription": {"year_col": None, "chunksize": 150000},             # 26 列
    "CMFIndexEOD": {"year_col": 'TRADE_DT', "chunksize": 300000},               # 14 列, 年更新 7 万
    "CMFProportionOfInveObj": {"year_col": None, "chunksize": 150000},          # 22 列
    "WIND.COPTIONIMPLIEDVOLATILITY": {"year_col": 'TRADE_DT', "chunksize": 150000},  # 字典未收录
    "HKEXCalendar": {"year_col": None, "chunksize": 300000},                    # 4 列
    "HKGSDBalanceSheet": {"year_col": 'REPORT_PERIOD', "chunksize": 80000},     # 73 列, 年更新 1 万
    "HKGSDCashFlow": {"year_col": 'END_DT', "chunksize": 150000},               # 33 列, 年更新 1 万
    "HKGSDIncome": {"year_col": 'END_DT', "chunksize": 80000},                  # 67 列, 年更新 1 万
    "HKShareDescription": {"year_col": None, "chunksize": 150000},              # 27 列
    "HKStockWindIndustriesMembers": {"year_col": None, "chunksize": 300000},    # 5 列
    "IndexContrastSector": {"year_col": None, "chunksize": 300000},             # 8 列
    "LOFDescription": {"year_col": None, "chunksize": 300000},                  # 7 列
    "WIND.WINDCHINAOPTIONVALUATION": {"year_col": 'TRADE_DT', "chunksize": 150000},  # 字典未收录
}



def _year_binds(year: int) -> dict[str, str]:
    """分片绑定值。

    ★ Wind 的分片列是 VARCHAR2 的 'YYYYMMDD' 字符串 (字典里 53 张分片表无一例外),
      不是 Oracle DATE。绑 datetime 会让 Oracle 做隐式类型转换 —— 轻则索引失效退化成
      全表扫描, 重则直接报 ORA-01861。定长零填充的字符串比较即时间序, 直接比就行。
    """
    return {"y0": f"{year}0101", "y1": f"{year + 1}0101"}


def build_sql(table: str, year_col: str | None) -> str:
    """整张表, 一个条件都不加。分年只是**分片手段**, 不是过滤条件 ——
    所有分片 + NULL 兜底片合起来必须等于整张表。

    ★ 用**半开区间**而不是 `EXTRACT(YEAR FROM col) = :year` (2026-09-09):
      对列套函数会让索引失效, 每个年份分片都退化成一次全表扫描。
      LC_IndexComponentsWeight 2.59 亿行跨 30 年 → 30 次全表扫描 = 77.7 亿行扫描量,
      按实测 68k 行/秒 单这一张表就要 32 小时。这是"导出要几天"的真正原因。
      `col >= :y0 AND col < :y1` 是 sargable 的, 日期列有索引时走 range scan,
      没索引时也只是一次扫描, 不会更差。
      半开区间 (< 次年 1 月 1 日) 而不是 BETWEEN: 后者会把次年元旦零点那一刻算进来,
      同一行落进两个分片。
    """
    if year_col:
        return (f"SELECT * FROM {T(table)} "
                f"WHERE {year_col} >= :y0 AND {year_col} < :y1")
    return f"SELECT * FROM {T(table)}"


def build_null_sql(table: str, year_col: str) -> str:
    """年份列为 NULL 的行 —— `EXTRACT(YEAR FROM col) = :year` 对 NULL 恒为假,
    这些行在任何一个年份分片里都取不到。不补这一刀就是静默丢数据。"""
    return f"SELECT * FROM {T(table)} WHERE {year_col} IS NULL"


# =============================================================================
# 增量 (-i N = 最近 N 个**交易日**)
# =============================================================================
#: 交易日历来源, 按顺序探测实例里第一个存在的 —— (表, 日期列, 附加条件)。
#: 万得有 AShareCalendar 专表 (TRADE_DAYS 是 VARCHAR2(8) 的 'YYYYMMDD');
#: 拿不到就用行情表反推 ——「那天有行情」就是交易日, 结论一样。
TRADING_DAY_SOURCES = (
    ("AShareCalendar", "TRADE_DAYS", "S_INFO_EXCHMARKET = 'SSE'"),
    ("AShareCalendarZL", "TRADE_DAYS", None),
    ("AShareEODPrices", "TRADE_DT", None),
)

#: 「这一行是什么时候变的」列, 按顺序取实例里存在的第一个。
#:
#: ★ 增量**必须**走这类列, 不能走分片列 (REPORT_PERIOD/TRADE_DT)。按报告期开窗口
#:   会漏掉「今天新披露的 2015 年报」—— 它的 REPORT_PERIOD 在 2015。
#: ★ OPDATE 是万得落地库的通用更新时间列 (上一代 export 也用它做 incr_pub_col),
#:   但**数据字典不收录**这类内部列, 所以只能向实例现问 —— 某张表没有就退到
#:   分片列并吼一声, 不假设。
SINCE_COL_CANDIDATES = ("OPDATE", "OPTIME", "UPDATE_DT")

#: 增量分片在包里的落点。**独立目录**而不是混进 <表>/ —— 否则本地导入会把只含
#: 最近几天的文件当成整年分片装进去, 静默截断一整年。目录名以 _ 开头, 即便误装
#: 到 raw 也会被 StateIndex 扫描跳过。
INCR_DIR = "_incremental"

#: 行身份列。万得落地库的物理主键是 OBJECT_ID (上一代 export 把它当内部列丢掉了,
#: 原表镜像下 SELECT * 会带出来), 合并即按它 upsert。
PRIMARY_KEY = "OBJECT_ID"

_INCR_META: dict[str, dict] = {}     # 表 → {since_col, kind, indexed}; 写进 manifest


def _table_exists(engine, table: str) -> bool:
    """只取元数据, 不取行。探交易日历候选时不能用 _dbtypes_cached ——
    那个在表不存在时会打一条「取列类型失败」告警, 探测失败是正常分支不该报警。"""
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql(f"SELECT * FROM {T(table)} WHERE 1=0")
        return True
    except Exception:                        # noqa: BLE001
        return False


def _day_bind(kind: str, day: datetime, width: int = 8):
    """按列的真实类型给绑定值。

    ★ 不要对列套函数 (TO_CHAR / TRUNC / REPLACE) —— 那会让索引失效, 增量查询
      退化成全表扫描。所以是**绑定值去迁就列**, 不是列去迁就绑定值。
    """
    if kind == "date":
        return datetime(day.year, day.month, day.day)
    return day.strftime("%Y-%m-%d") if width >= 10 else day.strftime("%Y%m%d")


def _varchar_date_width(engine, table: str, col: str) -> int:
    """VARCHAR 日期列的存储宽度: 8 = 'YYYYMMDD', 10 = 'YYYY-MM-DD'。
    取一行样本判定 —— 猜错方向会让比较结果整体错位。"""
    try:
        with engine.connect() as conn:
            row = conn.exec_driver_sql(
                f"SELECT {col} FROM {T(table)} WHERE {col} IS NOT NULL AND ROWNUM <= 1"
            ).fetchone()
        if row and row[0]:
            return 10 if len(str(row[0]).strip()) >= 10 else 8
    except Exception:                        # noqa: BLE001
        pass
    return 8


def _nth_latest_trading_day(engine, n: int) -> datetime | None:
    """最近 n 个交易日里**最早**的那一天。取不到返回 None。

    ORDER BY + ROWNUM 而不是 FETCH FIRST —— 后者要 Oracle 12c, 聚源/万得这几个
    实例都可能是 11.x。先用窄时间窗兜住扫描量, 窗口内凑不够 n 天 (长假/停市) 再放宽。
    """
    for tbl, col, extra in TRADING_DAY_SOURCES:
        if not _table_exists(engine, tbl):
            continue
        kind = _dbtypes_cached(engine, tbl).get(col.upper())
        if kind not in ("date", "str"):
            continue
        width = _varchar_date_width(engine, tbl, col) if kind == "str" else 8
        today = datetime.now()
        for span in (2, 4, 12):              # 窗口逐级放宽, 别一上来就扫全表
            lo = _day_bind(kind, today - timedelta(days=n * span + 30), width)
            hi = _day_bind(kind, today, width)
            where = [f"{col} IS NOT NULL", f"{col} >= :lo", f"{col} <= :hi"]
            if extra:
                where.append(extra)
            sql = (f"SELECT MIN(d), COUNT(*) FROM ("
                   f"  SELECT d FROM ("
                   f"    SELECT DISTINCT {col} AS d FROM {T(tbl)} WHERE {' AND '.join(where)}"
                   f"    ORDER BY d DESC"
                   f"  ) WHERE ROWNUM <= :n)")
            try:
                with engine.connect() as conn:
                    got = conn.execute(text(sql), {"lo": lo, "hi": hi, "n": n}).fetchone()
            except Exception as e:           # noqa: BLE001
                _log(f"  ⚠ 交易日历 {tbl}.{col} 查询失败, 换下一个: "
                     f"{type(e).__name__}: {str(e)[:80]}")
                break
            if not got or got[0] is None:
                continue
            day, cnt = got[0], int(got[1] or 0)
            if cnt < n and span != 12:
                continue                     # 窗口里交易日不够, 放宽再来
            d = _year_of_day(day)
            if d is None:
                continue
            _log(f"[增量] 交易日历取自 {tbl}.{col} —— 最近 {n} 个交易日实得 {cnt} 天, "
                 f"起点 {d:%Y-%m-%d}")
            return d
    return None


def _year_of_day(v) -> datetime | None:
    """把日历查询返回值化成 datetime。DATE 列直接是 datetime; VARCHAR 列是
    'YYYYMMDD' / 'YYYY-MM-DD' 字符串。"""
    if isinstance(v, datetime):
        return datetime(v.year, v.month, v.day)
    s = str(v).strip().replace("-", "")
    if len(s) >= 8 and s[:8].isdigit():
        return datetime(int(s[:4]), int(s[4:6]), int(s[6:8]))
    return None


def resolve_since(engine, trading_days: int | None, since_arg: str | None) -> datetime:
    """确定增量窗口起点 (含)。

    --since 显式给就用它; 否则按 N 个交易日回推。实例里找不到任何交易日历时
    **不静默降级成 N 个自然日** —— 那会少覆盖约 4 成日历天数, 是漏数据。
    改用 ceil(N*7/5)+5 个自然日, 宁可**多覆盖**: 合并是按主键 upsert 的,
    多捞的行只是重写一遍, 少捞的行才是永久缺失。
    """
    if since_arg:
        d = _year_of_day(since_arg)
        if d is None:
            sys.exit(f"错误: --since 格式不对 ({since_arg!r}), 要 YYYY-MM-DD 或 YYYYMMDD")
        _log(f"[增量] 起点由 --since 指定: {d:%Y-%m-%d}")
        return d
    d = _nth_latest_trading_day(engine, trading_days)
    if d is not None:
        return d
    days = -(-trading_days * 7 // 5) + 5
    d = datetime.now() - timedelta(days=days)
    d = datetime(d.year, d.month, d.day)
    _log(f"[增量] ★ 实例里没找到可用的交易日历表 ({[s[0] for s in TRADING_DAY_SOURCES]}), "
         f"改按 {days} 个自然日回推 (= {trading_days} 交易日向上放宽, 宁多勿少) "
         f"→ 起点 {d:%Y-%m-%d}")
    return d


def _indexed_first_cols(engine) -> dict[str, set[str]]:
    """每张表「有索引且是索引首列」的列 —— 增量条件落在它上面才走 range scan,
    否则就是一次全表扫描。只读元数据, 一次查完不逐表往返。"""
    out: dict[str, set[str]] = {}
    try:
        with engine.connect() as conn:
            for tname, col in conn.exec_driver_sql(
                    "SELECT table_name, column_name FROM ALL_IND_COLUMNS "
                    "WHERE column_position = 1"):
                out.setdefault(str(tname).upper(), set()).add(str(col).upper())
    except Exception as e:                   # noqa: BLE001
        _log(f"  ⚠ 索引元数据取不到 ({type(e).__name__}), 跳过「是否全表扫描」提示")
    return out


def _since_col_of(engine, table: str) -> tuple[str | None, str | None]:
    """这张表用哪一列做增量条件。返回 (列名, 'date'|'str')。"""
    kinds = _dbtypes_cached(engine, table)
    if not kinds:
        return None, None
    for c in SINCE_COL_CANDIDATES:
        if kinds.get(c) in ("date", "str"):
            return c, kinds[c]
    ycol = (TABLES.get(table, {}).get("year_col") or "").upper()
    if ycol and kinds.get(ycol) in ("date", "str"):
        _log(f"  ⚠ {table}: 没有任何更新时间列, 增量退化到分片列 {ycol} —— "
             f"窗口落在业务日期而不是「这行什么时候变的」, "
             f"今天新披露的旧日期数据会漏掉。")
        return ycol, kinds[ycol]
    return None, None


def build_incr_sql(table: str, col: str) -> str:
    """整张表按更新时间开窗, 其余一个条件都不加 —— 与全量 SELECT * 同源同列。"""
    return f"SELECT * FROM {T(table)} WHERE {col} >= :since"


def run_incr_task(engine, table: str, since: datetime, staging: Path,
                  idx_cols: dict[str, set[str]], dry_run: bool = False):
    """跑一张表的增量。返回 (相对路径, 行数); 失败返回 None 并记失败日志。"""
    if _STOP.is_set():
        return None
    out = staging / INCR_DIR / f"{D(table)}.parquet"
    rel = str(out.relative_to(staging))
    if dry_run:
        print(f"  [DRY-RUN] {table}: "
              f"{build_incr_sql(table, '<' + '|'.join(SINCE_COL_CANDIDATES) + '>')}")
        return rel, 0
    col, kind = _since_col_of(engine, table)
    if col is None:
        with _LOCK:
            capture_failure(
                engine, f"{table}[incr]", f"SELECT * FROM {T(table)} WHERE <更新时间列> >= :since",
                RuntimeError("这张表没有任何可用作增量条件的日期列 "
                             f"(找过 {SINCE_COL_CANDIDATES} 和分片列) —— 本表本轮未导出, "
                             "要更新它只能全量重导"),
                staging)
        _log(f"  ✗ {table}: 找不到增量条件列, 跳过 (要更新它得全量重导)")
        return None
    width = _varchar_date_width(engine, table, col) if kind == "str" else 8
    sql = build_incr_sql(table, col)
    params = {"since": _day_bind(kind, since, width)}
    indexed = col.upper() in idx_cols.get(table.upper(), set())
    with _LOCK:
        _INCR_META[table] = {"since_col": col.lower(), "kind": kind, "indexed": indexed}
    t0 = time.time()
    try:
        n = _save(engine, sql, params, table, out, TABLES[table].get("chunksize") or 300000)
    except KeyboardInterrupt:
        out.unlink(missing_ok=True)
        return None
    except Exception as e:                   # noqa: BLE001
        with _LOCK:
            capture_failure(engine, f"{table}[incr]", sql, e, staging)
        _log(f"  ✗ {table} [增量] 失败: {type(e).__name__}: {str(e)[:100]}")
        return None
    _log(f"  ✓ {table} [增量 {col}{'' if indexed else ' ·全表扫描'}] "
         f"{n:,} 行 ({time.time()-t0:.1f}s)")
    return rel, n


def _rows_of(path: Path) -> int:
    """已存在分片的真实行数 —— --resume 跳过时要拿它填 manifest, 不能记 0。"""
    try:
        import pyarrow.parquet as pq
        return pq.ParquetFile(str(path)).metadata.num_rows
    except Exception:  # noqa: BLE001
        return 0


def _rename(df: pd.DataFrame, table: str) -> pd.DataFrame:
    """列名一律小写 (用户 2026-09-15 裁定, 适用 raw 全部数据源)。

    为什么统一成小写而不是跟字典的写法走:
      字典里同一个语义有三种写法 —— 聚源是驼峰 (InfoPublDate)、Wind 是全大写下划线
      (S_INFO_WINDCODE)、米筐有 camelCase 尾巴 (operating_payoutTTM)。而 Oracle 返回的
      又是全大写、SQLAlchemy 再折成小写。跨源消费时"这一列到底怎么拼"要一张表一张表地记,
      是纯粹的心智负担。统一小写之后, 消费端不必再猜大小写。
      gogoal / mkt 的导出本来就是这么做的, 这次把 gild / wind 也对齐。

    ★ 只动列名大小写, 不动顺序、不动数量。
    """
    ren = {c: c.lower() for c in df.columns if c != c.lower()}
    return df.rename(columns=ren) if ren else df


#: 写 parquet 的临时后缀。先写 `<名>.__writing__` 再原子改名 ——
#: 按年分片的 --resume 是靠"这一年的文件在不在"判断的, 写到一半被杀留下的半截文件
#: 会被当成"已导完"直接跳过, 那一年就静默少了数据。_save_scan_split 早就这么做了,
#: 按年分片这条路径一直没有。
_WRITING = ".__writing__"

def _save_parquet_chunked(engine, sql, params, dataset, out_path, chunksize):
    """流式读取 + 流式写入 parquet，内存占用 ≈ 1 chunk。"""
    import pyarrow as pa
    import pyarrow.parquet as pq

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(out_path.name + _WRITING)
    writer = None
    schema = None
    total_rows = 0
    try:
        for chunk in pd.read_sql(sql, engine, params=params, chunksize=chunksize):
            if _STOP.is_set():
                raise KeyboardInterrupt("用户中断")
            # ★ 按年分片路径也要按库类型校正 —— 这段原先只做在 _save_scan_split 里,
            #   而默认模式是按年分片: 某一年首个 chunk 该列全 NULL 就被推成 null 类型
            #   提升为 float64, 后续 chunk 出现真实日期时 cast 报
            #   "Unsupported cast from timestamp[us] to double"。
            #   C_EX_Stock / C_EX_TargetPrice 2026-09-10 整表导不出来就是这个。
            chunk = _coerce_by_db_types(_rename(chunk, dataset["_table"]),
                                        _dbtypes_cached(engine, dataset["_table"]))
            table = pa.Table.from_pandas(chunk, preserve_index=False)
            if schema is None:
                # 首个 chunk: 将 null 类型列提升为 float64，固定 schema
                fields = []
                for field in table.schema:
                    if pa.types.is_null(field.type):
                        fields.append(pa.field(field.name, pa.float64(), nullable=True))
                    else:
                        fields.append(field)
                schema = pa.schema(fields, metadata=table.schema.metadata)
                table = table.cast(schema)
                writer = pq.ParquetWriter(str(tmp_path), schema, compression="zstd")
            else:
                # 后续 chunk: cast 到固定 schema（处理 null↔double 漂移）
                table = table.cast(schema)
            writer.write_table(table)
            total_rows += len(chunk)
            print(f".", end="", flush=True)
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

def _save_scan_split(engine, table, ycol, staging, chunksize):
    """**一次全表扫描**, 边读边按年份把行分流到各自的 parquet —— 分年导出的替代。

    为什么必须这么做 (2026-09-09 实测):
      分年查询 `WHERE col >= :y0 AND col < :y1` 取一整年只占全表约 1%, Oracle 优化器
      仍然选全表扫描 (range scan 回表更贵) —— 所以**每个年份分片都是一次全表扫描**。
      按库快照算总账: 分年 592.8 亿行扫描 (257 小时) vs 一次扫描 19.6 亿行 (8.5 小时),
      **30.2 倍**。这就是"导出要几天"的根源, 调 arraysize / 改 sargable 条件都只是
      1.4~1.6 倍的边角料, 数量级差距只能靠消除重复扫描拿回来。

    代价: 一张表要么整张导完, 要么中断后整张重来 (不像分年能 resume 到单个年份)。
    对最大的表 (2.59 亿行) 约 1 小时, 可以接受。

    返回 {相对路径: 行数}。
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    out_dir = staging / D(table)
    if out_dir.exists():
        # 走到这里说明没有完成标记 = 上一轮没导完。旧文件可能是 per-year 模式的
        # 残留 (年份不全) 或 scan 中断的半成品, 混在一起会让 manifest 行数虚高,
        # 本地 import 后也分不清哪些是这一轮的。整个清掉重来。
        stale = [f for f in out_dir.iterdir() if f.is_file()]
        if stale:
            _log(f"  [清理] {table} 有 {len(stale)} 个未完成的旧分片, 重导前清空")
            for f in stale:
                f.unlink()
    out_dir.mkdir(parents=True, exist_ok=True)
    dbtypes = _db_column_types(engine, table)
    writers: dict[str, Any] = {}
    schema = None
    counts: dict[str, int] = {}
    tmp_suffix = ".__writing__"

    def _key(ts) -> str:
        # 年份列为 NULL 的行单独成片 —— 它们不属于任何年份, 但必须搬回来
        return f"_null_{ycol.lower()}" if pd.isna(ts) else str(pd.Timestamp(ts).year)

    try:
        for chunk in pd.read_sql(build_sql(table, None), engine, chunksize=chunksize):
            if _STOP.is_set():
                raise KeyboardInterrupt("用户中断")
            chunk = _coerce_by_db_types(_rename(chunk, table), dbtypes)
            if ycol not in chunk.columns:
                col = next((c for c in chunk.columns if c.upper() == ycol.upper()), None)
                if col is None:
                    raise KeyError(f"{table} 无年份列 {ycol}; 实际列 {list(chunk.columns)[:10]}")
                ycol_actual = col
            else:
                ycol_actual = ycol
            keys = pd.to_datetime(chunk[ycol_actual], errors="coerce").map(_key)
            for key, sub in chunk.groupby(keys, sort=False):
                tb = pa.Table.from_pandas(sub, preserve_index=False)
                if schema is None:
                    schema = pa.schema(
                        [pa.field(f.name, pa.float64(), nullable=True)
                         if pa.types.is_null(f.type) else f for f in tb.schema],
                        metadata=tb.schema.metadata)
                tb = tb.cast(schema)
                if key not in writers:
                    writers[key] = pq.ParquetWriter(
                        str(out_dir / f"{key}.parquet{tmp_suffix}"), schema, compression="zstd")
                    counts[key] = 0
                writers[key].write_table(tb)
                counts[key] += len(sub)
    finally:
        for w in writers.values():
            w.close()

    # 全部写完才改名 —— 中断留下的是 .__writing__, 不会被 --resume 当成完成品
    out: dict[str, int] = {}
    for key, n in counts.items():
        tmp = out_dir / f"{key}.parquet{tmp_suffix}"
        final = out_dir / f"{key}.parquet"
        tmp.replace(final)
        out[str(final.relative_to(staging))] = n
    # ★ 完成标记: --resume 只认这个文件, 不认"目录里有 parquet"。
    #   否则上一轮 per-year 模式只导了几年就中断的表, 会被当成已完成而整张跳过,
    #   缺失的年份永远补不回来且不报错 —— 静默丢数据。
    (out_dir / SCAN_DONE).write_text(json.dumps({
        "table": table, "year_col": ycol, "mode": "scan",
        "rows": sum(out.values()), "files": len(out),
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False), encoding="utf-8")
    return out


def _resolve_tables(names: list[str], what: str) -> list[str]:
    """把命令行给的表名解析成 TABLES 的键。名字不认识就**报错退出**。

    原来只打一行 WARNING 然后继续 —— 拼错一个表名的后果是"导了 0 张表,
    退出码 0", 而这条 WARNING 早被后面几千行分片日志冲走了。
    另外允许用裸表名指代带 schema 前缀的键 (COPTIONIMPLIEDVOLATILITY
    ↔ WIND.COPTIONIMPLIEDVOLATILITY), 并且大小写不敏感。
    """
    import difflib
    index: dict[str, str] = {}
    for key in TABLES:
        index[key.lower()] = key
        index[key.rpartition(".")[2].lower()] = key
    out, bad = [], []
    for n in names:
        hit = index.get(n.lower())
        (out.append(hit) if hit else bad.append(n))
    if bad:
        print(f"错误: {what} 里有 {len(bad)} 个未登记的表: {bad}")
        for n in bad:
            near = difflib.get_close_matches(n.lower(), index, n=3, cutoff=0.6)
            if near:
                print(f"    {n} → 是不是想写 {sorted({index[x] for x in near})}?")
        print("    用 --list 看全部已登记的表")
        sys.exit(2)
    return list(dict.fromkeys(out))


def _parse_years(spec: str) -> list[int]:
    """解析 --years: "1980-2009" 或 "1995,1996,2003" 或混合 "1990-1995,2003"。"""
    out = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out |= set(range(int(a), int(b) + 1))
        else:
            out.add(int(part))
    return sorted(out)


_FAILURES: list[dict] = []
#: 并行时护住 _FAILURES 追加与 print —— 多 worker 同时输出会把行搅在一起
#: scan 模式的完成标记文件名 —— --resume 判断"这张表导完了没"的唯一依据
SCAN_DONE = "_scan_done.json"
_LOCK = threading.Lock()
#: Ctrl+C 后置位。worker 在每个任务、每个 chunk 边界检查它主动退出 ——
#: 单靠 KeyboardInterrupt 是不够的: 它只送到主线程, 而 worker 阻塞在
#: pandas.read_sql 的 C 层, 且 ThreadPoolExecutor 退出 with 块时会
#: shutdown(wait=True) 等完剩下的两千多个任务。
_STOP = threading.Event()


def _install_sigint():
    """第一次 Ctrl+C 优雅停, 第二次强杀。"""
    import signal

    def handler(sig, frame):  # noqa: ANN001, ARG001
        if _STOP.is_set():
            print("\n[中断] 再次收到 Ctrl+C, 强制退出。分片是先写 .__writing__ 再原子改名的, "
                  "所以不会留下半成品成品名; --resume 按分片续跑, 没写完的那片下次重来",
                  flush=True)
            os._exit(130)
        _STOP.set()
        print("\n[中断] 收到 Ctrl+C —— 正在跑的分片会在下一个 chunk 边界停下, "
              "已完成的表保留。再按一次立即强退。", flush=True)

    try:
        signal.signal(signal.SIGINT, handler)
    except Exception:  # noqa: BLE001
        pass          # 非主线程 / 某些环境不支持, 退化成默认行为


def _log(msg: str) -> None:
    with _LOCK:
        print(msg, flush=True)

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

def create_manifest(staging, file_results, incremental=False, lookback_days=None,
                    since=None, year_cols=None):
    manifest = {
        "export_time": datetime.now().isoformat(),
        "incremental": incremental,
        "lookback_days": lookback_days if incremental else None,
        # ★ 单位是**交易日**不是自然日 (用户 2026-09-16 定)。本地合并侧只认
        #   since/primary_key/year_cols 三项, lookback_trading_days 是给人看的。
        "lookback_trading_days": lookback_days if incremental else None,
        "since": since.strftime("%Y-%m-%d") if (incremental and since) else None,
        "primary_key": PRIMARY_KEY.lower() if incremental else None,
        # 合并时要靠它把增量行分回各年份分片 —— 增量条件是更新时间, 一行可能属于任何一年
        "year_cols": year_cols or {},
        "incr_meta": dict(_INCR_META) if incremental else {},
        "datasets": {},
        "files": [],
        "total_rows": 0,
        "total_size": 0,
    }
    for rel_path, rows in file_results:
        # ★ manifest 里的 path 一律写正斜杠 —— 导出脚本跑在 Windows 上时
        #   str(Path.relative_to()) 产出反斜杠, 而 tar 里始终是正斜杠, 本地导入侧
        #   逐个判 MISSING (2026-09-17 wind 那轮 1696/1696 全挂, 整包装不进去)。
        rel_path = str(rel_path).replace("\\", "/")
        full_path = staging / rel_path
        if not full_path.exists():
            continue
        size = full_path.stat().st_size
        # 增量包所有文件都在 _incremental/ 下, 按目录归组就只剩一个组, 看不出哪张表
        # 有变动 —— 按文件名 (= 表名) 归组才有信息量。
        ds_name = (Path(rel_path).stem if incremental and rel_path.startswith(INCR_DIR + "/")
                   else rel_path.split("/")[0])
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
    base = f"wind_export_{datetime.now():%Y%m%d_%H%M%S}"
    _warn_foreign_parts(output, base)
    tar_gz_path = output / f"{base}.tar.gz"
    print(f"\n[打包] 创建 tar.gz...", end="", flush=True)
    t0 = time.time()
    with tarfile.open(tar_gz_path, "w:gz", compresslevel=9) as tar:
        tar.add(str(staging), arcname="wind")
    total_size = tar_gz_path.stat().st_size
    print(f" {total_size / 1024 / 1024:.1f} MB ({time.time()-t0:.1f}s)")

    if total_size <= max_bytes:
        print(f"[分片] 无需分片 (≤ {max_bytes // 1024 // 1024} MB)")
        return [tar_gz_path]

    n_parts = (total_size + max_bytes - 1) // max_bytes
    print(f"[分片] {total_size / 1024 / 1024:.1f} MB → {n_parts} 个分片")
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
# 导出
# =============================================================================
def _save(engine, sql, params, table, out_path, chunksize):
    """流式导出一片。返回行数; 0 行也会落一个空 parquet, 保持分片完整。"""
    ds = {"_table": table}          # _save_parquet_chunked 只用它做 post_process 钩子
    return _save_parquet_chunked(engine, sql, params, ds, out_path, chunksize)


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


def run_bench_year(engine, tables, year=2023):
    """对比同一年份分片的两种写法, 看索引到底有没有被用上。

        EXTRACT(YEAR FROM col) = 2023   ← 对列套函数, 索引失效 → 全表扫描
        col >= 2023-01-01 AND col < 2024-01-01  ← sargable → 有索引就走 range scan

    这是"导出要几天还是几小时"的分水岭: 前者每个年份分片都扫全表, 一张跨 30 年的
    大表就是 30 次全表扫描。行数必须一致, 否则说明两种写法语义不等价。
    """
    for tbl in tables:
        spec = TABLES.get(tbl)
        if not spec or not spec.get("year_col"):
            print(f"跳过 {tbl} (未登记或非分年表)")
            continue
        ycol = spec["year_col"]
        print(f"\n=== {tbl}.{ycol} — {year} 年整片 ===")
        cases = [
            ("EXTRACT (旧)", f"SELECT * FROM {T(tbl)} WHERE EXTRACT(YEAR FROM {ycol}) = :y",
             {"y": year}),
            ("范围   (新)", f"SELECT * FROM {T(tbl)} WHERE {ycol} >= :y0 AND {ycol} < :y1",
             _year_binds(year)),
        ]
        got = []
        for label, sql, params in cases:
            t0 = time.time()
            try:
                n = sum(len(c) for c in pd.read_sql(sql, engine, params=params, chunksize=200_000))
            except Exception as e:  # noqa: BLE001
                print(f"  {label}: 失败 {type(e).__name__}: {str(e)[:90]}")
                continue
            el = time.time() - t0
            got.append(n)
            print(f"  {label}: {el:>7.1f}s  {n:>12,} 行  {n/max(el,0.001):>10,.0f} 行/秒")
        if len(got) == 2 and got[0] != got[1]:
            print(f"  ★ 两种写法行数不一致 ({got[0]:,} vs {got[1]:,}) —— 语义不等价, 先别用新写法")
        elif len(got) == 2:
            print("  ✓ 行数一致, 语义等价")


def run_bench(engine, tables, arraysize_list, rows=200_000):
    """测速: 同一张表在不同 arraysize 下取 N 行要多久 —— 用实测定参数, 不靠猜。

        python3 wind_export.py --bench QT_DailyQuote
    """
    from sqlalchemy import event
    for tbl in tables:
        if tbl not in TABLES:
            print(f"跳过未登记的表 {tbl}")
            continue
        print(f"\n=== {tbl} — 取前 {rows:,} 行 ===")
        sql = f"SELECT * FROM {T(tbl)} WHERE ROWNUM <= {rows}"
        for a in arraysize_list:
            holder = {"a": a}

            @event.listens_for(engine, "before_cursor_execute")
            def _tmp(conn, cursor, statement, p, context, many, _h=holder):  # noqa: ANN001
                try:
                    cursor.arraysize = _h["a"]
                    cursor.prefetchrows = _h["a"] + 1
                except Exception:  # noqa: BLE001
                    pass

            t0 = time.time()
            try:
                n = sum(len(c) for c in pd.read_sql(sql, engine, chunksize=100_000))
            except Exception as e:  # noqa: BLE001
                print(f"  arraysize={a:>6,}: 失败 {type(e).__name__}: {str(e)[:80]}")
                event.remove(engine, "before_cursor_execute", _tmp)
                continue
            el = time.time() - t0
            print(f"  arraysize={a:>6,}: {el:>6.1f}s  {n/max(el,0.001):>10,.0f} 行/秒")
            event.remove(engine, "before_cursor_execute", _tmp)


#: 起点探测结果的缓存文件 (落在 staging 里)。
#: `SELECT MIN(日期列) FROM 表` 在没有索引的大表上就是一次全表扫描, 52 张表
#: 每次 --resume 都重来一遍 —— 屏幕上停在"[探测] …"十几分钟不动, 看起来就像
#: "从头开始跑了"。起点是表的历史左端, 续跑期间不会变, 缓存下来即可。
PROBE_CACHE = "_probe.json"

#: 配置的年份列在这个实例上不存在时, 按这个顺序找替代 (Wind 的常见写法)。
#: 本地数据字典比实例新是常态 —— ChinaMutualFundShare 的 END_DT 字典里有
#: (还是主键的一半), 实例却报 ORA-00904。
YEAR_COL_FALLBACKS = (
    "TRADE_DT", "TRADE_DATE", "PRICE_DATE", "EST_DT", "REPORT_PERIOD",
    "F_PRT_ENDDATE", "ENDDATE", "END_DT", "ANN_DT", "ANN_DATE",
    "S_PROFITNOTICE_PERIOD", "EX_DATE", "CHANGE_DATE", "OPDATE",
)


def _load_probe_cache(staging: Path) -> dict[str, int]:
    f = staging / PROBE_CACHE
    if not f.exists():
        return {}
    try:
        raw = json.loads(f.read_text(encoding="utf-8"))
    except Exception:                        # noqa: BLE001
        return {}
    return {k: int(v) for k, v in raw.items() if isinstance(v, int) or str(v).isdigit()}


def _save_probe_cache(staging: Path, starts: dict) -> None:
    keep = {k: v for k, v in starts.items() if isinstance(v, int)}
    if not keep:
        return
    staging.mkdir(parents=True, exist_ok=True)
    f = staging / PROBE_CACHE
    tmp = f.with_name(f.name + _WRITING)
    tmp.write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def _effective_year_col(engine, table: str, want: str | None) -> str | None:
    """这个实例上真正能用的年份列。

    只看元数据 (`SELECT * WHERE 1=0`, 已按表缓存), 不扫表。配置的列在就用配置的;
    不在就按 YEAR_COL_FALLBACKS 挑一个存在的; 都没有就退化成整表一片 ——
    整表一片也比"整张表不导"强, 但要吼一声, 因为大表整片就是一次全表扫描。
    """
    if not want:
        return None
    cols = _dbtypes_cached(engine, table)
    if not cols:                             # 元数据拿不到就别乱改, 按配置走
        return want
    if want.upper() in cols:
        return want
    for alt in YEAR_COL_FALLBACKS:
        if alt in cols:
            _log(f"  ⚠ {table}: 配置的年份列 {want} 在本实例不存在, 改用 {alt} "
                 f"(本地数据字典版本比实例新)")
            return alt
    _log(f"  ★ {table}: 配置的年份列 {want} 不存在, 也找不到任何可用日期列 "
         f"({sorted(cols)[:6]}…) —— 退化成整表一片, 这是一次全表扫描")
    return None


def plan_tasks(engine, targets, staging, year_end, only_years=None,
               dry_run=False, resume=False, workers=1, scan_split=True):
    """把 131 张表摊平成**分片级**任务列表 [(表, 年份|None), ...]。

    粒度是分片而不是表 —— 按表并行的话, 一张 30 年的大表仍然要串行跑 30 次查询,
    等于没提速; 摊平后 worker 抢的是单个年份, 大表自己就能占满所有 worker。

    年份范围要先查 MIN(日期列), 这一步也并行 (74 张表 74 条查询, 无索引时是全表扫描)。
    """
    plan: list[tuple[str, int | None | str]] = []
    #  scan 模式不需要探测起点 —— 一次扫全表, 年份由数据自己决定
    need_probe = [] if scan_split and not only_years else [
        t for t in targets if TABLES[t].get("year_col") and not only_years]

    # 年份列按实例校正 (只读元数据), 放在探测之前 —— 列都不存在就别费那次全表扫描
    ycols: dict[str, str | None] = {}
    if need_probe and not dry_run:
        for t in need_probe:
            eff = _effective_year_col(engine, t, TABLES[t].get("year_col"))
            ycols[t] = eff
            # ★ 写回 TABLES: run_task 建 SQL、_task_path 起 NULL 片文件名、
            #   _save_scan_split 找分流列, 读的都是 TABLES。只改 plan 会让
            #   SQL 用一列、文件名写另一列, 对不上。
            TABLES[t]["year_col"] = eff
        need_probe = [t for t in need_probe if ycols[t]]

    starts: dict[str, int | None] = {}
    if not dry_run:
        # --resume 复用上一轮的探测结果: 起点是表的历史左端, 续跑期间不会变,
        # 而每次重探 52 次 MIN() 在无索引大表上就是 52 次全表扫描。
        cached = _load_probe_cache(staging) if resume else {}
        hit = [t for t in need_probe if t in cached]
        if hit:
            print(f"[探测] 复用上一轮结果 {len(hit)} 张 (--resume)")
            starts.update({t: cached[t] for t in hit})
            need_probe = [t for t in need_probe if t not in cached]
    if need_probe and not dry_run:
        print(f"[探测] {len(need_probe)} 张分年表的起点 (并发 {workers})...", flush=True)
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_probe_min_year_of, engine, t, ycols.get(t) or TABLES[t]["year_col"]): t
                    for t in need_probe}
            for f in as_completed(futs):
                starts[futs[f]] = f.result()
        _save_probe_cache(staging, starts)
        bad = [t for t, y in starts.items() if y is None]
        if bad:
            # 只 print 一行是不够的: 探测失败等于整张表不导, 而屏幕会被后面几千行
            # 分片日志冲走, 最后 manifest 里少了表也没人知道。记进 _FAILURES,
            # 让它出现在 _failures/SUMMARY.md 和收尾的失败汇总里。
            print(f"  ✗ {len(bad)} 张表探测起点失败, 整表跳过: {bad}")
            for t in bad:
                capture_failure(
                    engine, f"{t}[probe]",
                    f"SELECT MIN({TABLES[t].get('year_col')}) FROM {T(t)}",
                    RuntimeError("探测数据起点失败 (表不存在/无权限/日期列名不对), "
                                 "不猜起点以免静默截断 —— 本表整张未导出"),
                    staging)

    for table in targets:
        spec = TABLES[table]
        ycol = ycols.get(table, spec.get("year_col")) if not dry_run else spec.get("year_col")
        if not ycol:
            plan.append((table, None))
            continue
        if scan_split and not only_years:
            plan.append((table, "__SCAN__"))   # 一次扫描内部分流成各年份文件
            continue
        if only_years:
            years = only_years
        else:
            y0 = starts.get(table)
            if y0 is None:
                if not dry_run:
                    continue
                y0 = 1990                      # dry-run 不连库, 给个占位区间看规模
            years = list(range(y0, year_end + 1))
        plan += [(table, y) for y in years]
        if not only_years:
            plan.append((table, "__NULL__"))   # 日期列为 NULL 的行, 任何年份分片都取不到

    if resume:
        before = len(plan)
        def _done(t, y):
            if y == "__SCAN__":
                # 只认完成标记。目录里有 parquet **不代表**导完了 —— 可能是上一轮
                # per-year 模式导到一半留下的, 或 scan 中途被杀。
                return (staging / D(t) / SCAN_DONE).exists()
            return _task_path(staging, t, y).exists()
        plan = [(t, y) for t, y in plan if not _done(t, y)]
        if before - len(plan):
            print(f"[续跑] 跳过已存在的 {before - len(plan)} 个分片")
    return plan


def D(table: str) -> str:
    """落地目录名 = **裸表名**。

    少数表在 TABLES 里带 schema 前缀 (WIND.COPTIONIMPLIEDVOLATILITY) —— 前缀是
    查询时定位对象用的, 不是表名的一部分。带进目录名会让 raw 里冒出
    `WIND.COPTIONIMPLIEDVOLATILITY/` 这种和其余 86 张不一致的目录。
    """
    return table.rpartition(".")[2]


def _task_path(staging: Path, table: str, year) -> Path:
    if year == "__SCAN__":
        return staging / D(table)       # 目录, scan 模式产出多个文件
    if year is None:
        return staging / D(table) / "all.parquet"
    if year == "__NULL__":
        ycol = TABLES[table]["year_col"]
        return staging / D(table) / f"_null_{ycol.lower()}.parquet"
    return staging / D(table) / f"{year}.parquet"


def run_task(engine, table, year, staging, dry_run=False):
    """跑一个分片。返回 (相对路径, 行数); 失败返回 None 并记失败日志。"""
    if _STOP.is_set():
        return None          # 已中断: 排队中的任务直接放弃, 不再发查询
    spec = TABLES[table]
    ycol = spec.get("year_col")
    cs = spec.get("chunksize") or 300000
    out = _task_path(staging, table, year)
    rel = str(out.relative_to(staging))

    if year == "__SCAN__":
        if dry_run:
            return rel, 0
        t0 = time.time()
        try:
            got = _save_scan_split(engine, table, ycol, staging, cs)
        except KeyboardInterrupt:
            return None      # 中断不是失败, 不进失败日志 (没有完成标记, 下次自然重导)
        except Exception as e:  # noqa: BLE001
            with _LOCK:
                capture_failure(engine, f"{table}[scan]", build_sql(table, None), e, staging)
            _log(f"  ✗ {table} [scan] 失败: {type(e).__name__}: {str(e)[:100]}")
            return None
        n = sum(got.values())
        _log(f"  ✓ {table} [一次扫描] {n:,} 行 → {len(got)} 个年份片 "
             f"({time.time()-t0:.0f}s)")
        return list(got.items())

    if year is None:
        sql, params, tag = build_sql(table, None), None, "all"
    elif year == "__NULL__":
        sql, params, tag = build_null_sql(table, ycol), None, f"NULL {ycol}"
    else:
        sql = build_sql(table, ycol)
        params = _year_binds(year)
        tag = str(year)

    if dry_run:
        return rel, 0

    t0 = time.time()
    try:
        n = _save(engine, sql, params, table, out, cs)
    except KeyboardInterrupt:
        out.unlink(missing_ok=True)      # 半截的分片文件不能留, 会被当成完成品
        return None
    except Exception as e:  # noqa: BLE001
        with _LOCK:
            capture_failure(engine, f"{table}[{tag}]", sql, e, staging)
        _log(f"  ✗ {table} [{tag}] 失败: {type(e).__name__}")
        return None
    if year == "__NULL__" and not n:
        out.unlink(missing_ok=True)            # 没有这类行就不留空文件
        return None
    _log(f"  ✓ {table} [{tag}] {n:,} 行 ({time.time()-t0:.1f}s)")
    return rel, n


def _year_of(v) -> int | None:
    """把 MIN(日期列) 的返回值化成年份。

    ★ 两种真身都要认: 聚源的日期列是 Oracle DATE (驱动返回 datetime, 有 .year),
      Wind 的是 VARCHAR2(8) 的 'YYYYMMDD' 字符串 (没有 .year)。
      原来直接写 v.year, 放到 Wind 上会抛 AttributeError 被下面的 except 吞掉、
      返回 None, 于是**每一张分年表都被判成"探测失败"整表跳过** —— 正是
      2026-09-11 那轮 21 个数据集无声消失的同一种死法。
    """
    if v is None:
        return None
    if hasattr(v, "year"):
        return int(v.year)
    m = re.match(r"\s*(\d{4})", str(v))
    if not m:
        return None
    y = int(m.group(1))
    return y if 1900 <= y <= 2100 else None      # 明显不是年份就当没探到, 不硬用


def _probe_min_year_of(engine, table, ycol):
    """MIN(日期列) 的年份 —— 起点去库里问, 不写死也不猜。"""
    try:
        with engine.connect() as conn:
            v = conn.execute(text(f"SELECT MIN({ycol}) FROM {T(table)}")).scalar()
    except Exception as e:  # noqa: BLE001
        # 不静默: 探测失败 = 整张表不导, 原因必须能看见
        _log(f"  ✗ {table} 探测起点失败: {type(e).__name__}: {str(e)[:120]}")
        return None
    y = _year_of(v)
    if y is None:
        _log(f"  ✗ {table} 探测起点失败: MIN({ycol}) = {v!r}, 解析不出年份")
    return y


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


def run_incremental(engine, targets, trading_days: int, args) -> int:
    """增量导出: 每张表一个 _incremental/<表>.parquet。

    与全量的区别只有 WHERE —— 列还是 SELECT *, 类型还是按库校正, 所以产出的
    parquet 与全量分片逐列同型, 合并时不会引入跨年类型漂移。
    """
    since = (resolve_since(engine, trading_days, args.since)
             if not args.dry_run else datetime.now() - timedelta(days=trading_days * 2))
    idx_cols = {} if args.dry_run else _indexed_first_cols(engine)
    (STAGING_DIR / INCR_DIR).mkdir(parents=True, exist_ok=True)
    print(f"[增量] {len(targets)} 张表, 窗口 {since:%Y-%m-%d} 起 "
          f"({trading_days} 个交易日), 并发 {args.workers} → {STAGING_DIR / INCR_DIR}")

    results: list[tuple[str, int]] = []
    t0 = time.time()
    if args.dry_run:
        for t in targets:
            r = run_incr_task(None, t, since, STAGING_DIR, idx_cols, True)
            if r:
                results.append(r)
        print(f"\n[DRY-RUN] 将产出 {len(results)} 个增量文件")
        return 0

    ex = ThreadPoolExecutor(max_workers=args.workers)
    interrupted = False
    try:
        futs = {ex.submit(run_incr_task, engine, t, since, STAGING_DIR, idx_cols): t
                for t in targets}
        for i, f in enumerate(as_completed(futs), 1):
            try:
                r = f.result()
            except KeyboardInterrupt:
                r = None
            except Exception as e:           # noqa: BLE001
                _log(f"  ✗ {futs[f]} worker 异常: {type(e).__name__}: {e}")
                r = None
            if r:
                results.append(r)
            if i % 20 == 0 or i == len(futs):
                _log(f"  ── {i}/{len(futs)} 张表, 已用 {(time.time()-t0)/60:.1f} 分")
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
        print(f"\n[已中断] 完成 {len(results)} 张表。**不打包** —— "
              f"半截的增量包装到本地会让没导到的表停在旧数据上, 而 manifest 看着是成功的。")
        return 130

    kept: list[tuple[str, int]] = []
    for rel, n in results:
        if n:
            kept.append((rel, n))
        else:
            (STAGING_DIR / rel).unlink(missing_ok=True)
            _INCR_META.pop(Path(rel).stem, None)
    print(f"\n[小计] {len(kept)} 张表有变动 / {sum(n for _, n in kept):,} 行 "
          f"(另有 {len(results)-len(kept)} 张窗口内无变动), 耗时 {(time.time()-t0)/60:.1f} 分")
    if not kept:
        print("[完成] 窗口内一行都没变, 不打包。")
        return 0
    ycols = {D(t): (TABLES[t].get("year_col") or "").lower() or None for t in targets}
    create_manifest(STAGING_DIR, kept, incremental=True, lookback_days=trading_days,
                    since=since, year_cols=ycols)
    parts = package_and_split(STAGING_DIR, OUTPUT_DIR, args.max_mb * 1024 * 1024)
    print(f"\n[完成] {len(parts)} 个文件 → {OUTPUT_DIR}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="+", help="只导指定表 (表名, 非数据集名)")
    ap.add_argument("--exclude", nargs="+")
    ap.add_argument("--years", metavar="SPEC", help="只导指定年份, 如 2020-2024 或 1995,2003")
    ap.add_argument("-i", "--incremental", type=int, nargs="?", const=10, metavar="N",
                    help="增量模式: 只导最近 N 个**交易日**内变动过的行 (默认 10)。"
                         "条件落在每张表的更新时间列 (OPDATE), 不是分片列 —— "
                         "所以今天新披露的旧报告期数据也会带出来。"
                         "产出 _incremental/<表>.parquet, 本地 wind_import 按主键 upsert 合并。")
    ap.add_argument("--since", metavar="YYYY-MM-DD",
                    help="直接指定增量窗口起点 (含), 跳过交易日历回推; 与 -i 二选一")
    ap.add_argument("--resume", action="store_true", help="跳过 staging 里已存在的分片")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--arraysize", type=int, default=50000,
                    help="每次网络往返取回的行数 (默认 5 万; oracledb 原生默认才 100)")
    ap.add_argument("--bench-year", nargs="*", metavar="TABLE",
                    help="对比 EXTRACT vs 范围条件取同一年的耗时 (决定全库是几小时还是几天)")
    ap.add_argument("--bench-year-at", type=int, default=2023, help="--bench-year 用哪一年")
    ap.add_argument("--bench", nargs="*", metavar="TABLE",
                    help="测速模式: 在不同 arraysize 下取 20 万行计时, 不落盘")
    ap.add_argument("--scan", action="store_true",
                    help="一次全表扫描内部按年分流。**默认关闭** —— DBA 对全表扫描告警 (2026-09-10)。仅在 probe_index.py 确认该表日期列无索引 (按年分片同样是全表扫描, 且要扫 N 次) 时才值得开。")
    ap.add_argument("--workers", type=int, default=2,
                    help="并发连接数 (默认 2)。Wind 是共享库, 调高前先确认不会挤占他人")
    ap.add_argument("--max-mb", type=int, default=MAX_MB)
    ap.add_argument("--year-end", type=int, default=YEAR_END)
    ap.add_argument("--conn-str")
    ap.add_argument("--config")
    args = ap.parse_args()
    _install_sigint()

    if args.list:
        ny = sum(1 for v in TABLES.values() if v.get("year_col"))
        print(f"\n共 {len(TABLES)} 张表 (分年 {ny} / 整表 {len(TABLES)-ny}):\n")
        for t, v in TABLES.items():
            print(f"  {t:34s} {'按 ' + v['year_col'] + ' 分年' if v.get('year_col') else '整表'}")
        return 0

    targets = list(TABLES)
    if args.only:
        targets = _resolve_tables(args.only, "--only")
    if args.exclude:
        drop = set(_resolve_tables(args.exclude, "--exclude"))
        targets = [t for t in targets if t not in drop]
    if not targets:
        sys.exit("错误: 筛选之后一张表都不剩 —— 不做空跑 (空跑会产出一个空包)")
    only_years = _parse_years(args.years) if args.years else None

    if not args.resume and STAGING_DIR.exists():
        shutil.rmtree(STAGING_DIR)
    STAGING_DIR.mkdir(parents=True, exist_ok=True)

    engine = None
    if not args.dry_run:
        # 每个 worker 一条连接, 池子开满并发数; max_overflow=0 防止意外超发
        engine = create_engine(resolve_conn_str(args.conn_str, args.config),
                               pool_size=args.workers, max_overflow=0)
        _tune_fetch(engine, args.arraysize)
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1 FROM DUAL"))
        except Exception as _e:
            if "DPY-3010" not in str(_e):
                raise
            # 老服务端: thin 模式不支持, 切 thick 重建 engine
            print("[连接] 服务端版本较老, thin 模式不支持 → 切 thick 模式", flush=True)
            oracledb.init_oracle_client()
            engine = create_engine(resolve_conn_str(args.conn_str, args.config),
                                   pool_size=getattr(args, "workers", 1), max_overflow=0)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1 FROM DUAL"))
        print(f"[Oracle] 已连接 (并发 {args.workers} / arraysize {args.arraysize:,})")

    if args.bench is not None:
        tabs = args.bench or ["QT_DailyQuote"]
        run_bench(engine, tabs, [100, 5000, 50000, 200000])
        return 0
    if args.bench_year is not None:
        run_bench_year(engine, args.bench_year or ["QT_DailyQuote"], args.bench_year_at)
        return 0

    incr_days = args.incremental
    if args.since and incr_days is None:
        incr_days = 0                        # --since 单用也算增量模式
    if incr_days is not None and (args.years or args.scan):
        sys.exit("错误: -i/--since 与 --years/--scan 不能同时用 —— "
                 "增量是按更新时间开窗, 与按年份分片是两条互斥的取数路径")

    if incr_days is not None:
        return run_incremental(engine, targets, incr_days, args)

    plan = plan_tasks(engine, targets, STAGING_DIR, args.year_end,
                      only_years, args.dry_run, args.resume, args.workers,
                      scan_split=args.scan)
    print(f"[导出] {len(targets)} 张表 / {len(plan)} 个分片 "
          f"(并发 {args.workers}) → {STAGING_DIR}")

    all_results: list[tuple[str, int]] = []
    t0 = time.time()
    done = 0
    if args.dry_run:
        for t, y in plan:
            r = run_task(None, t, y, STAGING_DIR, True)
            if r:
                all_results.extend(r) if isinstance(r, list) else all_results.append(r)
    else:
        # 线程池而非进程池: pandas.read_sql 等 Oracle 返回、pyarrow 写盘, 两处都放开 GIL,
        # 所以线程能真并行; 进程池还要把 DataFrame 跨进程序列化, 得不偿失。
        #
        # ★ 不用 `with ThreadPoolExecutor(...)`: with 块退出会 shutdown(wait=True),
        #   Ctrl+C 打断 as_completed 后, 它会把池子里剩下的两千多个任务**全部跑完**
        #   才让你退出 —— 看起来就是"Ctrl+C 没反应"。这里手动管生命周期,
        #   中断时 cancel_futures=True 直接丢弃排队中的任务。
        ex = ThreadPoolExecutor(max_workers=args.workers)
        interrupted = False
        try:
            futs = {ex.submit(run_task, engine, t, y, STAGING_DIR): (t, y) for t, y in plan}
            for f in as_completed(futs):
                done += 1
                try:
                    r = f.result()
                except KeyboardInterrupt:
                    r = None
                except Exception as e:  # noqa: BLE001
                    t, y = futs[f]
                    _log(f"  ✗ {t} [{y}] worker 异常: {type(e).__name__}: {e}")
                    r = None
                if r:
                    all_results.extend(r) if isinstance(r, list) else all_results.append(r)
                if done % 50 == 0 or done == len(plan):
                    el = time.time() - t0
                    eta = el / done * (len(plan) - done) if done else 0
                    _log(f"  ── {done}/{len(plan)} 分片, 已用 {el/60:.1f} 分, "
                         f"预计还需 {eta/60:.1f} 分")
                if _STOP.is_set():
                    interrupted = True
                    break
        except KeyboardInterrupt:
            interrupted = True
            _STOP.set()
        finally:
            # cancel_futures 丢弃**还没开始**的任务; 已在跑的那几个 (最多 workers 个)
            # 会在下一个 chunk 边界看到 _STOP 自己退出。
            ex.shutdown(wait=True, cancel_futures=True)
        if interrupted:
            write_failure_log(STAGING_DIR)
            done_tables = len(list(STAGING_DIR.glob(f"*/{SCAN_DONE}")))
            print(f"\n[已中断] 本轮完成 {len(all_results)} 个分片 / {done_tables} 张表导完。"
                  f"\n          staging 保留在 {STAGING_DIR}, 下次加 --resume 接着跑 —— "
                  f"**按分片**跳过已导好的, 只重跑没写完的那一片;"
                  f"\n          起点探测结果也一并复用 ({PROBE_CACHE}), 不再重扫一遍全表。"
                  f"\n          **不打包** —— 半成品打出来的 tar.gz 装到本地会被当成完整包。")
            return 130

    write_failure_log(STAGING_DIR)
    if args.dry_run:
        print(f"\n[DRY-RUN] 将产出 {len(all_results)} 个文件")
        return 0

    real = list(all_results)
    total = list(all_results)
    if args.resume:
        # plan_tasks 把已存在的分片剔出了任务列表, manifest 仍要包含它们, 否则
        # total_rows 只反映本轮新导的量, 本地 import 会误判包不完整
        for f in sorted(STAGING_DIR.rglob("*.parquet")):
            rel = str(f.relative_to(STAGING_DIR))
            if rel not in {r for r, _ in all_results}:
                total.append((rel, _rows_of(f)))
    print(f"\n[小计] {len(total)} 个文件 / {sum(n for _, n in total):,} 行 "
          f"(本轮新导 {len(real)} 个 / {sum(n for _, n in real):,} 行), "
          f"耗时 {(time.time()-t0)/60:.1f} 分")
    create_manifest(STAGING_DIR, total)
    parts = package_and_split(STAGING_DIR, OUTPUT_DIR, args.max_mb * 1024 * 1024)
    print(f"\n[完成] {len(parts)} 个文件 → {OUTPUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
