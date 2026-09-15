#!/usr/bin/env python3
"""聚源数据库导出 — 按数据字典**原表原样**搬运 (自包含单文件, 在聚源 Oracle 环境执行)。

工作流 (用户 2026-09-09 定义):
    需要什么数据 → 到数据字典找它在哪张表 → 学表结构 →
    在这里登记这张表 → **不加任何限制**把整张表搬下来 → 落地本机

所以这个脚本只做一件事: `SELECT * FROM <表>`。没有 JOIN、没有 CASE 映射、
没有 UNION 合并、没有列裁剪 —— 那些都是上一代 export 的东西, 已全部删除。

为什么推翻上一代 (2026-09-09 对账实测):
  上一代导出的是 JOIN 后的业务宽表, 结果拿库快照一比:
    · 25 张表**行数多于库**, 最高 67 倍 (LC_MainOperIncome) —— JOIN SecuMain 炸开的:
      一个 CompanyCode 对应多个证券 (A/B/H 股), 一行变多行
    · 933 个字段当初没 SELECT, 缺列涉及 89 张表
    · 想从宽表反解回原表, 试过按 ID 去重 (只有 5 张表可救, 其余根本没导 ID 列)
      和全列去重 (LC_ExgIndustry 差 43%) —— 列不全就无法确定行身份, 必然有损
  结论: 只有原样搬运才能保证可还原。**这是本脚本存在的全部理由。**

用法:
    python3 gild_export.py --list
    python3 gild_export.py                      # 全部 131 张表
    python3 gild_export.py --only SecuMain LC_Dividend
    python3 gild_export.py --years 2020-2024    # 只补某几年 (分年表)
    python3 gild_export.py --resume             # 断点续跑, 跳过已导出的文件

依赖 (仅远端): pip install oracledb sqlalchemy pandas pyarrow
凭据: 与 snapshot_gild_db.py 共用 gild_export_config.json / GILD_ORACLE_* 环境变量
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
from datetime import datetime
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
OUTPUT_DIR = Path("./gild_packages")
STAGING_DIR = Path("./gild_staging")
MAX_MB = 48
TABLE_SCHEMA = ""          # 聚源表在独立 schema 下时设为 "JYDB."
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
            print("\n[中断] 再次收到 Ctrl+C, 强制退出 (可能留下半成品分片, "
                  "但没有完成标记, --resume 会自动重导那张表)", flush=True)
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


CONFIG_FILE_NAME = "gild_export_config.json"   # 与本脚本同目录 / CWD, 模板见 .example
CONFIG_PATH_ENV = "GILD_EXPORT_CONFIG"         # 显式指定配置文件路径
DEFAULT_ORACLE_PORT = 1521

_CONN_HINT = f"""聚源 Oracle 连接凭据未配置。任选一种 (优先级从高到低):

  1) 命令行直接给完整连接串:
       python3 gild_export.py --conn-str 'oracle+oracledb://<user>:<pwd>@(DESCRIPTION=...)' ...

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
       export GILD_ORACLE_USER=<用户名>
       export GILD_ORACLE_PASSWORD=<密码>
       export GILD_ORACLE_HOST=<主机 IP>
       export GILD_ORACLE_SERVICE_NAME=<服务名>
       export GILD_ORACLE_PORT={DEFAULT_ORACLE_PORT}          # 可选
       # 或整串: export GILD_ORACLE_CONN_STR='oracle+oracledb://...'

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
        "conn_str": "GILD_ORACLE_CONN_STR",
        "user": "GILD_ORACLE_USER",
        "password": "GILD_ORACLE_PASSWORD",
        "host": "GILD_ORACLE_HOST",
        "port": "GILD_ORACLE_PORT",
        "service_name": "GILD_ORACLE_SERVICE_NAME",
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
# 行数/列数注释来自 2026-09-09 的库快照, 仅供估算, 不参与逻辑。
#
# ★ 新增表的做法: 到 dd.gildata.com 查到表名 → 在这里加一行 → 跑 --only <表名>。
#   不需要写 SQL, 不需要考虑 JOIN, 不需要挑列。
TABLES = {
    "Bond_BondIndexQuote": {"year_col": 'TRADINGDAY', "chunksize": 300000},     #   10,650,189 行 ×  14 列
    "Bond_CBYieldCurve": {"year_col": 'ENDDATE', "chunksize": 300000},          #  125,746,431 行 ×  14 列
    "Bond_ChinaBondIndexQuote": {"year_col": 'TRADINGDAY', "chunksize": 150000},  #    3,188,302 行 ×  30 列
    "Bond_Code": {"year_col": None, "chunksize": 150000},                       #      589,722 行 ×  31 列
    "Bond_ConBDBasicInfo": {"year_col": None, "chunksize": 80000},              #        1,673 行 ×  80 列
    "Bond_ConBDExchangeQuote": {"year_col": 'TRADINGDAY', "chunksize": 150000},  #      846,918 行 ×  44 列
    "Bond_Deriv": {"year_col": 'TRADINGDAY', "chunksize": 150000},              #  143,916,219 行 ×  65 列
    "Bond_ExchangeQuote": {"year_col": 'TRADINGDAY', "chunksize": 150000},      #    1,545,292 行 ×  50 列
    "Bond_IndexBasicInfo": {"year_col": None, "chunksize": 300000},             #       10,367 行 ×  22 列
    "C_ED_IDXSystemConst": {"year_col": None, "chunksize": 300000},             #       27,438 行 ×  12 列
    "C_ED_IndicatorMain": {"year_col": None, "chunksize": 300000},              #      705,896 行 ×  19 列
    "C_ED_IndicatorTree": {"year_col": None, "chunksize": 300000},              #      762,699 行 ×  13 列
    "C_ED_MacroIndicatorData": {"year_col": 'ENDDATE', "chunksize": 300000},    #   46,115,285 行 ×   8 列
    "C_EX_DataStock": {"year_col": 'ENDDATE', "chunksize": 80000},              #  175,338,229 行 × 116 列
    "C_EX_Stock": {"year_col": 'ENDDATE', "chunksize": 150000},                 #   53,521,036 行 ×  30 列
    "C_EX_TargetPrice": {"year_col": 'ENDDATE', "chunksize": 300000},           #   35,100,083 行 ×  26 列
    "C_RR_ProfitForecast": {"year_col": 'WRITINGDATE', "chunksize": 150000},    #    9,663,660 行 ×  48 列
    "CT_IndustryType": {"year_col": None, "chunksize": 300000},                 #       19,571 行 ×  21 列
    "CT_Product": {"year_col": None, "chunksize": 300000},                      #        5,569 行 ×   7 列
    "CT_SystemConst": {"year_col": None, "chunksize": 300000},                  #      172,840 行 ×  11 列
    "ED_ConsumerPriceIndex": {"year_col": None, "chunksize": 300000},           #        9,727 行 ×  25 列
    "ED_GrossDomesticProduct": {"year_col": None, "chunksize": 150000},         #        3,264 行 ×  52 列
    "ED_ProducerPIForMP": {"year_col": 'ENDDATE', "chunksize": 300000},       # 14 列, 工业品出厂价格指数 (PPI)
    "FIN_TTMDerivative": {"year_col": 'ENDDATE', "chunksize": 50000},           #    1,663,781 行 × 191 列
    "FS_USBalanceSheet": {"year_col": 'ENDDATE', "chunksize": 300000},          #   34,556,012 行 ×  19 列
    "FS_USCashFlowState": {"year_col": 'ENDDATE', "chunksize": 300000},         #   18,380,517 行 ×  19 列
    "FS_USDerivedData": {"year_col": 'ENDDATE', "chunksize": 300000},           #  125,080,601 行 ×  19 列
    "FS_USDIndiForValue": {"year_col": 'TRADINGDAY', "chunksize": 300000},      #  234,321,049 行 ×  11 列
    "FS_USIncomeState": {"year_col": 'ENDDATE', "chunksize": 300000},           #   30,707,831 行 ×  19 列
    "Fut_ContractMain": {"year_col": None, "chunksize": 150000},                #       59,790 行 ×  47 列
    "Fut_DailyQuote": {"year_col": 'ENDDATE', "chunksize": 300000},             #   11,100,568 行 ×  29 列
    "Fut_FuturesContract": {"year_col": None, "chunksize": 150000},             #          662 行 ×  31 列
    "Fut_MemberRankByContract": {"year_col": 'ENDDATE', "chunksize": 300000},   #   61,417,442 行 ×  16 列
    "Fut_TradingQuote": {"year_col": 'TRADINGDAY', "chunksize": 150000},        #      110,448 行 ×  34 列
    "Fut_WRStatByOption": {"year_col": None, "chunksize": 300000},              #      224,012 行 ×  20 列
    "HK_AdjustingFactor": {"year_col": None, "chunksize": 300000},              #       38,717 行 ×   6 列
    "HK_BalanceSheet": {"year_col": 'ENDDATE', "chunksize": 300000},            #    4,682,665 行 ×  22 列
    "HK_CashFlowStatement": {"year_col": 'ENDDATE', "chunksize": 300000},       #    4,186,658 行 ×  22 列
    "HK_Dividend": {"year_col": None, "chunksize": 150000},                     #      105,411 行 ×  65 列
    "HK_ExgIndustry": {"year_col": None, "chunksize": 300000},                  #       66,836 行 ×  10 列
    "HK_FinancialIndex": {"year_col": 'ENDDATE', "chunksize": 150000},          #      151,527 行 ×  51 列
    "HK_IncomeStatement": {"year_col": 'ENDDATE', "chunksize": 300000},         #    3,224,051 行 ×  20 列
    "HK_IndexComponent": {"year_col": None, "chunksize": 300000},               #      171,206 行 ×   8 列
    "HK_IndustryCategory": {"year_col": None, "chunksize": 300000},             #        2,925 行 ×  17 列
    "HK_SecuMain": {"year_col": None, "chunksize": 300000},                     #      536,887 行 ×  23 列
    "HK_StockArchives": {"year_col": None, "chunksize": 300000},                #        4,540 行 ×  26 列
    "Index_CapitalFlow": {"year_col": 'TRADINGDAY', "chunksize": 150000},       #   10,283,318 行 ×  39 列
    "LC_7PercentChange": {"year_col": 'TRADINGDAY', "chunksize": 150000},       #    2,517,169 行 ×  30 列
    "LC_AreaCode": {"year_col": None, "chunksize": 300000},                     #       50,079 行 ×  17 列
    "LC_BalanceSheetPSCN": {"year_col": 'ENDDATE', "chunksize": 300000},        #   14,444,046 行 ×  26 列
    "LC_BlockTrading": {"year_col": 'TRADINGDAY', "chunksize": 300000},         #      682,424 行 ×  21 列
    "LC_Buyback": {"year_col": None, "chunksize": 150000},                      #       16,694 行 ×  41 列
    "LC_BuybackAttach": {"year_col": None, "chunksize": 300000},                #       42,319 行 ×  19 列
    "LC_DIndicesForValuation": {"year_col": 'TRADINGDAY', "chunksize": 150000},  #   28,262,367 行 ×  51 列
    "LC_Dividend": {"year_col": None, "chunksize": 150000},                     #      157,610 行 ×  65 列
    "LC_ExecutivesHoldings": {"year_col": 'ENDDATE', "chunksize": 150000},      #    2,054,349 行 ×  36 列
    "LC_ExgIndChange": {"year_col": None, "chunksize": 300000},                 #       10,309 行 ×  19 列
    "LC_ExgIndustry": {"year_col": None, "chunksize": 300000},                  #      129,156 行 ×  19 列
    "LC_FinancialExpense": {"year_col": 'ENDDATE', "chunksize": 300000},        #      344,600 行 ×  27 列
    "LC_FixedAssetsDepreciation": {"year_col": 'ENDDATE', "chunksize": 150000},  #    1,227,836 行 ×  31 列
    "LC_FreeFloat": {"year_col": None, "chunksize": 300000},                    #      352,546 行 ×  22 列
    "LC_FSDerivedData": {"year_col": 'ENDDATE', "chunksize": 150000},           #    1,688,553 行 ×  54 列
    "LC_FSPerformedLetters": {"year_col": 'ENDDATE', "chunksize": 80000},       #       26,289 行 × 101 列
    "LC_IncomeStatementPSCN": {"year_col": 'ENDDATE', "chunksize": 300000},     #   10,369,462 行 ×  17 列
    "LC_IndexBasicInfo": {"year_col": None, "chunksize": 150000},               #       49,637 行 ×  30 列
    "LC_IndexComponent": {"year_col": 'INDATE', "chunksize": 300000},           #   10,203,727 行 ×   9 列
    "LC_IndexComponentsWeight": {"year_col": 'ENDDATE', "chunksize": 300000},   #  259,421,667 行 ×   8 列
    "LC_IndexDerivative": {"year_col": 'TRADINGDAY', "chunksize": 150000},      #   19,927,552 行 ×  36 列
    "LC_IntangibleAsset": {"year_col": 'INFOPUBLDATE', "chunksize": 300000},    #       63,208 行 ×  12 列
    "LC_IntangibleAssetNew": {"year_col": 'ENDDATE', "chunksize": 300000},      #      898,410 行 ×  26 列
    "LC_IntAssetsDetail": {"year_col": 'ENDDATE', "chunksize": 300000},         #      117,837 行 ×  22 列
    "LC_LeaderPosition": {"year_col": None, "chunksize": 300000},               #      564,152 行 ×  17 列
    "LC_MainOperIncome": {"year_col": 'ENDDATE', "chunksize": 150000},          #    6,008,901 行 ×  33 列
    "LC_MainSHListNew": {"year_col": 'ENDDATE', "chunksize": 150000},           #    6,135,795 行 ×  60 列
    "LC_PerformanceForecast": {"year_col": 'ENDDATE', "chunksize": 300000},     #      239,285 行 ×  29 列
    "LC_RewardStat": {"year_col": None, "chunksize": 300000},                   #       81,556 行 ×  14 列
    "LC_ShareStru": {"year_col": None, "chunksize": 150000},                    #      300,862 行 ×  74 列
    "LC_SHNumber": {"year_col": 'ENDDATE', "chunksize": 150000},                #      519,982 行 ×  64 列
    "LC_SpecialTrade": {"year_col": None, "chunksize": 300000},                 #        4,197 行 ×  11 列
    "LC_STIBAdjustingFactor": {"year_col": 'EXDIVIDATE', "chunksize": 300000},  # 11 列, 科创板复权因子
    "LC_STIBBalanceSheetPS": {"year_col": 'ENDDATE', "chunksize": 300000},      #      845,648 行 ×  25 列
    "LC_STIBDailyQuote": {"year_col": 'TRADINGDAY', "chunksize": 300000},     # 14 列, 科创板日行情
    "LC_STIBDIndiForValue": {"year_col": 'TRADINGDAY', "chunksize": 150000},  # 51 列, 科创板估值分析日指标
    "LC_STIBDividend": {"year_col": 'ENDDATE', "chunksize": 150000},          # 35 列, 科创板分红
    "LC_STIBExgIndustry": {"year_col": 'INFOPUBLDATE', "chunksize": 300000},  # 20 列, 科创板公司行业划分
    "LC_STIBIncomeStatePS": {"year_col": 'ENDDATE', "chunksize": 300000},       #      934,662 行 ×  14 列
    "LC_STIBOpTradInfo": {"year_col": None, "chunksize": 300000},               #        5,762 行 ×  16 列
    "LC_STIBPerformForecast": {"year_col": 'ENDDATE', "chunksize": 300000},   # 20 列, 科创板业绩预告
    "LC_STIBPerformLetters": {"year_col": 'ENDDATE', "chunksize": 80000},     # 97 列, 科创板业绩快报
    "LC_STIBStockArchives": {"year_col": None, "chunksize": 150000},            #        1,011 行 ×  35 列
    "LC_StockArchives": {"year_col": None, "chunksize": 150000},                #       21,357 行 ×  54 列
    "LC_StockHoldingSt": {"year_col": 'ENDDATE', "chunksize": 80000},           #      976,191 行 × 141 列
    "LC_SuppCustDetail": {"year_col": None, "chunksize": 300000},               #      776,964 行 ×  19 列
    "LC_SuspendResumption": {"year_col": None, "chunksize": 300000},            #       99,789 行 ×  16 列
    "MF_AdjustingFactor": {"year_col": None, "chunksize": 300000},              #       61,263 行 ×  10 列
    "MF_AssetAllocation": {"year_col": 'REPORTDATE', "chunksize": 300000},      #    5,399,713 行 ×  14 列
    "MF_BondPortifolioDetail": {"year_col": 'REPORTDATE', "chunksize": 300000},  #    2,020,622 行 ×  14 列
    "MF_Dividend": {"year_col": None, "chunksize": 150000},                     #       57,176 行 ×  38 列
    "MF_FundArchives": {"year_col": None, "chunksize": 150000},                 #       33,507 行 ×  73 列
    "MF_FundFuturesDetail": {"year_col": 'REPORTDATE', "chunksize": 300000},    #       18,842 行 ×  18 列
    "MF_FundManagerNew": {"year_col": None, "chunksize": 300000},               #       87,798 行 ×  16 列
    "MF_InvestAdvisorOutline": {"year_col": None, "chunksize": 300000},         #          287 行 ×  28 列
    "MF_KeyStockPortfolio": {"year_col": 'REPORTDATE', "chunksize": 300000},    #    2,539,358 行 ×  16 列
    "MF_NetValue": {"year_col": 'ENDDATE', "chunksize": 300000},                #   37,371,726 行 ×  16 列
    "MF_SharesChange": {"year_col": 'ENDDATE', "chunksize": 300000},            #    5,040,633 行 ×  23 列
    "MF_StockPortfolioDetail": {"year_col": 'REPORTDATE', "chunksize": 300000},  #   11,171,479 行 ×  15 列
    "MF_TrusteeOutline": {"year_col": None, "chunksize": 300000},               #           95 行 ×  20 列
    "MT_TradingStat": {"year_col": 'TRADINGDAY', "chunksize": 300000},          #        8,859 行 ×  23 列
    "Opt_DailyGreeks": {"year_col": 'TRADINGDATE', "chunksize": 300000},        #   23,598,072 行 ×  14 列
    "Opt_DailyQuote": {"year_col": 'TRADINGDATE', "chunksize": 300000},         #   23,650,178 行 ×  22 列
    "Opt_OptionContract": {"year_col": None, "chunksize": 150000},              #      229,340 行 ×  33 列
    "PIT_BalanceSheet": {"year_col": 'ENDDATE', "chunksize": 50000},            #    1,323,132 行 × 215 列
    "PIT_CashFlowState": {"year_col": 'ENDDATE', "chunksize": 50000},           #    1,233,898 行 × 169 列
    "PIT_CashFlowStateTTM": {"year_col": 'ENDDATE', "chunksize": 80000},        #    1,201,647 行 × 119 列
    "PIT_IncomeState": {"year_col": 'ENDDATE', "chunksize": 80000},             #    1,481,780 行 × 112 列
    "PIT_IncomeStateTTM": {"year_col": 'ENDDATE', "chunksize": 80000},          #    1,291,448 行 × 108 列
    "PIT_QCashFlowState": {"year_col": 'ENDDATE', "chunksize": 80000},          #      973,865 行 × 119 列
    "PIT_QIncomeState": {"year_col": 'ENDDATE', "chunksize": 80000},            #    1,040,339 行 × 110 列
    "QT_DailyQuote": {"year_col": 'TRADINGDAY', "chunksize": 300000},           #   84,382,961 行 ×  13 列
    "QT_HKDailyQuote": {"year_col": 'TRADINGDAY', "chunksize": 150000},         #   57,149,782 行 ×  33 列
    "QT_HKDailyQuoteIndex": {"year_col": 'TRADINGDAY', "chunksize": 300000},    #   17,209,648 行 ×  29 列
    "QT_IndexQuote": {"year_col": 'TRADINGDAY', "chunksize": 300000},           #   25,054,556 行 ×  15 列
    "QT_OSIndexQuote": {"year_col": 'TRADINGDAY', "chunksize": 300000},         #    5,720,262 行 ×  18 列
    "QT_PriceLimit": {"year_col": 'TRADINGDAY', "chunksize": 300000},           #   18,776,998 行 ×  15 列
    "QT_StockAdjustFactor": {"year_col": None, "chunksize": 300000},            #       59,260 行 ×   7 列
    "QT_TradingCapitalFlow": {"year_col": 'TRADINGDATE', "chunksize": 300000},  # 11 列, 股票交易资金流向
    "SecuMain": {"year_col": None, "chunksize": 300000},                        #      775,281 行 ×  20 列
    "US_AdjustedDailyQuote": {"year_col": 'TRADINGDAY', "chunksize": 300000},   #   70,285,694 行 ×  11 列
    "US_CapEvents": {"year_col": None, "chunksize": 150000},                    #        7,932 行 ×  45 列
    "US_CodeRelationship": {"year_col": None, "chunksize": 300000},             #          650 行 ×  19 列
    "US_CompanyChanges": {"year_col": None, "chunksize": 300000},               #       32,736 行 ×  18 列
    "US_DailyQuote": {"year_col": 'TRADINGDAY', "chunksize": 300000},           #   34,372,835 行 ×  18 列
    "US_Dividend": {"year_col": None, "chunksize": 300000},                     #      194,401 行 ×  16 列
    "US_ExgIndustry": {"year_col": None, "chunksize": 300000},                  #      167,246 行 ×  15 列
    "US_IPOIssue": {"year_col": None, "chunksize": 150000},                     #        3,774 行 ×  31 列
    "US_ItemCode": {"year_col": None, "chunksize": 300000},                     #        1,067 行 ×   7 列
    "US_SecuChanges": {"year_col": None, "chunksize": 300000},                  #       16,837 行 ×  18 列
    "US_SecuMain": {"year_col": None, "chunksize": 300000},                     #      116,381 行 ×  18 列
    "US_SecuMarking": {"year_col": None, "chunksize": 300000},                  #       49,229 行 ×  11 列
    "US_ShareStru": {"year_col": 'ENDDATE', "chunksize": 300000},               #    7,106,113 行 ×  11 列
}

# 列名: 数据库里的真身是全大写 (ENDDATE), 聚源数据字典用驼峰 (EndDate)。
# 落地统一用字典驼峰 —— 字典即 schema 文档, 表名列名对得上才能照着官方文档写 SQL。
# 字典没收录的列 (577 个) 保持库里的原样。映射由库快照 × 字典生成, 见 SKILL.md。
COLUMN_RENAME = json.loads(r'''{"Bond_BondIndexQuote":{"INNERCODE":"InnerCode","TRADINGDAY":"TradingDay","PREVCLOSEPRICE":"PrevClosePrice","OPENPRICE":"OpenPrice","HIGHPRICE":"HighPrice","LOWPRICE":"LowPrice","CLOSEPRICE":"ClosePrice","TURNOVERVOLUME":"TurnoverVolume","TURNOVERVALUE":"TurnoverValue","TURNOVERDEALS":"TurnoverDeals","CHANGEPCT":"ChangePCT","UPDATETIME":"UpdateTime"},"Bond_CBYieldCurve":{"ENDDATE":"EndDate","CURVETYPE":"CurveType","CURVECODE":"CurveCode","YIELDTYPE":"YieldType","YIELDTYPECODE":"YieldTypeCode","YEARSTOMATURITY":"YearsToMaturity","YIELD":"Yield","UPDATETIME":"UpdateTime","BASERATE":"BaseRate","YIELDVALUE":"YieldValue"},"Bond_ChinaBondIndexQuote":{"INNERCODE":"InnerCode","INDEXTYPE":"IndexType","TRADINGDAY":"TradingDay","PREVCLOSEPRICE":"PrevClosePrice","CLOSEPRICE":"ClosePrice","DURATION1":"Duration1","DURATION2":"Duration2","CONVEXITY1":"Convexity1","CONVEXITY2":"Convexity2","INTERESTPAYMENTRATE":"InterestPaymentRate","TOTALMARKETVALUE":"TotalMarketValue","CHANGEPCT":"ChangePCT","UPDATETIME":"UpdateTime","DIRTYPRICEINDEX":"DirtyPriceIndex","NETPRICEINDEX":"NetPriceIndex","YTMBYMARKETVALUE":"YTMByMarketValue","AVGBASICPOINTVALUE":"AvgBasicPointValue","PREDIRTYPRICEINDEX":"PreDirtyPriceIndex","PRENETPRICEINDEX":"PreNetPriceIndex","DIRTYPRICEINDEXCHANGEPCT":"DirtyPriceIndexChangePCT","NETPRICEINDEXCHANGEPCT":"NetPriceIndexChangePCT","SPOTSETTVOL":"SpotSettVol","MAINCODE":"MainCode","INDEXPREVCLOSEPRICE":"IndexPrevClosePrice","INDEXCLOSEPRICE":"IndexClosePrice","INDEXCHANGEPCT":"IndexChangePCT"},"Bond_Code":{"MAINCODE":"MainCode","INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","SECUCODE":"SecuCode","SECUABBR":"SecuAbbr","CHISPELLING":"ChiSpelling","CHINAME":"ChiName","CHINAMEABBR":"ChiNameAbbr","ENGNAME":"EngName","ENGNAMEABBR":"EngNameAbbr","CURRENCY":"Currency","SECUMARKET":"SecuMarket","LISTEDDATE":"ListedDate","LISTEDSECTOR":"ListedSector","LISTEDSTATE":"ListedState","DELISTDATE":"DelistDate","ISSUER":"Issuer","ISSUERNATURE":"IssuerNature","BONDNATURE":"BondNature","UPDATETIME":"UpdateTime","INTERESTENDDATE":"InterestEndDate","BONDTYPELEVEL1":"BondTypeLevel1","BONDTYPELEVEL1DESC":"BondTypeLevel1Desc","BONDTYPELEVEL2":"BondTypeLevel2","BONDTYPELEVEL2DESC":"BondTypeLevel2Desc","ISSUEYEAR":"IssueYear","ISSUEPHASE":"IssuePhase","EXTENDEDABBR":"ExtendedAbbr","EXTENDEDSPELLING":"ExtendedSpelling"},"Bond_ConBDBasicInfo":{"INNERCODE":"InnerCode","SECUCODE":"SecuCode","SECUABBR":"SecuAbbr","BONDFORM":"BondForm","CBEMBEDDEDOPTION":"CBEmbeddedOption","INITIALINFOPUBLDATE":"InitialInfoPublDate","GUARANTOR":"Guarantor","CRAS":"CRAs","CREDITRATING":"CreditRating","LEADUNDERWRITER":"LeadUnderwriter","MATURITY":"Maturity","STARTDATE":"StartDate","ENDDATE":"EndDate","PARVALUE":"ParValue","ISSUEVOLUME":"IssueVolume","ACTUALISSUESIZE":"ActualIssueSize","COMPOUNDMETHOD":"CompoundMethod","INTPAYMENTMETHOD":"IntPaymentMethod","COUPONFREQ":"CouponFreq","COUPONRATE":"CouponRate","INCRSCOUPONMARGIN":"IncrsCouponMargin","FRNMARGIN":"FRNMargin","FRNREFRATETEXT":"FRNRefRateText","MINANNUALRATE":"MinAnnualRate","INTPAYMENTDESCRIPTION":"IntPaymentDescription","LISTEDDATE":"ListedDate","LISTEDENDDATE":"ListedEndDate","TRADEENDDATE":"TradeEndDate","LASTTRADINGDATE":"LastTradingDate","DELISTDATE":"DelistDate","CONVSTKABBRNAME":"ConvStkAbbrName","CONVCODE":"ConvCode","CONVTERMSTARTDATE":"ConvTermStartDate","CONVTERMENDDATE":"ConvTermEndDate","STOPCONVDATE":"StopConvDate","CALLPROTECTION":"CallProtection","UPDATETIME":"UpdateTime","MULTIGUARANTOR":"MultiGuarantor","SPONSOR":"Sponsor","INTERESTITEM":"InterestItem","INTERESTFORMULA":"InterestFormula","RATEIFFLOAT":"RateIfFloat","RATEADJUSTMODE":"RateAdjustMode","REDEEMOFINTEREST":"RedeemOfInterest","CALLPRICEEND":"CallPriceEnd","PRIMALGUARRATIO":"PrimalGuarRatio","COMPRATE":"CompRate","BONDOTHERSTATE":"BondOtherState","REDEMPTIONMETHOD":"RedemptionMethod","INSERTTIME":"InsertTime","EARLYMATURITYDATE":"EarlyMaturityDate","OPMATURITY":"OPMaturity","IFGUARANTEEDSETTLE":"IfGuaranteedSettle","LASTCONVDATE":"LastConvDate","INITIALCONVPRICE":"InitialConvPrice","STOCKINNERCODE":"StockInnerCode","LATESTSTATUS":"LatestStatus","COMPANYCODE":"CompanyCode","ISSUER":"Issuer","INDUSTRYCODE":"IndustryCode","ISSUERFIRSTAREA":"IssuerFirstArea","ISSUERFIRSTAREACODE":"IssuerFirstAreaCode","ISSUERSECONDAREA":"IssuerSecondArea","ISSUERSECONDAREACODE":"IssuerSecondAreaCode","GUARANTEEMETHOD":"GuaranteeMethod","COUNGUARANTOR":"CounGuarantor","CRACODE":"CRACode","CREDITRATINGCODE":"CreditRatingCode","FIRSTDATEOFDELIPERIOD":"FirstDateOfDeliPeriod","ENDDATEOFDELIPERIOD":"EndDateOfDeliPeriod","MATURITYMODE":"MaturityMode","PREFALTSIZERATIO":"PrefAltSizeRatio","LATESTCOUPONRATE":"LatestCouponRate","LISTEDMARKET":"ListedMarket","TRADETYPE":"TradeType","PRICINGMETHOD":"PricingMethod","LATESTCONVPRICE":"LatestConvPrice","IFISSUEDUNSPEC":"IfIssuedUnspec"},"Bond_ConBDExchangeQuote":{"INNERCODE":"InnerCode","TRADINGDAY":"TradingDay","BONDNATURE":"BondNature","MATURITY":"Maturity","PREVCLOSEPRICE":"PrevClosePrice","OPENPRICE":"OpenPrice","HIGHPRICE":"HighPrice","LOWPRICE":"LowPrice","CLOSEPRICE":"ClosePrice","CHANGEPCT":"ChangePCT","TURNOVERRATE":"TurnoverRate","TURNOVERVOLUME":"TurnoverVolume","TURNOVERVALUE":"TurnoverValue","TURNOVERDEALS":"TurnoverDeals","NEWCONVETPRICE":"NewConvetPrice","STOCKPRICE":"StockPrice","CBCONVERTVALUE":"CBConvertValue","CONVERTPREMIUMRATE":"ConvertPremiumRate","CONVERTPARPRICE":"ConvertParPrice","YRMAT":"YrMat","UPDATETIME":"UpdateTime","DURATION_OP":"Duration_OP","MODIFIEDDURATION_OP":"ModifiedDuration_OP","CONVEXITY_OP":"Convexity_OP","DURATION_HI":"Duration_HI","MODIFIEDDURATION_HI":"ModifiedDuration_HI","CONVEXITY_HI":"Convexity_HI","DURATION_LO":"Duration_LO","MODIFIEDDURATION_LO":"ModifiedDuration_LO","CONVEXITY_LO":"Convexity_LO","DURATION_CL":"Duration_CL","MODIFIEDDURATION_CL":"ModifiedDuration_CL","CONVEXITY_CL":"Convexity_CL","DURATION_AVG":"Duration_AVG","MODIFIEDDURATION_AVG":"ModifiedDuration_AVG","CONVEXITY_AVG":"Convexity_AVG","ACCRUEDINTEREST":"AccruedInterest"},"Bond_Deriv":{"INNERCODE":"InnerCode","TRADINGDAY":"TradingDay","SECUMARKET":"SecuMarket","ACCRUEDDAYS":"AccruedDays","YEARSTOMATURITY":"YearsToMaturity","CLOSEDIRTYPRICE":"CloseDirtyPrice","DURATION_CL":"Duration_CL","MODIFIEDDURATION_CL":"ModifiedDuration_CL","CONVEXITY_CL":"Convexity_CL","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","BASISPOINTVALUE_WAP":"BasisPointValue_WAP","POINTSPREADYIELD_WAP":"PointSpreadYield_WAP","ACCRUEDINTEREST":"AccruedInterest","SPREADCONVEXITY_WAP":"SpreadConvexity_WAP","IRCONVEXITY_WAP":"IRConvexity_WAP","SPREADDURATION_WAP":"SpreadDuration_WAP","IRDURATION_WAP":"IRDuration_WAP","CONVEXITY_WAP":"Convexity_WAP","MODIFIEDDURATION_WAP":"ModifiedDuration_WAP","DURATION_WAP":"Duration_WAP","WEIGHTEDDIRTYPRICE":"WeightedDirtyPrice","BASISPOINTVALUE_LO":"BasisPointValue_LO","POINTSPREADYIELD_LO":"PointSpreadYield_LO","SPREADCONVEXITY_LO":"SpreadConvexity_LO","IRCONVEXITY_LO":"IRConvexity_LO","SPREADDURATION_LO":"SpreadDuration_LO","IRDURATION_LO":"IRDuration_LO","CONVEXITY_LO":"Convexity_LO","MODIFIEDDURATION_LO":"ModifiedDuration_LO","DURATION_LO":"Duration_LO","LOWDIRTYPRICE":"LowDirtyPrice","BASISPOINTVALUE_HI":"BasisPointValue_HI","POINTSPREADYIELD_HI":"PointSpreadYield_HI","SPREADCONVEXITY_HI":"SpreadConvexity_HI","IRCONVEXITY_HI":"IRConvexity_HI","SPREADDURATION_HI":"SpreadDuration_HI","IRDURATION_HI":"IRDuration_HI","CONVEXITY_HI":"Convexity_HI","MODIFIEDDURATION_HI":"ModifiedDuration_HI","DURATION_HI":"Duration_HI","IRDURATION_CL":"IRDuration_CL","HIGHDIRTYPRICE":"HighDirtyPrice","SPREADDURATION_CL":"SpreadDuration_CL","BASISPOINTVALUE_OP":"BasisPointValue_OP","POINTSPREADYIELD_OP":"PointSpreadYield_OP","SPREADCONVEXITY_OP":"SpreadConvexity_OP","IRCONVEXITY_CL":"IRConvexity_CL","IRCONVEXITY_OP":"IRConvexity_OP","SPREADCONVEXITY_CL":"SpreadConvexity_CL","SPREADDURATION_OP":"SpreadDuration_OP","POINTSPREADYIELD_CL":"PointSpreadYield_CL","IRDURATION_OP":"IRDuration_OP","BASISPOINTVALUE_CL":"BasisPointValue_CL","CONVEXITY_OP":"Convexity_OP","MODIFIEDDURATION_OP":"ModifiedDuration_OP","DURATION_OP":"Duration_OP","OPENDIRTYPRICE":"OpenDirtyPrice"},"Bond_ExchangeQuote":{"INNERCODE":"InnerCode","TRADINGDAY":"TradingDay","ACCRUEDINTEREST":"AccruedInterest","PREVCLOSENETPRICE":"PrevCloseNetPrice","OPENNETPRICE":"OpenNetPrice","HIGHNETPRICE":"HighNetPrice","LOWNETPRICE":"LowNetPrice","CLOSENETPRICE":"CloseNetPrice","AVGNETPRICE":"AvgNetPrice","CHANGEPCT":"ChangePCT","NPVIBRATIONRANGE":"NPVibrationRange","PREVCLOSEDIRTYPRICE":"PrevCloseDirtyPrice","OPENDIRTYPRICE":"OpenDirtyPrice","HIGHDIRTYPRICE":"HighDirtyPrice","LOWDIRTYPRICE":"LowDirtyPrice","CLOSEDIRTYPRICE":"CloseDirtyPrice","AVGDIRTYPRICE":"AvgDirtyPrice","CHANGEPCTDT":"ChangePCTDt","DPVIBRATIONRANGE":"DPVibrationRange","TURNOVERRATE":"TurnoverRate","TURNOVERVOLUME":"TurnoverVolume","TURNOVERVALUE":"TurnoverValue","TURNOVERDEALS":"TurnoverDeals","YRMAT":"YrMat","DURATION_OP":"Duration_OP","MODIFIEDDURATION_OP":"ModifiedDuration_OP","CONVEXITY_OP":"Convexity_OP","DURATION_HI":"Duration_HI","MODIFIEDDURATION_HI":"ModifiedDuration_HI","CONVEXITY_HI":"Convexity_HI","DURATION_LO":"Duration_LO","MODIFIEDDURATION_LO":"ModifiedDuration_LO","CONVEXITY_LO":"Convexity_LO","DURATION_CL":"Duration_CL","MODIFIEDDURATION_CL":"ModifiedDuration_CL","CONVEXITY_CL":"Convexity_CL","DURATION_AVG":"Duration_AVG","MODIFIEDDURATION_AVG":"ModifiedDuration_AVG","CONVEXITY_AVG":"Convexity_AVG","UPDATETIME":"UpdateTime"},"Bond_IndexBasicInfo":{"INDEXCODE":"IndexCode","INDEXTYPE":"IndexType","SECUCODE":"SecuCode","SECUABBR":"SecuAbbr","CHINAME":"ChiName","SECUMARKET":"SecuMarket","COMPONENTTYPE":"ComponentType","PUBORGCODE":"PubOrgCode","PUBORGNAME":"PubOrgName","CREATINDEXORGCODE":"CreatIndexOrgCode","CREATINDEXORGNAME":"CreatIndexOrgName","PUBDATE":"PubDate","BASEDATE":"BaseDate","BASEPOINT":"BasePoint","WAMETHOD":"WAMethod","COMPONENTSUM":"ComponentSum","COMPONENTADPERIOD":"ComponentAdPeriod","INDEXREMARK":"IndexRemark","ENDDATE":"EndDate","UPDATETIME":"UpdateTime"},"CT_IndustryType":{"STANDARD":"Standard","INDUSTRYNUM":"IndustryNum","CLASSIFICATION":"Classification","INDUSTRYCODE":"IndustryCode","INDUSTRYNAME":"IndustryName","SECTORCODE":"SectorCode","UPDATETIME":"UpdateTime","FIRSTINDUSTRYCODE":"FirstIndustryCode","FIRSTINDUSTRYNAME":"FirstIndustryName","SECONDINDUSTRYCODE":"SecondIndustryCode","SECONDINDUSTRYNAME":"SecondIndustryName","THIRDINDUSTRYCODE":"ThirdIndustryCode","THIRDINDUSTRYNAME":"ThirdIndustryName","FOURTHINDUSTRYCODE":"FourthIndustryCode","FOURTHINDUSTRYNAME":"FourthIndustryName","INDUSTRYNAMEE":"IndustryNameE","EFFECTIVEDATE":"EffectiveDate","CANCELDATE":"CancelDate","IFEFFECTED":"IfEffected"},"CT_Product":{"PRODUCTCATEGORY":"ProductCategory","PRODUCTNAME":"ProductName","PRODUCTCODE":"ProductCode","INDUSTRYCODE":"IndustryCode"},"C_ED_IDXSystemConst":{"UPDATETIME":"UpdateTime"},"C_ED_IndicatorMain":{"INDICATORCODE":"IndicatorCode","INDICATORNAME":"IndicatorName","INFOSOURCECODE":"InfoSourceCode","INFOSOURCE":"InfoSource","POWERNUMBER":"PowerNumber","INDIDIMENSION":"IndiDimension","INDICATEGORY":"IndiCategory","INDISTATE":"IndiState","BEGINDATE":"BeginDate","ENDDATE":"EndDate","UNITCODE":"UnitCode","UNITCODEREPORT":"UnitCodeReport","DISCLOSUREFREQUENCY":"DisclosureFrequency","INDIREMARK":"IndiRemark","UPDATETIME":"UpdateTime","DATATABLE":"DataTable","INSERTTIME":"InsertTime"},"C_ED_IndicatorTree":{"NODECODE":"NodeCode","NODENAME":"NodeName","NODEABBR":"NodeAbbr","CHISPELLING":"ChiSpelling","PARENTNODE":"ParentNode","BROTHERNO":"BrotherNo","LEVELNUMBER":"LevelNumber","NOTECATEGORY":"NoteCategory","NODESTATE":"NodeState","UPDATETIME":"UpdateTime","VERSIONCODE":"VersionCode"},"C_ED_MacroIndicatorData":{"INDICATORCODE":"IndicatorCode","INFOPUBLDATE":"InfoPublDate","ENDDATE":"EndDate","DATAVALUE":"DataValue","POWERNUMBER":"PowerNumber","UPDATETIME":"UpdateTime"},"C_EX_DataStock":{"ENDDATE":"EndDate","INNERCODE":"InnerCode","STATISPERIOD":"StatisPeriod","STATISTYPE":"StatisType","CALDATE":"CalDate","FORECASTYEAR":"ForecastYear","SECUCODE":"SecuCode","SECUABBR":"SecuAbbr","EPSMIN":"EPSMin","EPSMAX":"EPSMax","EPSAVG":"EPSAvg","EPSMED":"EPSMed","BPSMIN":"BPSMin","BPSMAX":"BPSMax","BPSAVG":"BPSAvg","BPSMED":"BPSMed","OCFPSMIN":"OCFPSMin","OCFPSMAX":"OCFPSMax","OCFPSAVG":"OCFPSAvg","OCFPSMED":"OCFPSMed","DPSMIN":"DPSMin","DPSMAX":"DPSMax","DPSAVG":"DPSAvg","DPSMED":"DPSMed","OPINCOMEMIN":"OpIncomeMin","OPINCOMEMAX":"OpIncomeMax","OPINCOMEAVG":"OpIncomeAvg","OPINCOMEMED":"OpIncomeMed","OPINCOMESD":"OpIncomeSD","OPCOSTMIN":"OpCostMin","OPCOSTMAX":"OpCostMax","OPCOSTAVG":"OpCostAvg","OPCOSTMED":"OpCostMed","OPCOSTSD":"OpCostSD","OPPROFITMIN":"OpProfitMin","OPPROFITMAX":"OpProfitMax","OPPROFITAVG":"OpProfitAvg","OPPROFITMED":"OpProfitMed","OPPROFITSD":"OpProfitSD","TOTALPROFITMIN":"TotalProfitMin","TOTALPROFITMAX":"TotalProfitMax","TOTALPROFITAVG":"TotalProfitAvg","TOTALPROFITMED":"TotalProfitMed","TOTALPROFITSD":"TotalProfitSD","NETPROFITMIN":"NetProfitMin","NETPROFITMAX":"NetProfitMax","NETPROFITAVG":"NetProfitAvg","NETPROFITMED":"NetProfitMed","NETPROFITSD":"NetProfitSD","EBITMIN":"EBITMin","EBITMAX":"EBITMax","EBITAVG":"EBITAvg","EBITMED":"EBITMed","EBITDAMIN":"EBITDAMin","EBITDAMAX":"EBITDAMax","EBITDAAVG":"EBITDAAvg","EBITDAMED":"EBITDAMed","ROEMIN":"ROEMin","ROEMAX":"ROEMax","ROEAVG":"ROEAvg","ROEMED":"ROEMed","ROAMIN":"ROAMin","ROAMAX":"ROAMax","ROAAVG":"ROAAvg","ROAMED":"ROAMed","ROICMIN":"ROICMin","ROICMAX":"ROICMax","ROICAVG":"ROICAvg","ROICMED":"ROICMed","PEMIN":"PEMin","PEMAX":"PEMax","PEAVG":"PEAvg","PEMED":"PEMed","PBMIN":"PBMin","PBMAX":"PBMax","PBAVG":"PBAvg","PBMED":"PBMed","PSMIN":"PSMin","PSMAX":"PSMax","PSAVG":"PSAvg","PSMED":"PSMed","EVMIN":"EVMin","EVMAX":"EVMax","EVAVG":"EVAvg","EVMED":"EVMed","UPDATETIME":"UpdateTime","PNETPROFITMIN":"PNetProfitMin","PNETPROFITMAX":"PNetProfitMax","PNETPROFITAVG":"PNetProfitAvg","PNETPROFITMED":"PNetProfitMed","PNETPROFITSD":"PNetProfitSD","GROSSPROFITRATEMIN":"GrossProfitRateMin","GROSSPROFITRATEMAX":"GrossProfitRateMax","GROSSPROFITRATEAVG":"GrossProfitRateAvg","GROSSPROFITRATEMED":"GrossProfitRateMed","GROSSPROFITRATESD":"GrossProfitRateSD","DIVIDENRATIOMIN":"DividenRatioMin","DIVIDENRATIOMAX":"DividenRatioMax","DIVIDENRATIOAVG":"DividenRatioAvg","DIVIDENRATIOMED":"DividenRatioMed","DIVIDENRATIOSD":"DividenRatioSD"},"C_EX_Stock":{"ENDDATE":"EndDate","INNERCODE":"InnerCode","STATISPERIOD":"StatisPeriod","STATISTYPE":"StatisType","SECUCODE":"SecuCode","SECUABBR":"SecuAbbr","BUYNUM":"BuyNum","ADDNUM":"AddNum","NEUTRALNUM":"NeutralNum","REDUCENUM":"ReduceNum","SELLNUM":"SellNum","STANDARDSCORE":"StandardScore","RATINGNUM":"RatingNum","ORGBUY":"OrgBuy","ORGADD":"OrgAdd","ORGNEUTRAL":"OrgNeutral","ORGREDUCE":"OrgReduce","ORGSELL":"OrgSell","RATINGORGNUM":"RatingOrgNum","RATINGRENUM":"RatingReNum","RATINGADD":"RatingAdd","RATINGRETAIN":"RatingRetain","RATINGREDUCE":"RatingReduce","RATINGFIRST":"RatingFirst","LATESTRATINGDATE":"LatestRatingDate","CALDATE":"CalDate","UPDATETIME":"UpdateTime","INSERTTIME":"InsertTime"},"C_EX_TargetPrice":{"ENDDATE":"EndDate","INNERCODE":"InnerCode","STATISPERIOD":"StatisPeriod","STATISTYPE":"StatisType","SECUCODE":"SecuCode","SECUABBR":"SecuAbbr","TARGETPRICEAVG":"TargetPriceAvg","TARGETPRICEMAX":"TargetPriceMax","TARGETPRICEMIN":"TargetPriceMin","TARGETPRICEMEDIAN":"TargetPriceMedian","TARGETPRICESD":"TargetPriceSD","NTARGETPRICE":"NTargetPrice","NORGTARGETPRICE":"NOrgTargetPrice","NRESEARCHER":"NResearcher","REMOVETHEMAXANDMIN":"RemovetheMaxandMin","CALDATE":"CalDate","UPDATETIME":"UpdateTime","EXTARPRIAVG":"ExTarPriAvg","EXTARPRIMAX":"ExTarPriMax","EXTARPRIMIN":"ExTarPriMin","EXTARPRIMEDIAN":"ExTarPriMedian","EXTARPRISD":"ExTarPriSD","EXREMAXANDMIN":"ExReMaxandMin","INSERTTIME":"InsertTime"},"C_RR_ProfitForecast":{"INNERCODE":"InnerCode","SECUCODE":"SecuCode","SECUABBR":"SecuAbbr","FORECASTYEAR":"ForecastYear","TITLE":"Title","ORGCODE":"OrgCode","ORGNAMEABBR":"OrgNameAbbr","ORGNAME":"OrgName","WRITINGDATE":"WritingDate","IFFORECAST":"IfForecast","CURRENCYUNIT":"CurrencyUnit","OPINCOME":"OpIncome","OPCOST":"OpCost","OPPROFIT":"OpProfit","TOTALPROFIT":"TotalProfit","NETPROFIT":"NetProfit","PNETPROFIT":"PNetProfit","YOYOPINCOME":"YOYOpIncome","REMARKS":"Remarks","DIVIDENDRATIO":"DividendRatio","GROSSINCOMERATIO":"GrossIncomeRatio","IFCOMPUTE":"IfCompute","UPDATETIME":"UpdateTime","RELEASETIME":"ReleaseTime","EPSENDOFTERM":"EPSEndOfTerm","EPSBASIC":"EPSBasic","EPSDILUTED":"EPSDiluted","FORECASTSHARES":"ForecastShares","OPERATINGTAXSURCHARGES":"OperatingTaxSurcharges","OPCOSTANDSURCHARGES":"OpCostAndSurcharges","MAINOPERAPROFITRATIO":"MainOperaProfitRatio"},"ED_ConsumerPriceIndex":{"ENDDATE":"EndDate","SOURCES":"Sources","REPORTPERIOD":"ReportPeriod","REPORTAREA":"ReportArea","PROVINCE":"Province","CPIFOOD":"CPIFood","CPIGRAIN":"CPIGrain","CPIMEATPOULTRY":"CPIMeatPoultry","CPIEGG":"CPIEgg","CPIFISHANDSEAFOOD":"CPIFishandSeaFood","CPIVEGETABLE":"CPIVegetable","CPIFRUITS":"CPIFruits","CPIEATOUT":"CPIEatOut","CPITOBACCO":"CPITobacco","CPICLOTH":"CPICloth","CPIFAMILYEQUIPMENTSERVICE":"CPIFamilyEquipmentService","CPIMEDICARE":"CPIMedicare","CPITRAFFICCOMMUNICATION":"CPITrafficCommunication","CPIENTERTAINMENTSERVICE":"CPIEntertainmentService","CPIHOUSING":"CPIHousing","INFOPUBLDATE":"InfoPublDate"},"ED_GrossDomesticProduct":{"ENDDATE":"EndDate","INFOSOURCES":"InfoSources","ADJUSTMARK":"AdjustMark","REPORTPERIOD":"ReportPeriod","REPORTAREA":"ReportArea","PROVINCE":"Province","PRIMARYINDUSTRYGDP":"PrimaryIndustryGDP","SECONDINDUSTRYGDP":"SecondIndustryGDP","INDUSTRYGDP":"IndustryGDP","CONSTRUCTIONGDP":"ConstructionGDP","THIRDINDUSTRYGDP":"ThirdIndustryGDP","FARMINGSERVICE":"FarmingService","GEOEXPLWATERCONSERVANCY":"GeoExplWaterConservancy","TRAFFICSTORAGETELECOM":"TrafficStorageTelecom","WRTRADEFOODBEVERAGE":"WRTradeFoodBeverage","FINANCEINSURANCE":"FinanceInsurance","REALESTATE":"RealEstate","SOCIALSERVICE":"SocialService","HEALTHSPORTSSOCIALWELFARE":"HealthSportsSocialWelfare","EDUARTSRADIOMOVIESTV":"EduArtsRadioMoviesTV","SCIRESEARCHTECHSERVICE":"SciResearchTechService","STATEPARTYORGSOCIALGROUP":"StatePartyOrgSocialGroup","OTHERSECTORS":"OtherSectors","GDPPERCAPITA":"GDPPerCapita","GDPGROWTHYOY":"GDPGrowthYOY","GYOYOFPRIMARYINDUSTRYGDP":"GYOYofPrimaryIndustryGDP","GYOYOFSECONDINDUSTRYGDP":"GYOYofSecondIndustryGDP","GYOYOFTERTIARYGDP":"GYOYofTertiaryGDP","INCOMEMETHODGDP":"IncomeMethodGDP","LABORCOMPENSATION":"LaborCompensation","FIXEDASSETDEPRECIATION":"FixedAssetDepreciation","PRODUCTIONTAXNET":"ProductionTaxNet","OPERATINGBALANCE":"OperatingBalance","EXPENDITUREMETHODGDP":"ExpenditureMethodGDP","FINALCONSUMPTIONABSVALUE":"FinalConsumptionABSValue","RESIDENTCONSUMPTION":"ResidentConsumption","RURALRESIDENTCONSUMPTION":"RuralResidentConsumption","URBANRESIDENTCONSUMPTION":"UrbanResidentConsumption","GOVERNMENTALCONSUMPTION":"GovernmentalConsumption","GROSSCAPITALFORMEDABSVALUE":"GrossCapitalFormedABSValue","GROSSFIXEDCAPITALFORMATION":"GrossFixedCapitalFormation","INVENTORYINCREASEMENT":"InventoryIncreasement","GOODSSERVICESNETEXPORT":"GoodsServicesNetExport","CAPITALFORMATIONRATEINVEST":"CapitalFormationRateInvest","FINALCONSUMPTIONRATE":"FinalConsumptionRate","REMARKS":"Remarks","INFOPUBLDATE":"InfoPublDate"},"FIN_TTMDerivative":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ENDDATE":"EndDate","MARK":"Mark","TOTALOPERATINGREVENUE":"TotalOperatingRevenue","OPERATINGREVENUE":"OperatingRevenue","OPERATINGCOST":"OperatingCost","OPERATINGPAYOUT":"OperatingPayout","TOTALOPERATINGCOST":"TotalOperatingCost","GROSSPROFIT":"GrossProfit","OPERATINGEXPENSE":"OperatingExpense","ADMINISTRATIONEXPENSE":"AdministrationExpense","FINANCIALEXPENSE":"FinancialExpense","RANDD":"RAndD","PERIODEXPENSE":"PeriodExpense","TOTALCOSTEXPENSE":"TotalCostExpense","OPERATINGTAXSURCHARGES":"OperatingTaxSurcharges","INVESTINCOME":"InvestIncome","INVESTINCOMEASSOCIATES":"InvestIncomeAssociates","FAIRVALUECHANGEINCOME":"FairValueChangeIncome","ASSETIMPAIRMENTLOSS":"AssetImpairmentLoss","OPERATINGPROFIT":"OperatingProfit","NONOPERATINGINCOME":"NonoperatingIncome","TOTALPROFIT":"TotalProfit","INCOMETAXCOST":"IncomeTaxCost","NETPROFIT":"NetProfit","NPPARENTCOMPANYOWNERS":"NPParentCompanyOwners","NPCPARENTCOMPANYOWNERS":"NPCParentCompanyOwners","MINORITYPROFIT":"MinorityProfit","NONRECURRINGPROFITLOSS":"NonRecurringProfitLoss","NETPROFITCUT":"NetProfitCut","NETINCOMEFROMOPERATING":"NetIncomeFromOperating","NETINCFROMVALUECHANGE":"NetIncFromValueChange","NETINTERESTEXPENSE":"NetInterestExpense","EBIT_POSITIVE":"EBIT_Positive","EBITDA_POSITIVE":"EBITDA_Positive","PREFINEXPOP":"PreFinExpOP","NONOPERATINGPROFIT":"NonOperatingProfit","NETNONOPERATING":"NetNonoperating","GOODSSALESERVRENDCASH":"GoodsSaleServRendCash","OTHCASHINRELOPE":"OthCashInRelOpe","SUOPCASHINFLOW":"SuOpCashInflow","GOODSSERVICESCASHPAID":"GoodsServicesCashPaid","STAFFBEHALFPAID":"StaffBehalfPaid","OTHEROPERATECASHPAID":"OtherOperateCashPaid","NETOPERATECASHFLOW":"NetOperateCashFlow","FIXINOASACCASH":"FixInOAsAcCash","FIXINOTADISCASH":"FixInOtADisCash","NETCASHFROMSUBCOMPANY":"NetCashFromSubCompany","NETINVESTCASHFLOW":"NetInvestCashFlow","NETFINANCECASHFLOW":"NetFinanceCashFlow","CASHEQUIVALENTINCREASE":"CashEquivalentIncrease","CURRENTACCRUEDDA":"CurrentAccruedDA","ENTERPRISEFCF":"EnterpriseFCF","SHAREHOLDERFCF":"ShareHolderFCF","EPSCUT":"EPSCut","TOTALOPERATEREVENUEPS":"TotalOperateRevenuePS","MAININCOMEPS":"MainIncomePS","OPERPROFITPS":"OperProfitPS","OPERCASHFLOWPS":"OperCashFlowPS","CASHFLOWPS":"CashFlowPS","ENTERPRISEFCFPS":"EnterpriseFCFPS","SHAREHOLDERFCFPS":"ShareHolderFCFPS","ROECUT":"ROECut","ROACUT":"ROACut","GROSSINCOMERATIO":"GrossIncomeRatio","NETPROFITRATIO":"NetProfitRatio","SALESCOSTRATIO":"SalesCostRatio","TOPERATINGCOSTTOTOR":"TOperatingCostToTOR","TOTALPROFITCOSTRATIO":"TotalProfitCostRatio","OPERATINGEXPENSERATE":"OperatingExpenseRate","ADMINIEXPENSERATE":"AdminiExpenseRate","FINANCIALEXPENSERATE":"FinancialExpenseRate","RANDDEXPENSERATE":"RAndDExpenseRate","PERIODCOSTSRATE":"PeriodCostsRate","ASSETIMPALOSSTOTOR":"AssetImpaLossToTOR","ASSETILOSSTOOPROFIT":"AssetILossToOProfit","TAXRATIO":"TaxRatio","OPERATINGPROFITMARGIN":"OperatingProfitMargin","OPERATINGPROFITTOTOR":"OperatingProfitToTOR","PREFINEXPOPTOOR":"PreFinExpOPToOR","TOPROFTOOPERREVENUE":"ToProfToOperRevenue","NPTOTOR":"NPToTOR","NPPCTOOR":"NPPCToOR","EBITTOTOR":"EBITToTOR","EBITDATOTOR":"EBITDAToTOR","OPERCASHINTODUEDEBT":"OperCashInToDueDebt","ENTIRELIABTOEBITDA":"EntireliabToEBITDA","OPERPROFITTOCL":"OperProfitToCL","OPERPROFITTOTL":"OperProfitToTL","EBITTOINTEBEARDEBT":"EBITToInteBearDebt","EBITDATOINTBEARDEBT":"EBITDAToIntBearDebt","EBITDATOFINEXP":"EBITDAToFinExp","OPERCASHTOCURRENTDEBT":"OperCashToCurrentDebt","OPERCASHFLOWTOTL":"OperCashFlowToTL","NOCFTOINTERESTBEARDEBT":"NOCFToInterestBearDebt","OPERCASHFLOWTOCL":"OperCashFlowToCL","NOCFTONETDEBT":"NOCFToNetDebt","NOCFTOTOTALNONCURLIA":"NOCFToTotalNonCurLia","NETNOFCFTOCLIABILITY":"NetNoFCFToCLiability","NETNOFCFTOTLIABILITY":"NetNoFCFToTLiability","OPERCASHPSGROWRATE":"OperCashPSGrowRate","TORGROWRATE":"TORGrowRate","OPERATINGREVENUEYOY":"OperatingRevenueYOY","OPERATINGCOSTGROWRATE":"OperatingCostGrowRate","TOOPCOSTGROWRATE":"ToOpCostGrowRate","RANDDEXPENSEGROWRATE":"RAndDExpenseGrowRate","GROSSPROFITGROWRATE":"GrossProfitGrowRate","OPERPROFITGROWRATE":"OperProfitGrowRate","TOTALPROFITGROWRATE":"TotalProfitGrowRate","NETPROFITYOY":"NetProfitYOY","NPPARENTCOMPANYYOY":"NPParentCompanyYOY","NPPARENTCOMPANYCUTYOY":"NPParentCompanyCutYOY","SALESERRENDERCASHYOY":"SaleSerRenderCashYOY","GOODSSERCASHPAIDYOY":"GoodsSerCashPaidYOY","STAFFBEHALFPAIDYOY":"StaffBehalfPaidYOY","NETOPERATECASHFLOWYOY":"NetOperateCashFlowYOY","SUOPCASHINFLOWYOY":"SuOpCashInflowYOY","INVESTCASHGROWRATE":"InvestCashGrowRate","FINANCINGCASHGROWRATE":"FinancingCashGrowRate","CASHEQINCREASEYOY":"CashEqIncreaseYOY","GROSSINCOMERATIOYOY":"GrossIncomeRatioYOY","NETPROFITCASHCOVERYOY":"NetProfitCashCoverYOY","INVENTORYTRATE":"InventoryTRate","ARTRATE":"ARTRate","BILLARTRATE":"BillARTRate","CONTRAASSETTRATE":"ContraAssetTRate","ADVPAYTRATE":"AdvPayTRate","CURRENTTRATE":"CurrentTRate","FIXEDASSETTRATE":"FixedAssetTRate","TOTALFIXEDATRATE":"TotalFixedATRate","INTANGIBLEATRATE":"IntangibleATRate","NONCURRENTATRATE":"NonCurrentATRate","TOTALASSETTRATE":"TotalAssetTRate","ACCOUNTSPAYABLESTRATE":"AccountsPayablesTRate","NOTACCPAYABLETRATE":"NotAccPayableTRate","CONLIABTRATE":"ConLiabTRate","ADVANCERECETRATE":"AdvanceReceTRate","CURLIATRATE":"CurLiaTRate","NONCURLIATRATE":"NonCurLiaTRate","EQUITYTRATE":"EquityTRate","WORKINGCAITALTRATE":"WorkingCaitalTRate","NETOPERCFTOTOASSETS":"NetOperCFToToAssets","OPERATINGREVECASHCOVER":"OperatingReveCashCover","NETPROFITCASHCOVER":"NetProfitCashCover","CAPITALEXPENDITURETODM":"CapitalExpenditureToDM","CASHRATEOFSALES":"CashRateOfSales","NETOPERCFTOTOOPERREVE":"NetOperCFToToOperReve","NOCFTOOPERATINGNI":"NOCFToOperatingNI","NOCFTOOPERATINGPROF":"NOCFToOperatingProf","NOCFTOEBITDA":"NOCFToEBITDA","NETOPERCFRATIO":"NetOperCFRatio","NETINVESTCFRATIO":"NetInvestCFRatio","NETFINACFRATIO":"NetFinaCFRatio","FREECASHFLOWTONPPC":"FreeCashFlowToNPPC","DIVIDEND":"Dividend","DIVIDENDCOVER":"DividendCover","CASHDIVIDENDCOVER":"CashDividendCover","DIVIDENDPS":"DividendPS","ACCRECTOOR":"AccRecToOR","MAINPROFITPROPORTION":"MainProfitProportion","PREFINEXPOPTOTP":"PreFinExpOPToTP","OPERATINGNITOTP":"OperatingNIToTP","VALUECHANGENITOTP":"ValueChangeNIToTP","INVESTRASSOCIATESTOTP":"InvestRAssociatesToTP","INVESTRTOTP":"InvestRToTP","NONOPROTOTP":"NonOProToTP","NONOPEINCTONP":"NonOpeIncToNP","NETNONOPERAINCOMETOTP":"NetNonOperaIncomeToTP","TAXESTOTP":"TaxesToTP","NONRECURRGLPROPORTION":"NonRecurrGLProportion","NPCUTTOTP":"NPCutToTP","NPCUTTONPPC":"NPCutToNPPC","NPTOTP_DUPONT":"NPToTP_DuPont","TPTOEBIT_DUPONT":"TPToEBIT_DuPont","NPPCTONP_DUPONT":"NPPCToNP_DuPont","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"FS_USBalanceSheet":{"INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","FISCALYEAR":"FiscalYear","FISCALYEARLENGTH":"FiscalYearLength","BEGINDATE":"BeginDate","ENDDATE":"EndDate","MARK":"Mark","REPORTTYPE":"ReportType","ACCOUNTINGSTANDARDS":"AccountingStandards","ORINAMESUBJECT":"OriNameSubject","ITEMCODE":"ItemCode","CURRENCYUNIT":"CurrencyUnit","DATAVALUE":"DataValue","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","FISCALPERIODINDICATOR":"FiscalPeriodIndicator"},"FS_USCashFlowState":{"INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","FISCALYEAR":"FiscalYear","FISCALYEARLENGTH":"FiscalYearLength","BEGINDATE":"BeginDate","ENDDATE":"EndDate","MARK":"Mark","REPORTTYPE":"ReportType","ACCOUNTINGSTANDARDS":"AccountingStandards","ORINAMESUBJECT":"OriNameSubject","ITEMCODE":"ItemCode","CURRENCYUNIT":"CurrencyUnit","DATAVALUE":"DataValue","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","FISCALPERIODINDICATOR":"FiscalPeriodIndicator"},"FS_USDIndiForValue":{"INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","TRADINGDAY":"TradingDay","ORINAMESUBJECT":"OriNameSubject","ITEMCODE":"ItemCode","DATAVALUE":"DataValue","CURRENCYUNIT":"CurrencyUnit","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"FS_USDerivedData":{"INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","FISCALYEAR":"FiscalYear","FISCALYEARLENGTH":"FiscalYearLength","FISCALPERIODINDICATOR":"FiscalPeriodIndicator","BEGINDATE":"BeginDate","ENDDATE":"EndDate","MARK":"Mark","REPORTTYPE":"ReportType","SERVICETYPECODE":"ServiceTypeCode","ACCOUNTINGSTANDARDS":"AccountingStandards","ORINAMESUBJECT":"OriNameSubject","ITEMCODE":"ItemCode","CURRENCYUNIT":"CurrencyUnit","DATAVALUE":"DataValue","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"FS_USIncomeState":{"INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","FISCALYEAR":"FiscalYear","FISCALYEARLENGTH":"FiscalYearLength","BEGINDATE":"BeginDate","ENDDATE":"EndDate","MARK":"Mark","REPORTTYPE":"ReportType","ACCOUNTINGSTANDARDS":"AccountingStandards","ORINAMESUBJECT":"OriNameSubject","ITEMCODE":"ItemCode","CURRENCYUNIT":"CurrencyUnit","DATAVALUE":"DataValue","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","FISCALPERIODINDICATOR":"FiscalPeriodIndicator"},"Fut_ContractMain":{"CONTRACTINNERCODE":"ContractInnerCode","CONTRACTCODE":"ContractCode","CONTRACTNAME":"ContractName","EXCHANGECODE":"ExchangeCode","CONTRACTTYPE":"ContractType","OPTIONCODE":"OptionCode","CONTRACTMULTIPLIER":"ContractMultiplier","PRICEUNIT":"PriceUnit","LITTLESTCHANGEUNIT":"LittlestChangeUnit","CHANGEPCTLIMIT":"ChangePCTLimit","CURRENCYCODE":"CurrencyCode","DELIVERYYEAR":"DeliveryYear","DELIVERYMONTH":"DeliveryMonth","EFFECTIVEDATE":"EffectiveDate","LASTTRADINGDATE":"LastTradingDate","DELIVERYDATE":"DeliveryDate","LASTDELIVERYDATE":"LastDeliveryDate","DELIVERYMETHOD":"DeliveryMethod","DELIVERYGRADES":"DeliveryGrades","MINMARGINRATIO":"MinMarginRatio","TRADINGCOMMISSION":"TradingCommission","DELIVERYCOMMISSION":"DeliveryCommission","SETTPRICECODE":"SettPriceCode","SETTPRICEDESC":"SettPriceDesc","DELISETTPRICECODE":"DeliSettPriceCode","DELISETTPRICEDESC":"DeliSettPriceDesc","LISTBASISPRICE":"ListBasisPrice","CHANGEPCTLISTPRICE":"ChangePCTListPrice","CONTRACTSTATE":"ContractState","CHANGEREASON":"ChangeReason","CONTRACTMONTH":"ContractMonth","EXCHANGEDATE":"ExchangeDate","LASTTRADINGDATEDESC":"LastTradingDateDesc","LASTTRADINGTIMEDESC":"LastTradingTimeDesc","DELIVERYDATEDESC":"DeliveryDateDesc","LASTDELIVERYDATEDESC":"LastDeliveryDateDesc","CONTRACTINTRODUCTION":"ContractIntroduction","UPDATETIME":"UpdateTime","CMVALUE":"CMValue","CONTRACTABBR":"ContractAbbr","IFREAL":"IfReal","INITIALMARGINRATIO":"InitialMarginRatio","VARIETYINNERCODE":"VarietyInnerCode","CONTINUECONTTYPE":"ContinueContType"},"Fut_DailyQuote":{"ENDDATE":"EndDate","REPORTPERIOD":"ReportPeriod","REPORTAREA":"ReportArea","ADJUSTMARK":"AdjustMark","EXCHANGE":"Exchange","CONTRACTNAME":"ContractName","OPTIONCODE":"OptionCode","TERM":"Term","SETTLEMENTYEAR":"SettlementYear","SETTLEMENTMONTH":"SettlementMonth","SETTLEMENTDATE":"SettlementDate","CODE":"Code","CONTINUUMMARK":"ContinuumMark","PREVSETTLEPRICE":"PrevSettlePrice","OPENPRICE":"OpenPrice","HIGHPRICE":"HighPrice","LOWPRICE":"LowPrice","CLOSEPRICE":"ClosePrice","SETTLEPRICE":"SettlePrice","VOLUME":"Volume","OPENINTEREST":"OpenInterest","OPENINTERESTCHANGE":"OpenInterestChange","TURNOVER":"Turnover","NOTES":"Notes","UPDATETIME":"UpdateTime","INNERCODE":"InnerCode","MAINCONTRACTMARK":"MainContractMark"},"Fut_FuturesContract":{"CONTRACTNAME":"ContractName","CONTRACTOPTION":"ContractOption","EXCHANGE":"Exchange","TRADINGCODE":"TradingCode","CONTRACTTYPE":"ContractType","CONTRACTMULTI":"ContractMulti","PRICEUNIT":"PriceUnit","LITTLESTCHANGEUNIT":"LittlestChangeUnit","CHANGEPCTLIM":"ChangePCTLim","CONTRACTMONTH":"ContractMonth","EXCHANGEDATE":"ExchangeDate","LASTTRADINGDATE":"LastTradingDate","LASTTRADINGTIME":"LastTradingTime","DELIVERYDATE":"DeliveryDate","LASTDELIVERYDATE":"LastDeliveryDate","DELIVERABLEGRADES":"DeliverableGrades","MAINTAINRATIO":"MaintainRatio","FEE":"Fee","SETTLEMENTPRICE":"SettlementPrice","FINALSETTLEMENTPRICE":"FinalSettlementPrice","DELIVERYMETHOD":"DeliveryMethod","CONTRACTINTRODUCTION":"ContractIntroduction","UPDATETIME":"UpdateTime","CONTRACTINNERCODE":"ContractInnerCode","NIGHTTRADINGTIME":"NightTradingTime","CONTRACTSTATE":"ContractState","DELIVERYUNIT":"DeliveryUnit","DELIVERYUNITVALUE":"DeliveryUnitValue","CALLAUCTIONTIME":"CallAuctionTime"},"Fut_MemberRankByContract":{"ENDDATE":"EndDate","EXCHANGECODE":"ExchangeCode","CONTRACTINNERCODE":"ContractInnerCode","CONTRACTCODE":"ContractCode","REPORTPERIOD":"ReportPeriod","RANKNUMBER":"RankNumber","MEMBERINNERCODE":"MemberInnerCode","MEMBERCODE":"MemberCode","MEMBERABBR":"MemberAbbr","INDICATORCODE":"IndicatorCode","INDICATORNAME":"IndicatorName","INDICATORVOLUME":"IndicatorVolume","CHANGEVOLUME":"ChangeVolume","UPDATETIME":"UpdateTime"},"Fut_TradingQuote":{"CONTRACTINNERCODE":"ContractInnerCode","TRADINGDAY":"TradingDay","CONTRACTCODE":"ContractCode","EXCHANGECODE":"ExchangeCode","OPTIONCODE":"OptionCode","SERIESFLAG":"SeriesFlag","PREVSETTLEPRICE":"PrevSettlePrice","PREVCLOSEPRICE":"PrevClosePrice","OPENPRICE":"OpenPrice","HIGHPRICE":"HighPrice","LOWPRICE":"LowPrice","CLOSEPRICE":"ClosePrice","CHANGEOFCTPS":"ChangeOfCTPS","CHANGEPCTCTPS":"ChangePCTCTPS","CHANGEOFCLOSEPRICE":"ChangeOfClosePrice","CHANGEPCTCLOSEPRICE":"ChangePCTClosePrice","SETTLEPRICE":"SettlePrice","CHANGEOFSETTPRICE":"ChangeOfSettPrice","CHANGEPCTSETTPRICE":"ChangePCTSettPrice","OPENINTEREST":"OpenInterest","CHANGEOFOPENINTEREST":"ChangeOfOpenInterest","CHANGEPCTOPENINTEREST":"ChangePCTOpenInterest","TURNOVERVOLUME":"TurnoverVolume","CHANGEOFTURNOVERVOLUME":"ChangeOfTurnoverVolume","CHANGEPCTTURNOVERVOLUME":"ChangePCTTurnoverVolume","TURNOVERVALUE":"TurnoverValue","CHANGEOFTURNOVERVALUE":"ChangeOfTurnoverValue","CHANGEPCTTURNOVERVALUE":"ChangePCTTurnoverValue","BASISVALUE":"BasisValue","UPDATETIME":"UpdateTime","MAINCONTRACTMARK":"MainContractMark","BASISANNUALYIELD":"BasisAnnualYield"},"Fut_WRStatByOption":{"ENDDATE":"EndDate","EXCHANGECODE":"ExchangeCode","REPORTPERIOD":"ReportPeriod","OPTIONCODE":"OptionCode","OPTIONNAME":"OptionName","UNITCODE":"UnitCode","UNITNAME":"UnitName","WRQPRIOR":"WRQPrior","WRQINCREASE":"WRQIncrease","WRQWRITEOFF":"WRQWriteOff","WRQCURRENT":"WRQCurrent","WRQPREDICTION":"WRQPrediction","STOCKPRIOR":"StockPrior","STOCKCURRENT":"StockCurrent","AVAILABLESTOCKPRIOR":"AvailableStockPrior","AVAILABLESTOCKCURRENT":"AvailableStockCurrent","UPDATETIME":"UpdateTime","VARIETYINNERCODE":"VarietyInnerCode"},"HK_AdjustingFactor":{"INNERCODE":"InnerCode","EXDATE":"ExDate","RATIOADJUSTINGFACTOR":"RatioAdjustingFactor","UPDATETIME":"UpdateTime"},"HK_BalanceSheet":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","ENDDATE":"EndDate","PERIODMARK":"PeriodMark","COMPANYNATURE":"CompanyNature","ACCOUNTINGSTANDARDS":"AccountingStandards","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","CURRENCYUNIT":"CurrencyUnit","ITEMNAME":"ItemName","FINANCIALITEM":"FinancialItem","PROJECTNAME":"ProjectName","ITEMTYPE":"ItemType","AMOUNTATBEGIN":"AmountAtBegin","AMOUNTATEND":"AmountAtEnd","FISCALYEAR":"FiscalYear","INSERTTIME":"InsertTime"},"HK_CashFlowStatement":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","ENDDATE":"EndDate","PERIODMARK":"PeriodMark","FISCALYEAR":"FiscalYear","COMPANYNATURE":"CompanyNature","ACCOUNTINGSTANDARDS":"AccountingStandards","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","CURRENCYUNIT":"CurrencyUnit","ITEMNAME":"ItemName","FINANCIALITEM":"FinancialItem","PROJECTNAME":"ProjectName","ITEMTYPE":"ItemType","LASTPERIODACCOUNT":"LastPeriodAccount","THISPERIODACCOUNT":"ThisPeriodAccount","INSERTTIME":"InsertTime"},"HK_Dividend":{"INNERCODE":"InnerCode","INITIALINFOPUBLDATE":"InitialInfoPublDate","PROCESS":"Process","DMPUBLDATE":"DMPublDate","DMSIGNDATE":"DMSignDate","SMDECIPUBLDATE":"SMDeciPublDate","LISTINGPUBLDATE":"ListingPublDate","ENDDATE":"EndDate","DIVIDENDPERIOD":"DividendPeriod","FISCALYEAR":"FiscalYear","IFDIVIDEND":"IfDividend","DIVIDENDTYPE":"DividendType","DIVIDENDUNIT":"DividendUnit","CASHDIVIDENDPS":"CashDividendPS","OTHEROPTION":"OtherOption","SPECIALDIVIDENDPS":"SpecialDividendPS","SPECIALDIVIDENDSUBSTITUTE":"SpecialDividendSubstitute","SHAREDIVIDENDRATEX":"ShareDividendRateX","SHAREDIVIDENDRATEY":"ShareDividendRateY","WARRANTDIVIDENDRATEX":"WarrantDividendRateX","WARRANTDIVIDENDRATEY":"WarrantDividendRateY","PHYSICALDIVIDENDRATEX":"PhysicalDividendRateX","PHYSICALDIVIDENDRATEY":"PhysicalDividendRateY","STATEMENT":"Statement","TOTALCASHDIVIDEND":"TotalCashDividend","DIVIDENDBASE":"DividendBase","DIVIDENDBASESHARES":"DividendBaseShares","TOTALSHAREDIVIDEND":"TotalShareDividend","TOTALWARRANTDIVIDEND":"TotalWarrantDividend","LASTTRADEDAY":"LastTradeDay","EXDATE":"ExDate","RECORDDATE":"RecordDate","TRANSFERBEGINDATE":"TransferBeginDate","TRANSFERENDDATE":"TransferEndDate","DIVIDENDPAYABLEDATE":"DividendPayableDate","PAYOUTDATE":"PayoutDate","SHAREDIVILISTINGDATE":"ShareDiviListingDate","SCRIPDIVIDENDISSUEPRICE":"ScripDividendIssuePrice","SCRIPDIVIDENDPAYOUTDATE":"ScripDividendPayoutDate","SCRIPDIVIDENDLISTINGDATE":"ScripDividendListingDate","SCRIPDIVIDENDSUM":"ScripDividendSum","CASHDIVIDENDPSHKD":"CashDividendPSHKD","SPECIALDIVIDENDPSHKD":"SpecialDividendPSHKD","TOTCASHDIVUNIT":"TotCashDivUnit","ASSREPORTTYPE":"AssReportType","TRANSFERRATX":"TransferRatX","TRANSFERRATY":"TransferRatY","TRANSFERTOTSHARES":"TransferTotShares","INSERTTIME":"InsertTime","PHYSICALREFINNERCODE":"PhysicalRefInnerCode","PHYSICALREFFIRMCODE":"PhysicalRefFirmCode","PHYSICALREFDELIVERDAY":"PhysicalRefDeliverDay","PHYSICALREFLISTDAY":"PhysicalRefListDay","CANCELDIVIDENDDATE":"CancelDividendDate","PRIDIVIDENDUNIT":"PriDividendUnit","RIGHTDIVIDENDRATEX":"RightDividendRateX","RIGHTDIVIDENDRATEY":"RightDividendRateY","DEFAULTDIVIDENDUNIT":"DefaultDividendUnit","WARRANTSUBSCRIBINGPRICE":"WarrantSubscribingPrice","PRICASHDIVIDENDPS":"PriCashDividendPS","PRISPECIALDIVIDENDPS":"PriSpecialDividendPS","PRITOTALCASHDIVIDEND":"PriTotalCashDividend"},"HK_ExgIndustry":{"COMPANYCODE":"CompanyCode","INDUSTRYNUM":"IndustryNum","EXCUTEDATE":"ExcuteDate","CANCELDATE":"CancelDate","IFEXECUTED":"IfExecuted","STANDARD":"Standard","INFOSOURCE":"InfoSource"},"HK_FinancialIndex":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","ABSTRPUBLDATE":"AbstrPublDate","PERFORMANCEPUBLDATE":"PerformancePublDate","PERIODICREPORTPUBLDATE":"PeriodicReportPublDate","CHANGEPUBLDATE":"ChangePublDate","IFADJUSTED":"IfAdjusted","ENDDATE":"EndDate","PERIODMARK":"PeriodMark","FINANCIALYEAR":"FinancialYear","CURRENCY":"Currency","OPINIONTYPE":"OpinionType","EPSBASIC":"EPSBasic","TOTALASSETS":"TotalAssets","NONCURRENTASSETS":"NoncurrentAssets","CURRENTASSETS":"CurrentAssets","CURRENTLIABILITY":"CurrentLiability","NONURRENTLIABILITY":"NonurrentLiability","TOTALLIABILITY":"TotalLiability","MINORITYINTERESTS":"MinorityInterests","TOTALSHAREHOLDEREQUITY":"TotalShareholderEquity","SHARECAPITAL":"ShareCapital","RESERVES":"Reserves","OPERATINGINCOME":"OperatingIncome","OPERATINGPROFIT":"OperatingProfit","FINANCIALEXPENSE":"FinancialExpense","AFFILIATEDCOMAPNYPROFIT":"AffiliatedComapnyprofit","COOPERATEBUSINESSPROFIT":"CooperateBusinessProfit","EARNINGBEFORETAX":"EarningBeforeTax","TAXEXPENSE":"TaxExpense","EARNINGAFTERTAX":"EarningAfterTax","MINORITYPROFIT":"MinorityProfit","PROFITTOSHAREHOLDERS":"ProfitToShareholders","GROWTHRATE":"GrowthRate","DIVIDEND":"Dividend","SPECIALITEMPROFIT":"SpecialItemProfit","PROFITEXSPECIALITEM":"ProfitExSpecialItem","NETOPERATECASHFLOW":"NetOperateCashFlow","NETINVESTCASHFLOW":"NetInvestCashFlow","NETFINANCECASHFLOW":"NetFinanceCashFlow","NETCASHFLOW":"NetCashFlow","CASHEQUIVALENTBEGINPER":"CashEquivalentBeginPer","EFFECTOFFERCHANGES":"EffectOfFERChanges","CASHEQUIVALENTENDPER":"CashEquivalentEndPer","INSERTTIME":"InsertTime","REPORTTYPECODE":"ReportTypeCode"},"HK_IncomeStatement":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","ENDDATE":"EndDate","PERIODMARK":"PeriodMark","FISCALYEAR":"FiscalYear","COMPANYNATURE":"CompanyNature","ACCOUNTINGSTANDARDS":"AccountingStandards","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","CURRENCYUNIT":"CurrencyUnit","PROJECTNAME":"ProjectName","ITEMTYPE":"ItemType","LASTPERIODACCOUNT":"LastPeriodAccount","THISPERIODACCOUNT":"ThisPeriodAccount","INSERTTIME":"InsertTime"},"HK_IndexComponent":{"INDEXINNERCODE":"IndexInnerCode","SECUINNERCODE":"SecuInnerCode","INDATE":"InDate","OUTDATE":"OutDate","FLAG":"Flag","UPDATETIME":"UpdateTime"},"HK_IndustryCategory":{"STANDARD":"Standard","INFOPUBLDATE":"InfoPublDate","EXCUTEDATE":"ExcuteDate","CANCELDATE":"CancelDate","IFEXECUTED":"IfExecuted","PUBORGCODE":"PubOrgCode","INDUSTRYNUM":"IndustryNum","INDUSTRYNAME":"IndustryName","INDUSTRYNAMEABBR":"IndustryNameAbbr","CHISPELLING":"ChiSpelling","INDUSTRYCODE":"IndustryCode","FATHERINDUSTRYCODE":"FatherIndustryCode","CLASSIFICATION":"Classification","INDUSTRYNAMEFT":"IndustryNameFT"},"HK_SecuMain":{"INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","SECUCODE":"SecuCode","CHINAME":"ChiName","CHINAMEABBR":"ChiNameAbbr","ENGNAME":"EngName","ENGNAMEABBR":"EngNameAbbr","SECUABBR":"SecuAbbr","CHISPELLING":"ChiSpelling","SECUMARKET":"SecuMarket","SECUCATEGORY":"SecuCategory","LISTEDDATE":"ListedDate","LISTEDSECTOR":"ListedSector","LISTEDSTATE":"ListedState","DELISTINGDATE":"DelistingDate","FORMERNAME":"FormerName","TRADINGUNIT":"TradingUnit","TRACURRUNIT":"TraCurrUnit","INSERTTIME":"InsertTime"},"HK_StockArchives":{"COMPANYCODE":"CompanyCode","ESTABLISHMENTDATE":"EstablishmentDate","REGABBR":"RegAbbr","BUSINESS":"Business","INDUCHKE":"InduCHKE","INDUCHS":"InduCHS","CHAIRMAN":"Chairman","COMPANYSECRETARY":"CompanySecretary","CERTIFIEDACCOUNTANT":"CertifiedAccountant","REGISTEREDOFFICE":"RegisteredOffice","GENERALOFFICE":"GeneralOffice","REGISTRARS":"Registrars","TEL":"Tel","FAX":"Fax","EAIL":"Eail","WEBSITE":"Website","BRIEFINTRODUCTION":"BriefIntroduction","COMPANYTYPE":"CompanyType","COMPANYTYPEDESC":"CompanyTypeDesc","CHINAME":"ChiName","AUDITINSTITUTION":"AuditInstitution","REGCAPITAL":"RegCapital","REGCAPITALCURRENCY":"RegCapitalCurrency"},"Index_CapitalFlow":{"INDEXCODE":"IndexCode","TRADINGDAY":"TradingDay","FINANCEVALUE":"FinanceValue","FINANCEBUYVALUE":"FinanceBuyValue","FINANCEREFUNDVALUE":"FinanceRefundValue","SECURITYVOLUME":"SecurityVolume","SECURITYSELLVOLUME":"SecuritySellVolume","SECURITYREFUNDVOLUME":"SecurityRefundVolume","SECURITYVALUE":"SecurityValue","TRADINGVALUE":"TradingValue","BUYVALUE":"BuyValue","SELLVALUE":"SellValue","BUYVOLUME":"BuyVolume","SELLVOLUME":"SellVolume","NETBUYVALUE":"NetBuyValue","NETBUYVOLUME":"NetBuyVolume","BUYVALUE_XL":"BuyValue_XL","SELLVALUE_XL":"SellValue_XL","BUYVOLUME_XL":"BuyVolume_XL","SELLVOLUME_XL":"SellVolume_XL","BUYVALUE_L":"BuyValue_L","SELLVALUE_L":"SellValue_L","BUYVOLUME_L":"BuyVolume_L","SELLVOLUME_L":"SellVolume_L","BUYVALUE_M":"BuyValue_M","SELLVALUE_M":"SellValue_M","BUYVOLUME_M":"BuyVolume_M","SELLVOLUME_M":"SellVolume_M","BUYVALUE_S":"BuyValue_S","SELLVALUE_S":"SellValue_S","BUYVOLUME_S":"BuyVolume_S","SELLVOLUME_S":"SellVolume_S","HK_HOLDRATIO":"HK_Holdratio","HK_STOCKCHANGERD":"HK_StockChangeRD","HK_MVCHANGERD":"HK_MVChangeRD","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"LC_7PercentChange":{"INNERCODE":"InnerCode","INFOSOURCE":"InfoSource","ABNORMALTYPE":"AbnormalType","TRADINGSTARTDATE":"TradingStartDate","TRADINGDAY":"TradingDay","SERIALNUM":"SerialNum","SALESDEPARTMENTNAME":"SalesDepartmentName","SECUCOBELONGEDCODE":"SecuCoBelongedCode","SECUCOBELONGED":"SecuCoBelonged","TURNOVERVOLUME":"TurnoverVolume","TURNOVERVALUE":"TurnoverValue","CHANGEPCT":"ChangePCT","CHANGEPCTOFFSET":"ChangePCTOffset","FLUCTUATINGAMPTITUDE":"FluctuatingAmptitude","TURNOVERRATE":"TurnoverRate","TOTALBUYSALESUM":"TotalBuySaleSum","BUYSUM":"BuySum","SALESUM":"SaleSum","STATTYPE":"StatType","TURNOVERPROP":"TurnoverProp","BOCODE":"BOCode","INVESTORTYPE":"InvestorType","ACCUBUYSUM":"AccuBuySum","ACCUSALESUM":"AccuSaleSum","BUYINGRATIO":"BuyingRatio","SELLINGRATIO":"SellingRatio","INSERTTIME":"InsertTime"},"LC_AreaCode":{"AREAINNERCODE":"AreaInnerCode","AREACODE":"AreaCode","FIRSTLEVELCODE":"FirstLevelCode","SECONDLEVELCODE":"SecondLevelCode","AREACHINAME":"AreaChiName","AREAENGNAME":"AreaEngName","AREAENGNAMEABBR":"AreaEngNameAbbr","PARENTNODE":"ParentNode","PARENTNAME":"ParentName","IFEFFECTED":"IfEffected","CANCELDATE":"CancelDate","CHANGENOTE":"ChangeNote","REMARK":"Remark","UPDATETIME":"UpdateTime","INSERTTIME":"InsertTime"},"LC_BalanceSheetPSCN":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ENDDATE":"EndDate","INFOSOURCE":"InfoSource","INFOSOURCECODE":"InfoSourceCode","IFMERGED":"IfMerged","ITEMCATEGORY":"ItemCategory","ITEMNAME":"ItemName","ITEMCODE":"ItemCode","CURRENCYCODE":"CurrencyCode","OPENINGBALANCE":"OpeningBalance","CALCULATINGSUMSTART":"CalculatingSumStart","CURRENTINCREASE":"CurrentIncrease","INCREASEBYMA":"IncreaseByMA","INCREASEBYWRITEBACK":"IncreaseByWriteBack","INCREASEBYOTHERWAY":"IncreaseByOtherWay","CURRENTDECREASE":"CurrentDecrease","DECREASEBYTRAOUT":"DecreaseByTraOut","DECREASEBYAMORTIZATION":"DecreaseByAmortization","DECREASEBYOTHERWAY":"DecreaseByOtherWay","ENDINGBALANCE":"EndingBalance","CALCULATINGSUMEND":"CalculatingSumEnd","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"LC_BlockTrading":{"INNERCODE":"InnerCode","TRADINGDAY":"TradingDay","INFOSOURCE":"InfoSource","SERIALNUMBER":"SerialNumber","TRADINGTYPE":"TradingType","TURNOVERPRICE":"TurnoverPrice","PRECLOSEDISCOUNTRATE":"PreCloseDiscountRate","CLOSEDISCOUNTRATE":"CloseDiscountRate","TURNOVERVALUE":"TurnoverValue","TURNOVERVALUERATIO":"TurnoverValueRatio","TURNOVERVOLUME":"TurnoverVolume","VOLUMEUNIT":"VolumeUnit","BUYSALESDEPARTMENT":"BuySalesDepartment","BUYBOCODE":"BuyBOCode","SELLSALESDEPARTMENT":"SellSalesDepartment","SALESBOCODE":"SalesBOCode","IFEXCLUSIVETRADING":"IfExclusiveTrading","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"LC_Buyback":{"COMPANYCODE":"CompanyCode","FIRSTPUBLDATE":"FirstPublDate","INFOSOURCE":"InfoSource","SHARETYPE":"ShareType","ADVANCEDATE":"AdvanceDate","MEETPASSDATE":"MeetPassDate","WRITEOFFPUBLDATE":"WriteOffPublDate","CONTRACTDATE":"ContractDate","SELLER":"Seller","BUYBACKSUM":"BuybackSum","PERCENTAGE":"Percentage","PRICINGSTATEMENT":"PricingStatement","BUYBACKPRICE":"BuybackPrice","BUYBACKMONEY":"BuybackMoney","STARTDATE":"StartDate","ENDDATE":"EndDate","PAYMODE":"PayMode","CHANGEDATE":"ChangeDate","PAYDATE":"PayDate","CHANGEREGDATE":"ChangeRegDate","VOLUMEFLOOR":"VolumeFloor","VOLUMECEILING":"VolumeCeiling","PRICEFLOOR":"PriceFloor","PRICECEILING":"PriceCeiling","VALUEFLOOR":"ValueFloor","VALUECEILING":"ValueCeiling","MATURITYDESC":"MaturityDesc","EVENTPROCEDURE":"EventProcedure","EVENTPROCEDESC":"EventProceDesc","BUYBACKMODECODE":"BuybackModeCode","BUYBACKMODEDESC":"BuybackModeDesc","FUNDSSOURCEDESC":"FundsSourceDesc","PURPOSEDESC":"PurposeDesc","INSERTTIME":"InsertTime","OVERRULEDDATE":"OverruledDate","CURRENCYUNIT":"CurrencyUnit","BUYBACKPURPOSE":"BuybackPurpose","CUMULATIVECANCELSUM":"CumulativeCancelSum"},"LC_BuybackAttach":{"BUYBACKID":"BuybackID","INFOPUBLDATE":"InfoPublDate","EFFECTIVEDATE":"EffectiveDate","CURRENCYUNIT":"CurrencyUnit","BUYBACKSUM":"BuybackSum","PERCENTAGE":"Percentage","CUMULATIVESUM":"CumulativeSum","CUMULATIVESUMTOTS":"CumulativeSumToTS","HIGHPRICE":"HighPrice","LOWPRICE":"LowPrice","BUYBACKFUNDS":"BuybackFunds","CUMULATIVEVALUESUM":"CumulativeValueSum","UPDATETIME":"UpdateTime","INSERTTIME":"InsertTime","CUMULATIVECANCELSUM":"CumulativeCancelSum","CANCELSUM":"CancelSum","BUYBACKAVG":"BuybackAvg"},"LC_DIndicesForValuation":{"INNERCODE":"InnerCode","TRADINGDAY":"TradingDay","DIVIDENDRATIO":"DividendRatio","UPDATETIME":"UpdateTime","TOTALMV":"TotalMV","NEGOTIABLEMV":"NegotiableMV","DIVIDENDRATIOLYR":"DividendRatioLYR","ENTERPRISEVALUEW":"EnterpriseValueW","ENTERPRISEVALUEN":"EnterpriseValueN","INSERTTIME":"InsertTime","TOTALMV2":"TotalMV2","TOTALASMV":"TotalASMV","PETTMCUT":"PETTMCut","FORWARDPEQA":"ForwardPEQA","FORWARDPEHR":"ForwardPEHR","PETTMTOORRATE":"PETTMToORRate","FORWARDPCFQA":"ForwardPCFQA","FORWARDPCFHR":"ForwardPCFHR","FORWARDPCFSQA":"ForwardPCFSQA","FORWARDPCFSHR":"ForwardPCFSHR","FORWARDPSQA":"ForwardPSQA","FORWARDPSHR":"ForwardPSHR","DIVIDENDRATIOLYR2":"DividendRatioLYR2","DIVIDENDRATIO2":"DividendRatio2","EVTOEBITDA":"EVToEBITDA","EVTOOR":"EVToOR","EVTOFCFF":"EVToFCFF","EVTOCFO":"EVToCFO","EVTOGP":"EVToGP","EVTOEBITDARANDD":"EVToEBITDARANDD","TOTALMVTORANDD":"TotalMVToRANDD","FLOATMVA":"FloatMVA","MARKETVALUETODEBT1":"MarketValueToDebt1","MARKETVALUETODEBT2":"MarketValueToDebt2","DEBTTOASSETVALUE1":"DebtToAssetValue1","DEBTTOASSETVALUE2":"DebtToAssetValue2"},"LC_Dividend":{"INNERCODE":"InnerCode","ENDDATE":"EndDate","IFDIVIDEND":"IfDividend","ADVANCEDATE":"AdvanceDate","SMDECIPUBLDATE":"SMDeciPublDate","BONUSSHARERATIO":"BonusShareRatio","TRANADDSHARERAIO":"TranAddShareRaio","PRICEUNIT":"PriceUnit","CASHDIVIRMB":"CashDiviRMB","ACTUALCASHDIVIRMB":"ActualCashDiviRMB","CASHDIVIFC":"CashDiviFC","ACTUALCASHDIVIFC":"ActualCashDiviFC","RIGHTREGDATE":"RightRegDate","EXDIVIDATE":"ExDiviDate","BONUSSHARELISTDATE":"BonusShareListDate","TOACCOUNTDATE":"ToAccountDate","FINALTRADINGDAY":"FinalTradingDay","DIVIBASE":"DiviBase","SHARESAFTERDIVI":"SharesAfterDivi","DIVIOBJECT":"DiviObject","TOTALCASHDIVICOMRMB":"TotalCashDiviComRMB","TOTALCASHDIVICOMFC":"TotalCashDiviComFC","CASHDIVIASHARE":"CashDiviAShare","CASHDIVIBSHARERMB":"CashDiviBShareRMB","CASHDIVIBSHAREFC":"CashDiviBShareFC","DIVISTARTDATE":"DiviStartDate","IFSCHEMECHANGE":"IFSchemeChange","CHANGESTATEMENT":"ChangeStatement","CHANGETYPE":"ChangeType","IFDIVIBEFORECHANGE":"IfDiviBeforeChange","BONUSSHARERATIOBEFORECHANGE":"BonusShareRatioBeforeChange","TRANADDSHARERATIOBEFORECHANGE":"TranAddShareRatioBeforeChange","CASHDIVIBEFORECHANGERMB":"CashDiviBeforeChangeRMB","CASHDIVIBEFORECHANGEFC":"CashDiviBeforeChangeFC","DIVIBASEBEFORECHANGE":"DiviBaseBeforeChange","NOTES":"Notes","UNDISTRIBUTESTATEMENT":"UndistributeStatement","DISTRIBUTETIMES":"DistributeTimes","CEILINGNEXT":"CeilingNext","FLOORNEXT":"FloorNext","CEILING":"Ceiling","FLOOR":"Floor","MAINFORM":"MainForm","CASHDIVICEILING":"CashDiviCeiling","CASHDIVIFLOOR":"CashDiviFloor","DIVIENDDATE":"DiviEndDate","DIVIDENDIMPLEMENTDATE":"DividendImplementDate","EVENTPROCEDURE":"EventProcedure","EVENTPROCEDUREDESC":"EventProcedureDesc","SCHEMESTATEMENT":"SchemeStatement","BONUSSHRATIOADJUSTED":"BonusSHRatioAdjusted","TRANADDRATIOADJUSTED":"TranAddRatioAdjusted","CASHDIVIRMBADJUSTED":"CashDiviRMBAdjusted","DIVIOBJECTNEW":"DiviObjectNew","BONUSSHAREARRIVALDATE":"BonusShareArrivalDate","SCHEMETYPE":"SchemeType","EXDIVIREFPRICE":"ExDiviRefPrice","DIVIINTENTPUBLDATE":"DiviIntentPublDate","DIVIDENDBASEDATE":"DividendBaseDate","PROPOSALSN":"ProposalSN","LATESTINFOPUBLDATE":"LatestInfoPublDate"},"LC_ExecutivesHoldings":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ENDDATE":"EndDate","INFOSOURCE":"InfoSource","SEQUENCENUMBER":"SequenceNumber","LEADERNAME":"LeaderName","POSITION":"Position","SHAREAMOUNT":"ShareAmount","ANNUALREWARD":"AnnualReward","IFIN":"IfIn","OFFSTATEMENT":"OffStatement","POSITIONDESCRIPTION":"PositionDescription","SHAREAMOUNTBEGINNING":"ShareAmountBeginning","INDIRECTSHARES":"IndirectShares","CHANGEREASON":"ChangeReason","SUBSIDY":"Subsidy","SHARESEXERCISABLE":"SharesExercisable","SHARESEXERCISED":"SharesExercised","EXERCISEPRICE":"ExercisePrice","ENDINGMARKETPRICE":"EndingMarketPrice","CURRENCYUNIT":"CurrencyUnit","IFOTHERPAY":"IfOtherPay","HOLDASHARESUM":"HoldAShareSum","HOLDBSHARESUM":"HoldBShareSum","HOLDHSHARESUM":"HoldHShareSum","HOLDSSHARESUM":"HoldSShareSum","HOLDNSHARESUM":"HoldNShareSum","HOLDDSHARESUM":"HoldDShareSum","HOLDOTHTERSHARESUM":"HoldOthterShareSum","CHANGETYPE":"ChangeType","CHANGEMETHOD":"ChangeMethod","INFOSOURCECODE":"InfoSourceCode","LEADERCODE":"LeaderCode"},"LC_ExgIndChange":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","STANDARD":"Standard","INDUSTRY":"Industry","IFEXECUTED":"IfExecuted","CANCELDATE":"CancelDate","FIRSTINDUSTRYCODE":"FirstIndustryCode","FIRSTINDUSTRYNAME":"FirstIndustryName","SECONDINDUSTRYCODE":"SecondIndustryCode","SECONDINDUSTRYNAME":"SecondIndustryName","THIRDINDUSTRYCODE":"ThirdIndustryCode","THIRDINDUSTRYNAME":"ThirdIndustryName","FOURTHINDUSTRYCODE":"FourthIndustryCode","FOURTHINDUSTRYNAME":"FourthIndustryName","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"LC_ExgIndustry":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","STANDARD":"Standard","INDUSTRY":"Industry","IFPERFORMED":"IfPerformed","CANCELDATE":"CancelDate","FIRSTINDUSTRYCODE":"FirstIndustryCode","FIRSTINDUSTRYNAME":"FirstIndustryName","SECONDINDUSTRYCODE":"SecondIndustryCode","SECONDINDUSTRYNAME":"SecondIndustryName","THIRDINDUSTRYCODE":"ThirdIndustryCode","THIRDINDUSTRYNAME":"ThirdIndustryName","FOURTHINDUSTRYCODE":"FourthIndustryCode","FOURTHINDUSTRYNAME":"FourthIndustryName","INSERTTIME":"InsertTime"},"LC_FSDerivedData":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","BULLETINTYPE":"BulletinType","ENDDATE":"EndDate","IFADJUSTED":"IfAdjusted","ACCOUNTINGSTANDARDS":"AccountingStandards","INTERESTFREECLIABILITIES":"InterestFreeCLiabilities","INTERESTFREENONCL":"InterestFreeNonCL","INTERESTBEARDEBT":"InterestBearDebt","NETDEBT":"NetDebt","TOTALPAIDINCAPITAL":"TotalPaidinCapital","WORKINGCAITAL":"WorkingCaital","NETWORKINGCAITAL":"NetWorkingCaital","NETTANGIBLEASSETS":"NetTangibleAssets","RETAINEDEARNINGS":"RetainedEarnings","NONRECURRINGPROFITLOSS":"NonRecurringProfitLoss","NPDEDUCTNONRECURRINGPL":"NPDeductNonRecurringPL","GROSSPROFIT":"GrossProfit","NETINCOMEFROMOPERATING":"NetIncomeFromOperating","NETINCOMEFROMVALUECHANGE":"NetIncomeFromValueChange","TOTALOPERATINGREVENUETTM":"TotalOperatingRevenueTTM","TOTALOPERATINGCOSTTTM":"TotalOperatingCostTTM","OPERATINGREVENUETTM":"OperatingRevenueTTM","OPERATINGCOSTTTM":"OperatingCostTTM","OPERATINGPAYOUTTTM":"OperatingPayoutTTM","GROSSPROFITTTM":"GrossProfitTTM","OPERATINGEXPENSETTM":"OperatingExpenseTTM","ADMINISTRATIONEXPENSETTM":"AdministrationExpenseTTM","FINANCIALEXPENSETTM":"FinancialExpenseTTM","ASSETIMPAIRMENTLOSSTTM":"AssetImpairmentLossTTM","NIFROMOPERATINGTTM":"NIFromOperatingTTM","NIFROMVALUECHANGETTM":"NIFromValueChangeTTM","OPERATINGPROFITTTM":"OperatingProfitTTM","NONOPERATINGNETINCOMETTM":"NonoperatingNetIncomeTTM","TOTALPROFITTTM":"TotalProfitTTM","NETPROFITTTM":"NetProfitTTM","NPPARENTCOMPANYOWNERSTTM":"NPParentCompanyOwnersTTM","CURRENTACCRUEDDA":"CurrentAccruedDA","SALESERVICERENDERCASHTTM":"SaleServiceRenderCashTTM","NETOPERATECASHFLOWTTM":"NetOperateCashFlowTTM","NETINVESTCASHFLOWTTM":"NetInvestCashFlowTTM","NETFINANCECASHFLOWTTM":"NetFinanceCashFlowTTM","NETCASHFLOWTTM":"NetCashFlowTTM","UPDATETIME":"UpdateTime","RANDDTTM":"RAndDTTM","INSERTTIME":"InsertTime"},"LC_FSPerformedLetters":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","ENDDATE":"EndDate","MARK":"Mark","PERIODMARK":"PeriodMark","IFNEW":"IfNew","OPERATINGREVENUE":"OperatingRevenue","GROSSPROFIT":"GrossProfit","OPERATINGPROFIT":"OperatingProfit","TOTALPROFIT":"TotalProfit","NPPARENTCOMPANYOWNERS":"NPParentCompanyOwners","NETPROFITCUT":"NetProfitCut","NETOPERATECASHFLOW":"NetOperateCashFlow","TOTALASSETS":"TotalAssets","SEWITHOUTMI":"SEWithoutMI","TOTALSHARES":"TotalShares","BASICEPS":"BasicEPS","EPSWEIGHTED":"EPSWeighted","EPSCUT":"EPSCut","EPSCUTWEIGHTED":"EPSCutWeighted","ROECUT":"ROECut","ROECUTWEIGHTED":"ROECutWeighted","NETOPERATECASHFLOWPS":"NetOperateCashFlowPS","PRIMEORLYCP":"PrimeORLYCP","GROSSPROFITLYCP":"GrossProfitLYCP","TOTALPROFITLYCP":"TotalProfitLYCP","NPCOWNERSLYCP":"NPCOwnersLYCP","NPCUTLYCP":"NPCutLYCP","NETOCFLOWLYCP":"NetOCFlowLYCP","TOTALASSETSLY":"TotalAssetsLY","SEWITHOUTMILY":"SEWithoutMILY","BASICEPSLYCP":"BasicEPSLYCP","EPSWEIGHTEDLYCP":"EPSWeightedLYCP","EPSCUTLYCP":"EPSCutLYCP","EPSCUTWEIGHTEDLYCP":"EPSCutWeightedLYCP","ROECUTLYCP":"ROECutLYCP","ROECUTWEIGHTEDLYCP":"ROECutWeightedLYCP","NETOPCASHFLOWPSLYCP":"NetOpCashFlowPSLYCP","NETASSETPSLY":"NetAssetPSLY","GROSSPROFITYOY":"GrossProfitYOY","TOTALPROFITYOY":"TotalProfitYOY","NPCOWNERSYOY":"NPCOwnersYOY","NETPROFITCUTYOY":"NetProfitCutYOY","NETOCFLOWYOY":"NetOCFlowYOY","TOTALASSETTOBOY":"TotalAssetToBOY","SEWITHOUTMITOOPENING":"SEWithoutMIToOpening","BASICEPSYOY":"BasicEPSYOY","EPSCUTYOY":"EPSCutYOY","EPSCUTWEIGHTEDYOY":"EPSCutWeightedYOY","ROECUTYOY":"ROECutYOY","ROECUTWEIGHTEDYOY":"ROECutWeightedYOY","NETOCFLOWPSYOY":"NetOCFlowPSYOY","NAPSTOBOY":"NAPSToBOY","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","ANNOUNCEMENTTAG":"AnnouncementTag","IFADUIT":"IFAduit","INFOSOURCECODE":"InfoSourceCode","TOTALOPERATINGREVENUE":"TotalOperatingRevenue","OPERATINGINCOME":"OperatingIncome","SALESREVENUE":"SalesRevenue","SETOPARENT":"SEToParent","COMMONSE":"CommonSE","PARENTNAPS":"ParentNAPS","COMMONNAPS":"CommonNAPS","TOTALOPERATINGREYCP":"TotalOperatingReYCP","OPERATINGREVENUEYCP":"OperatingRevenueYCP","SALESREVENUEYCP":"SalesRevenueYCP","SETOPARENTLY":"SEToParentLY","COMMONSELY":"CommonSELY","PARENTNAPSLY":"ParentNAPSLY","COMMONNAPSLY":"CommonNAPSLY","TOTALOPERATINGREYOY":"TotalOperatingReYOY","OPERATINGREYOY":"OperatingReYOY","SALESREVENUEYOY":"SalesRevenueYOY","SETOPARENTTOBOY":"SEToParentToBOY","COMMONSETOBOY":"CommonSEToBOY","ROENINCREASE":"ROENIncrease","ROEINCREASE":"ROEIncrease","WROEINCREASE":"WROEIncrease","ROECUTINCREASE":"ROECutIncrease","WROECUTINCREASE":"WROECutIncrease","PARENTNAPSTOBOY":"ParentNAPSToBOY","COMMONNAPSTOBOY":"CommonNAPSToBOY"},"LC_FinancialExpense":{"COMPANYCODE":"CompanyCode","ENDDATE":"EndDate","INFOSOURCE":"InfoSource","INTERESTEXPENSE":"InterestExpense","CAPITALOCCUPATIONEXPENSE":"CapitalOccupationExpense","INTERESTEXPENSEOFDISCOUNT":"InterestExpenseOfDiscount","INTERESTEXPENSECAPITALIZED":"InterestExpenseCapitalized","INTERESTINCOME":"InterestIncome","CAPITALOCCUPATIONINCOME":"CapitalOccupationIncome","INTERESTSUBSIDYINCOME":"InterestSubsidyIncome","EXCHANGELOSS":"ExchangeLoss","EXCHANGELOSSCAPITALIZED":"ExchangeLossCapitalized","EXCHANGEINCOME":"ExchangeIncome","CASHDISCOUNT":"CashDiscount","OTHERFINANCIALINCOME":"OtherFinancialIncome","COMMISSION":"Commission","SECURITYEXPENSE":"SecurityExpense","OTHERFINANCIALEXPENSE":"OtherFinancialExpense","TOTAL":"Total","IFADJUSTED":"IfAdjusted","IFMERGED":"IfMerged","CHANGEPUBLDATE":"ChangePublDate","NETINTERESTEXPENSE":"NetInterestExpense","EXCHANGEPROLOSS":"ExchangeProLoss"},"LC_FixedAssetsDepreciation":{"COMPANYCODE":"CompanyCode","ENDDATE":"EndDate","INFOSOURCE":"InfoSource","MARK":"Mark","FIXEDASSETNAME":"FixedAssetName","FIXEDASSETTYPE":"FixedAssetType","FIXEDASSETNO":"FixedAssetNo","OPENINGORIGINALCOST":"OpeningOriginalCost","CURRENTINCREASEOC":"CurrentIncreaseOC","CURRENTDECREASEOC":"CurrentDecreaseOC","ENDINGORIGINALCOST":"EndingOriginalCost","OPENINGACCUDEPRECIATION":"OpeningAccuDepreciation","CURRENTINCREASEAD":"CurrentIncreaseAD","CURRENTDECREASEAD":"CurrentDecreaseAD","ENDINGACCUDEPRECIATION":"EndingAccuDepreciation","OPENINGDEPRERESERVES":"OpeningDepreReserves","CURRENTINCREASEDR":"CurrentIncreaseDR","CURRENTDECREASEDR":"CurrentDecreaseDR","ENDINGDEPRERESERVES":"EndingDepreReserves","OPENINGBOOKVALUE":"OpeningBookValue","CURRENTINCREASEBV":"CurrentIncreaseBV","CURRENTDECREASEBV":"CurrentDecreaseBV","ENDINGBOOKVALUE":"EndingBookValue","REMARKS":"Remarks","UPDATETIME":"UpdateTime","OPENINGNETVALUE":"OpeningNetValue","CURRENTINCREASENV":"CurrentIncreaseNV","CURRENTDECREASENV":"CurrentDecreaseNV","ENDINGNETVALUE":"EndingNetValue"},"LC_FreeFloat":{"INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","CHANGEDATE":"ChangeDate","CHANGETYPE":"ChangeType","IFCOMPBHV":"IfCompBhv","TOTALASHARE":"TotalAShare","AFLOATS":"AFloats","INACTIVEFLOATS":"InactiveFloats","GOVINACTFLOATS":"GovInactFloats","NONGOVINACTFLOATS":"NonGovInactFLoats","FORGNINACTFLOATS":"ForgnInactFloats","NATURPERSNINACTFLOATS":"NaturPersnInactFloats","OTHRSHARHLDINACTFLOATS":"OthrSharHldInactFloats","FREEFLOATS":"FreeFloats","FREEFLOATRATIO":"FreeFloatRatio","ADJFREEFLOATRATIO":"AdjFreeFloatRatio","ADJFREEFLOATS":"AdjFreeFloats","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"LC_IncomeStatementPSCN":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ENDDATE":"EndDate","IFMERGED":"IfMerged","DATETYPE":"DateType","INFOSOURCE":"InfoSource","INFOSOURCECODE":"InfoSourceCode","ITEMCATEGORY":"ItemCategory","ITEMCODE":"ItemCode","ITEMNAME":"ItemName","CURRENCYCODE":"CurrencyCode","LASTSUM":"LastSum","THISPERIODACCOUNT":"ThisPeriodAccount","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"LC_IndexBasicInfo":{"INDEXCODE":"IndexCode","INDEXTYPE":"IndexType","COMPONENTTYPE":"ComponentType","INDUSTRYSTANDARD":"IndustryStandard","INDUSTRYTYPE":"IndustryType","PUBORGCODE":"PubOrgCode","PUBORGNAME":"PubOrgName","CREATINDEXORGCODE":"CreatIndexOrgCode","CREATINDEXORGNAME":"CreatIndexOrgName","PUBDATE":"PubDate","BASEDATE":"BaseDate","BASEPOINT":"BasePoint","WAMETHOD":"WAMethod","COMPONENTSUM":"ComponentSum","COMPONENTADPERIOD":"ComponentAdPeriod","INDEXREMARK":"IndexRemark","ENDDATE":"EndDate","INDEXPRICETYPE":"IndexPriceType","INDEXDESIGNTYPE":"IndexDesignType","RELATIONSHIP":"Relationship","RELAMAININDEXCODE":"RelaMainIndexCode","SECUMARKET":"SecuMarket","CURRENCYCODE":"CurrencyCode","INDEXABSTRACT":"IndexAbstract","RELAMAINCODE":"RelaMainCode","PUBINDEXTYPE":"PubIndexType","INDEXSERIES":"IndexSeries"},"LC_IndexComponent":{"INDEXINNERCODE":"IndexInnerCode","SECUINNERCODE":"SecuInnerCode","INDATE":"InDate","OUTDATE":"OutDate","FLAG":"Flag","SECUMARKET":"SecuMarket"},"LC_IndexComponentsWeight":{"INDEXCODE":"IndexCode","INNERCODE":"InnerCode","INFOSOURCE":"InfoSource","ENDDATE":"EndDate","WEIGHT":"Weight","UPDATETIME":"UpdateTime"},"LC_IndexDerivative":{"INDEXCODE":"IndexCode","TRADINGDAY":"TradingDay","TOTALMV":"TotalMV","DIVIDENDRATIO":"DividendRatio","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","NEGOTIABLEMV":"NegotiableMV","PE_TTM_EXNEG":"PE_TTM_ExNeg","PE_LYR_EXNEG":"PE_LYR_ExNeg","PB_LF_EXNEG":"PB_LF_ExNeg","PB_MRQ_EXNEG":"PB_MRQ_ExNeg","PCF_LYR_EXNEG":"PCF_LYR_ExNeg","PCF_TTM_EXNEG":"PCF_TTM_ExNeg","LOSSNC":"LossNC","INDEXNC":"IndexNC","FREEFLOATMV":"FreeFloatMV","DIVIDENDRATIOLYR":"DividendRatioLYR","DIVIDENDRATIOLYR2":"DividendRatioLYR2","DIVIDENDRATIO2":"DividendRatio2","RISKPREMIUM":"RiskPremium","RISKPREMIUM_DIVLYR":"RiskPremium_DivLYR","RISKPREMIUM_DIV":"RiskPremium_Div","RISKPREMIUM1":"RiskPremium1","RISKPREMIUM_DIVLYR1":"RiskPremium_DivLYR1","RISKPREMIUM_DIV1":"RiskPremium_Div1"},"LC_IntAssetsDetail":{"INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCECODE":"InfoSourceCode","ENDDATE":"EndDate","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","EXPENSEDRDINPUT":"ExpensedRDInput","CAPITALIZEDRDINPUT":"CapitalizedRDInput","TOTALRDINPUT":"TotalRDInput","RDINPUTRATIO":"RDInputRatio","CAPITALIZEDRDINPUTR":"CapitalizedRDInputR","RDSTAFFNUM":"RDStaffNum","RDSTAFFNUMRATIO":"RDStaffNumRatio","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","CORETECHNICALSTAFFNUM":"CoreTechnicalStaffNum","CORETECHNICALSTAFFR":"CoreTechnicalStaffR","CORETECHNOLOGYOUTPUT":"CoreTechnologyOutput","CORETECHNOLOGYOUTPUTR":"CoreTechnologyOutputR"},"LC_IntangibleAsset":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","TYPE":"Type","NAME":"Name","OWNERSHIP":"Ownership","ACQUIRINGORUSINGWAYS":"AcquiringOrUsingWays","STATEMENTS":"Statements"},"LC_IntangibleAssetNew":{"COMPANYCODE":"CompanyCode","ENDDATE":"EndDate","INFOSOURCE":"InfoSource","MARK":"Mark","ITEMNAME":"ItemName","ITEMCODE":"ItemCode","INITIALVALUE":"InitialValue","OPENINGBALANCE":"OpeningBalance","CALCULATINGSUMSTART":"CalculatingSumStart","CURRENTINCREASE":"CurrentIncrease","INCREASEBYMA":"IncreaseByMA","INCREASEBYWRITEBACK":"IncreaseByWriteBack","INCREASEBYOTHERWAY":"IncreaseByOtherWay","CURRENTDECREASE":"CurrentDecrease","DECREASEBYTRANSFERREDOUT":"DecreaseByTransferredOut","DECREASEBYAMORTIZATION":"DecreaseByAmortization","DECREASEBYOTHERWAY":"DecreaseByOtherWay","ENDINGBALANCE":"EndingBalance","CALCULATINGSUMEND":"CalculatingSumEnd","ACCUMULATEDAMORTIZATION":"AccumulatedAmortization","RESIDUALAMORTIZATIONTERM":"ResidualAmortizationTerm","GETWAY":"GetWay","REMARKS":"Remarks","UPDATETIME":"UpdateTime"},"LC_LeaderPosition":{"COMPANYCODE":"CompanyCode","LEADERNAME":"LeaderName","BIRTHYM":"BirthYM","POSITION":"Position","POSITIONCODE":"PositionCode","POSITIONTYPE":"PositionType","BEGINNINGDATE":"BeginningDate","ENDDATE":"EndDate","CHANGEREASON":"ChangeReason","CHANGETYPE":"ChangeType","IFPOSITION":"IfPosition","UPDATETIME":"UpdateTime","BIRTHYMINFO":"BirthYMInfo","CANDIDACYDATE":"CandidacyDate","PERSONALCODE":"PersonalCode"},"LC_MainOperIncome":{"COMPANYCODE":"CompanyCode","ENDDATE":"EndDate","DATETYPE":"DateType","INFOSOURCE":"InfoSource","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","CLASSIFICATION":"Classification","PROJECT":"Project","INDUSTRY":"Industry","REGIONANDBUSINESS":"RegionAndBusiness","MAINOPERINCOME":"MainOperIncome","MAINOPERCOST":"MainOperCost","MAINOPERPROFIT":"MainOperProfit","MAINOPERINCOMEFORMERYEAR":"MainOperIncomeFormerYear","MAINOPERCOSTFORMERYEAR":"MainOperCostFormerYear","MAINOPERPROFITFORMERYEAR":"MainOperProfitFormerYear","MAININCOMEGROWRATEYOY":"MainIncomeGrowRateYOY","MAINICOSTGROWRATEYOY":"MainICostGrowRateYOY","MAINPROFITGROWRATEYOY":"MainProfitGrowRateYOY","GROSSPROFIT":"GrossProfit","GROSSPROFITYOY":"GrossProfitYOY","INSERTTIME":"InsertTime","INFOPUBLDATE":"InfoPublDate","INFOSOURCECODE":"InfoSourceCode","CURRENCYUNIT":"CurrencyUnit","PARENTNAME":"ParentName","GROSSPROFITFORMERYEAR":"GrossProfitFormerYear","GROSSPROFITINCREASE":"GrossProfitIncrease"},"LC_MainSHListNew":{"COMPANYCODE":"CompanyCode","ENDDATE":"EndDate","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","INFOTYPECODE":"InfoTypeCode","SHNO":"SHNo","SHSERIAL":"SHSerial","SHLIST":"SHList","SHKIND":"SHKind","SHTYPECODE":"SHTypeCode","SHTYPE":"SHType","SECUCOBELONGEDCODE":"SecuCoBelongedCode","SECUCOBELONGEDNAME":"SecuCoBelongedName","SECUCODE":"SecuCode","SECUABBR":"SecuAbbr","HOLDSUM":"HoldSum","PCTOFTOTALSHARES":"PCTOfTotalShares","RESTRAINEDTSHARE":"RestrainedTShare","UNSTINTEDTSHARE":"UnstintedTShare","HOLDSUMCHANGE":"HoldSumChange","HOLDSUMCHANGERATE":"HoldSumChangeRate","HOLDASHARESUM":"HoldAShareSum","PCTOFFLOATSHARES":"PCTOfFloatShares","HOLDBSHARESUM":"HoldBShareSum","HOLDHSHARESUM":"HoldHShareSum","HOLDOTHTERSHARESUM":"HoldOthterShareSum","SHARECHARACTERSTATEMENT":"ShareCharacterStatement","PLEDGEINVOLVEDSUM":"PledgeInvolvedSum","FREEZEINVOLVEDSUM":"FreezeInvolvedSum","PFSTATEMENT":"PFStatement","CONNECTIONRELATION":"ConnectionRelation","CONNECTIONSTATEMENT":"ConnectionStatement","ACTINCONCERTSTATEMENT":"ActInConcertStatement","NOTES":"Notes","SECUINNERCODE":"SecuInnerCode","SHKINDCODE":"SHKindCode","SHATTRIBUTE":"SHAttribute","RESTRAINEDASHARE":"RestrainedAShare","UNSTINTEDASHARE":"UnstintedAShare","HOLDSHAREASUM":"HoldShareASum","RESTRAINEDSHAREA":"RestrainedShareA","UNSTINTEDSHAREA":"UnstintedShareA","HOLDSHAREBSUM":"HoldShareBSum","RESTRAINEDSHAREB":"RestrainedShareB","UNSTINTEDSHAREB":"UnstintedShareB","HOLDSHARECSUM":"HoldShareCSum","HOLDSHAREDSUM":"HoldShareDSum","HOLDOTHERCOMSHARESUM":"HoldOtherComShareSum","REFINANCELOANSHARE":"RefinanceLoanShare","INSERTTIME":"InsertTime","HOLDCHANGETYPE":"HoldChangeType","PREFSHAREWITHVOTRIGHT":"PrefShareWithVotRight","VOTINGRIGHTSVOL":"VotingRightsVol","VOTINGRIGHTSRATIO":"VotingRightsRatio","SPECIALVOTINGRIGHTSVOL":"SpecialVotingRightsVol","PCTOFNRSHARES":"PCTOfNRShares"},"LC_PerformanceForecast":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ENDDATE":"EndDate","FORCASTTYPE":"ForcastType","FORCASTREASON":"ForcastReason","RESULTSTATEMENT":"ResultStatement","FORCASTCONTENT":"ForcastContent","EGROWTHRATEFLOOR":"EGrowthRateFloor","EGROWTHRATECEILING":"EGrowthRateCeiling","EEARNINGFLOOR":"EEarningFloor","EEARNINGCEILING":"EEarningCeiling","EPROFITFLOOR":"EProfitFloor","EPROFITCEILING":"EProfitCeiling","EEPSFLOOR":"EEPSFloor","EEPSCEILING":"EEPSCeiling","FORECASTOBJECT":"ForecastObject","NPYOYCONSISTENTFORECAST":"NPYOYConsistentForecast","EGROWRATEFLOORC":"EGrowRateFloorC","EGROWTHRATECEILC":"EGrowthRateCeilC","LASTPROFIT":"LastProfit","LASTEARNING":"LastEarning","LASTEPS":"LastEPS","INSERTTIME":"InsertTime","ANNOUNCEMENTTAG":"AnnouncementTag","EVALUEFLOOR":"EValueFloor","EVALUECEILING":"EValueCeiling"},"LC_RewardStat":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","ENDDATE":"EndDate","TOTALYEARPAY":"TotalYearPay","NUMPAYMANAGERS":"NumPayManagers","HIGH3DIRECTORS":"High3Directors","HIGH3MANAGERS":"High3Managers","TOTALINDESUPEYEARPAY":"TotalIndeSupeYearPay","STATEMENT":"Statement","TOTALINDESUBSIDY":"TotalIndeSubsidy"},"LC_SHNumber":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","ENDDATE":"EndDate","SHNUM":"SHNum","AVERAGEHOLDSUM":"AverageHoldSum","ASHNUM":"ASHNum","AAVERAGEHOLDSUM":"AAverageHoldSum","BSHNUM":"BSHNum","BAVERAGEHOLDSUM":"BAverageHoldSum","HSHNUM":"HSHNum","HAVERAGEHOLDSUM":"HAverageHoldSum","STAFFSHNUM":"StaffSHNum","HOLDPROPORTIONPACCOUNT":"HoldProportionPAccount","PROPORTIONCHANGE":"ProportionChange","AVGHOLDSUMGRQUARTER":"AvgHoldSumGRQuarter","PROPORTIONGRQUARTER":"ProportionGRQuarter","AVGHOLDSUMGRHALFAYEAR":"AvgHoldSumGRHalfAYear","PROPORTIONGRHALFAYEAR":"ProportionGRHalfAYear","AHOLDPROPORTIONPACCOUNT":"AHoldProportionPAccount","APROPORTIONCHANGE":"AProportionChange","AAVGHOLDSUMGRQUARTER":"AAvgHoldSumGRQuarter","APROPORTIONGRQUARTER":"AProportionGRQuarter","AAVGHOLDSUMGRHALFAYEAR":"AAvgHoldSumGRHalfAYear","APROPORTIONGRHALFAYEAR":"AProportionGRHalfAYear","AFAVERAGEHOLDSUM":"AFAverageHoldSum","AFHOLDPROPORTIONPACCOUNT":"AFHoldProportionPAccount","AFPROPORTIONCHANGE":"AFProportionChange","AFAVGHOLDSUMGRQUARTER":"AFAvgHoldSumGRQuarter","AFPROPORTIONGRQUARTER":"AFProportionGRQuarter","AFAVGHOLDSUMGRHALFAYEAR":"AFAvgHoldSumGRHalfAYear","AFPROPORTIONGRHALFAYEAR":"AFProportionGRHalfAYear","BHOLDPROPORTIONPACCOUNT":"BHoldProportionPAccount","BPROPORTIONCHANGE":"BProportionChange","BAVGHOLDSUMGRQUARTER":"BAvgHoldSumGRQuarter","BPROPORTIONGRQUARTER":"BProportionGRQuarter","BAVGHOLDSUMGRHALFAYEAR":"BAvgHoldSumGRHalfAYear","BPROPORTIONGRHALFAYEAR":"BProportionGRHalfAYear","HHOLDPROPORTIONPACCOUNT":"HHoldProportionPAccount","HPROPORTIONCHANGE":"HProportionChange","HAVGHOLDSUMGRQUARTER":"HAvgHoldSumGRQuarter","HPROPORTIONGRQUARTER":"HProportionGRQuarter","HAVGHOLDSUMGRHALFAYEAR":"HAvgHoldSumGRHalfAYear","HPROPORTIONGRHALFAYEAR":"HProportionGRHalfAYear","AFHOLDPROPTA":"AFHoldPropTA","CDRSHNUM":"CDRSHNum","CDRAVERAGEHOLDSUM":"CDRAverageHoldSum","CDRHOLDPROPPACCOUNT":"CDRHoldPropPAccount","CDRPROPORTIONCHANGE":"CDRProportionChange","CDRAVGHOLDSUMGRQTR":"CDRAvgHoldSumGRQtr","CDRPROPGRQUARTER":"CDRPropGRQuarter","CDRAVGHOLDSUMGRHALFAY":"CDRAvgHoldSumGRHalfAY","CDRPROPGRHALFAYEAR":"CDRPropGRHalfAYear","CDRFAVERAGEHOLDSUM":"CDRFAverageHoldSum","CDRFHOLDPROPPACCOUNT":"CDRFHoldPropPAccount","CDRFPROPORTIONCHANGE":"CDRFProportionChange","CDRFAVGHOLDSUMGRQTR":"CDRFAvgHoldSumGRQtr","CDRFPROPGRQUARTER":"CDRFPropGRQuarter","CDRFAVGHOLDSUMGRHALFAY":"CDRFAvgHoldSumGRHalfAY","CDRFPROPGRHALFAYEAR":"CDRFPropGRHalfAYear","NUMAPPROXIMARK":"NumApproxiMark"},"LC_STIBBalanceSheetPS":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ENDDATE":"EndDate","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","INFOSOURCECODE":"InfoSourceCode","ITEMCATEGORY":"ItemCategory","PROJECTNAME":"ProjectName","ITEMTYPE":"ItemType","OPENINGBALANCE":"OpeningBalance","CALCULATINGSUMSTART":"CalculatingSumStart","CURRENTINCREASE":"CurrentIncrease","INCREASEBYMA":"IncreaseByMA","INCREASEBYWRITEBACK":"IncreaseByWriteBack","INCREASEBYOTHERWAY":"IncreaseByOtherWay","CURRENTDECREASE":"CurrentDecrease","DECREASEBYTRAOUT":"DecreaseByTraOut","DECREASEBYAMORTIZATION":"DecreaseByAmortization","DECREASEBYOTHERWAY":"DecreaseByOtherWay","ENDINGBALANCE":"EndingBalance","CALCULATINGSUMEND":"CalculatingSumEnd","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"LC_STIBIncomeStatePS":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ENDDATE":"EndDate","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","INFOSOURCECODE":"InfoSourceCode","ITEMCATEGORY":"ItemCategory","PROJECTNAME":"ProjectName","ITEMTYPE":"ItemType","AMOUNTFORRELATIONS":"AmountForRelations","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"LC_STIBOpTradInfo":{"INNERCODE":"InnerCode","INFOSOURCE":"InfoSource","ABNORMALTYPE":"AbnormalType","ABNORMALTYPEDES":"AbnormalTypeDes","TRADINGDAY":"TradingDay","TURNOVERVOLUME":"TurnoverVolume","TURNOVERVALUE":"TurnoverValue","ABNORMALVALUE":"AbnormalValue","NETBUYSUM":"NetBuySum","TOTALBUYSUM":"TotalBuySum","TOTALSALESUM":"TotalSaleSum","UPDATETIME":"UpdateTime","INSERTTIME":"InsertTime","TRADINGSTARTDATE":"TradingStartDate"},"LC_ShareStru":{"COMPANYCODE":"CompanyCode","INFOSOURCE":"InfoSource","ENDDATE":"EndDate","NONLISTEDSHARES":"NonListedShares","PROMOTERSHARES":"PromoterShares","STATESHARES":"StateShares","DLEGALPERSONSHARES":"DLegalPersonShares","FLEGALPERSONSHARES":"FLegalPersonShares","OTHERPROMOTERSHARES":"OtherPromoterShares","RAISEDLPSHARES":"RaisedLPShares","NATURALPERSONHOLDLPSHARES":"NaturalPersonHoldLPShares","STAFFSHARES":"StaffShares","RIGHTSISSUETRANSFERRED":"RightsIssueTransferred","PREFERREDANDOTHERSHARES":"PreferredAndOtherShares","PREFERREDSHARES":"PreferredShares","FLOATSHARE":"FloatShare","AFLOATS":"AFloats","AFLOATLISTED":"AFloatListed","MANAGEMENTSHARES":"ManagementShares","STATEGICINVESTORSHARES":"StategicInvestorShares","COMMONLPSHARES":"CommonLPShares","MUTUALFUNDSHARES":"MutualFundShares","ADDITIONALISSUEUNLISTED":"AdditionalIssueUnlisted","RIGHTSISSUEUNLISTED":"RightsIssueUnlisted","BSHARES":"Bshares","HSHARES":"Hshares","SSHARES":"Sshares","NSHARES":"Nshares","OTHERFLOATSHARES":"OtherFloatShares","TOTALSHARES":"TotalShares","CHANGETYPE":"ChangeType","CHANGEREASON":"ChangeReason","SLEGALPERSONSHARES":"SLegalPersonShares","RAISEDSLPSHARES":"RaisedSLPShares","OTHERAFLOATSHARES":"OtherAFloatShares","RESTRICTEDAFLOATSHARES":"RestrictedAFloatShares","RESTRINCTSTAFFSHARES":"RestrinctStaffShares","NONLISTEDBSHARES":"NonListedBShares","INFOPUBLDATE":"InfoPublDate","RESTRICTEDSHARES":"RestrictedShares","STATEHOLDING":"StateHolding","SLEGALPERSONHOLDING":"SLegalPersonHolding","OTHERDCAPITALHOLDING":"OtherDCapitalHolding","DLEGALPERSONHOLDING":"DLegalPersonHolding","DNATURALPERSONHOLDING":"DNaturalPersonHolding","FOREIGNHOLDING":"ForeignHolding","FLEGALPERSONHOLDING":"FLegalPersonHolding","FNATURALPERSONHOLDING":"FNaturalPersonHolding","OTHERRESTRICTEDSHARES":"OtherRestrictedShares","RESTRICTEDBFLOATSHARES":"RestrictedBFloatShares","PERVALUE":"PerValue","ASHARES":"Ashares","NONRESTRICTEDSHARES":"NonRestrictedShares","BSHARESTOTAL":"BsharesTotal","LISTEDBSHARES":"ListedBShares","NONLISTEDRESTRICTEDBSHARES":"NonListedRestrictedBShares","FOREIGNHOLDINGASHARES":"ForeignHoldingAshares","RESTRICTEDASHARES":"RestrictedAShares","OTHERFNONLISTEDSHARES":"OtherFNonListedShares","NONRESISHARESJY":"NonResiSharesJY","RESTRICTASHAREP":"RestrictAShareP","SRUNLISTEDSHARE":"SRUnlistedShare","NONRESIBSHARES":"NonResiBShares","DSHARES":"Dshares","GDRSHARES":"GDRshares","PARVALUECURRENCYUNIT":"ParValueCurrencyUnit","INSERTTIME":"InsertTime","NONRESTRICTEDHSHARES":"NonRestrictedHShares","RESTRICTEDHSHARES":"RestrictedHShares","OUNLISTEDSHARES":"OUnListedShares","OTHERNONLISTEDSHARES":"OtherNonListedShares"},"LC_SpecialTrade":{"INNERCODE":"InnerCode","INFOPUBLDATE":"InfoPublDate","SECURITYABBR":"SecurityAbbr","SPECIALTRADETYPE":"SpecialTradeType","SPECIALTRADETIME":"SpecialTradeTime","SPECIALTRADEEXPLAIN":"SpecialTradeExplain","SPECIALTRADEREASON":"SpecialTradeReason","INSERTTIME":"InsertTime"},"LC_StockHoldingSt":{"INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","ENDDATE":"EndDate","INFOSOURCE":"InfoSource","INSTITUTIONSHOLDINGS":"InstitutionsHoldings","FUNDSHOLDINGS":"FundsHoldings","SECURITIESCORPSHOLDINGS":"SecuritiesCorpsHoldings","FINANCINGPRODUCTSHOLDINGS":"FinancingProductsHoldings","QFIIHOLDINGS":"QFIIHoldings","INSURANCECORPSHOLDINGS":"InsuranceCorpsHoldings","SOCIALSECURITYFUNDHOLD":"SocialSecurityFundHold","ENTERPRISEANNUITIESHOLD":"EnterpriseAnnuitiesHold","TRUSTCOMPANIESHOLDINGS":"TrustCompaniesHoldings","FINANCECOMPANIESHOLDINGS":"FinanceCompaniesHoldings","OTHERINSTITUTIONHOLDINGS":"OtherInstitutionHoldings","INSTITUTIONSHOLDPROP":"InstitutionsHoldProp","FUNDSHOLDPROP":"FundsHoldProp","SECURITIESCORPSHOLDPROP":"SecuritiesCorpsHoldProp","FINANCINGPRODUCTSHOLDPROP":"FinancingProductsHoldProp","QFIIHOLDPROP":"QFIIHoldProp","INSURANCECORPSHOLDPROP":"InsuranceCorpsHoldProp","SOCIALSECUFUNDHOLDPROP":"SocialSecuFundHoldProp","CORPANNUITIESHOLDPROP":"CorpAnnuitiesHoldProp","TRUSTCOMPANIESHOLDPROP":"TrustCompaniesHoldProp","FINANCECOMPANIESHOLDPROP":"FinanceCompaniesHoldProp","OTHERINSTITUTIONHOLDPROP":"OtherInstitutionHoldProp","INSTITUTIONSHOLDINGSA":"InstitutionsHoldingsA","FUNDSHOLDINGSA":"FundsHoldingsA","SECURITIESCORPSHOLDINGSA":"SecuritiesCorpsHoldingsA","FINANCEPRODUCTSHOLDINGSA":"FinanceProductsHoldingsA","QFIIHOLDINGSA":"QFIIHoldingsA","INSURANCECORPSHOLDINGSA":"InsuranceCorpsHoldingsA","SOCIALSECURITYFUNDHOLDA":"SocialSecurityFundHoldA","ENTERPRISEANNUITIESHOLDA":"EnterpriseAnnuitiesHoldA","TRUSTCOMPANIESHOLDINGSA":"TrustCompaniesHoldingsA","FINANCECOMPHOLDINGSA":"FinanceCompHoldingsA","OTHERINSTIHOLDINGSA":"OtherInstiHoldingsA","INSTITUTIONSHOLDPROPA":"InstitutionsHoldPropA","FUNDSHOLDPROPA":"FundsHoldPropA","SECURITIESCORPSHOLDPROPA":"SecuritiesCorpsHoldPropA","FINANCEPRODUCTSHOLDPROPA":"FinanceProductsHoldPropA","QFIIHOLDPROPA":"QFIIHoldPropA","INSURANCECORPSHOLDPROPA":"InsuranceCorpsHoldPropA","SOCIALSECUFUNDHOLDPROPA":"SocialSecuFundHoldPropA","CORPANNUITIESHOLDPROPA":"CorpAnnuitiesHoldPropA","TRUSTCOMPANIESHOLDPROPA":"TrustCompaniesHoldPropA","FINANCECOMPHOLDPROPA":"FinanceCompHoldPropA","OTHERINSTIHOLDPROPA":"OtherInstiHoldPropA","INSTITUTIONSHOLDINGST":"InstitutionsHoldingsT","FUNDSHOLDINGST":"FundsHoldingsT","SECURITIESCORPSHOLDINGST":"SecuritiesCorpsHoldingsT","FINANCEPRODUCTSHOLDINGST":"FinanceProductsHoldingsT","QFIIHOLDINGST":"QFIIHoldingsT","INSURANCECORPSHOLDINGST":"InsuranceCorpsHoldingsT","SOCIALSECURITYFUNDHOLDT":"SocialSecurityFundHoldT","ENTERPRISEANNUITIESHOLDT":"EnterpriseAnnuitiesHoldT","TRUSTCOMPANIESHOLDINGST":"TrustCompaniesHoldingsT","FINANCECOMPHOLDINGST":"FinanceCompHoldingsT","OTHERINSTIHOLDINGST":"OtherInstiHoldingsT","INSTITUTIONSHOLDPROPT":"InstitutionsHoldPropT","FUNDSHOLDPROPT":"FundsHoldPropT","SECURITIESCORPSHOLDPROPT":"SecuritiesCorpsHoldPropT","FINANCEPRODUCTSHOLDPROPT":"FinanceProductsHoldPropT","QFIIHOLDPROPT":"QFIIHoldPropT","INSURANCECORPSHOLDPROPT":"InsuranceCorpsHoldPropT","SOCIALSECUFUNDHOLDPROPT":"SocialSecuFundHoldPropT","CORPANNUITIESHOLDPROPT":"CorpAnnuitiesHoldPropT","TRUSTCOMPANIESHOLDPROPT":"TrustCompaniesHoldPropT","FINANCECOMPHOLDPROPT":"FinanceCompHoldPropT","OTHERINSTIHOLDPROPT":"OtherInstiHoldPropT","TOP10STOCKHOLDERSAMOUNT":"Top10StockholdersAmount","TOP10STOCKHOLDERSPROP":"Top10StockholdersProp","TOP10NRSTOCKHOLDERSAMOUNT":"Top10NRStockholdersAmount","TOP10NRHOLDERSAMOUNTTONRS":"Top10NRHoldersAmountToNRS","TOP10NRHOLDERSAMOUNTTOTS":"Top10NRHoldersAmountToTS","NRAFROMTOP10NRHOLDERS":"NRAFromTop10NRHolders","NRAFROMTOP10TONRA":"NRAFromTop10ToNRA","UPDATETIME":"UpdateTime","INSTIHOLDTNUM":"InstiHoldTNum","INSTIHOLDANUM":"InstiHoldANum","INSTIHOLDNUM":"InstiHoldNum","FUNDSHOLDINGSTNUM":"FundsHoldingsTNum","SECUCORPSHOLDTNUM":"SecuCorpsHoldTNum","SECUCORPSHOLDANUM":"SecuCorpsHoldANum","SECUCORPSHOLDNUM":"SecuCorpsHoldNum","FINPRODUCTSHOLDTNUM":"FinProductsHoldTNum","FINPRODUCTSHOLDANUM":"FinProductsHoldANum","FINPRODUCTSHOLDNUM":"FinProductsHoldNum","QFIIHOLDTNUMBER":"QFIIHoldTNumber","QFIIHOLDANUM":"QFIIHoldANum","QFIIHOLDINGSNUM":"QFIIHoldingsNum","INSURCORPSHOLDTNUM":"InsurCorpsHoldTNum","INSURCORPSHOLDANUM":"InsurCorpsHoldANum","INSURCORPSHOLDNUM":"InsurCorpsHoldNum","SOCIALSECUFUNDHOLDTN":"SocialSecuFundHoldTN","SOCIALSECUFUNDHOLDAN":"SocialSecuFundHoldAN","SOCIALSECUFUNDHOLDN":"SocialSecuFundHoldN","ENTANNUITIESHOLDTNUM":"EntAnnuitiesHoldTNum","ENTANNUITIESHOLDANUM":"EntAnnuitiesHoldANum","ENTANNUITIESHOLDNUM":"EntAnnuitiesHoldNum","TRUSTCOHOLDTNUM":"TrustCoHoldTNum","TRUSTCOHOLDANUM":"TrustCoHoldANum","TRUSTCOHOLDNUM":"TrustCoHoldNum","FINANCECOHOLDTNUM":"FinanceCoHoldTNum","FINANCECOHOLDANUM":"FinanceCoHoldANum","FINANCECOHOLDNUM":"FinanceCoHoldNum","OTHERINSTIHOLDTNUM":"OtherInstiHoldTNum","OTHERINSTIHOLDANUM":"OtherInstiHoldANum","OTHERINSTIHOLDNUM":"OtherInstiHoldNum","INSERTTIME":"InsertTime","STATDATE":"StatDate","PRIVFUNDHOLDINGS":"PrivFundHoldings","BANKHOLDINGS":"BankHoldings","FOREIGNINSTHOLDINGS":"ForeignInstHoldings","PRIVFUNDHOLDPROP":"PrivFundHoldProp","BANKHOLDPROP":"BankHoldProp","FOREIGNINSTHOLDPROP":"ForeignInstHoldProp","PRIVFUNDHOLDNUM":"PrivFundHoldNum","BANKHOLDNUM":"BankHoldNum","FOREIGNINSTHOLDNUM":"ForeignInstHoldNum","PRIVFUNDHOLDINGSA":"PrivFundHoldingsA","BANKHOLDINGSA":"BankHoldingsA","FOREIGNINSTHOLDINGSA":"ForeignInstHoldingsA","PRIVFUNDHOLDPROPA":"PrivFundHoldPropA","BANKHOLDPROPA":"BankHoldPropA","FOREIGNINSTHOLDPROPA":"ForeignInstHoldPropA","FUNDSHOLDINGSANUM":"FundsHoldingsANum","PRIVFUNDHOLDANUM":"PrivFundHoldANum","BANKHOLDANUM":"BankHoldANum","FOREIGNINSTHOLDANUM":"ForeignInstHoldANum","PRIVFUNDHOLDINGST":"PrivFundHoldingsT","BANKHOLDINGST":"BankHoldingsT","FOREIGNINSTHOLDINGST":"ForeignInstHoldingsT","PRIVFUNDHOLDPROPT":"PrivFundHoldPropT","BANKHOLDPROPT":"BankHoldPropT","FOREIGNINSTHOLDPROPT":"ForeignInstHoldPropT","PRIVFUNDHOLDTNUM":"PrivFundHoldTNum","BANKHOLDTNUM":"BankHoldTNum","FOREIGNINSTHOLDTNUM":"ForeignInstHoldTNum"},"LC_SuppCustDetail":{"INFOPUBLDATE":"InfoPublDate","COMPANYCODE":"CompanyCode","INFOSOURCE":"InfoSource","INFOSOURCECODE":"InfoSourceCode","ENDDATE":"EndDate","RELATIONTYPE":"RelationType","SERIALNUMBER":"SerialNumber","RELATEDPARTYNAME":"RelatedPartyName","RELATEDPARTYCODE":"RelatedPartyCode","RELATEDPARTYATTRIBUTE":"RelatedPartyAttribute","TARGETNAME":"TargetName","TARGETCODE":"TargetCode","TRADINGVALUE":"TradingValue","RATIO":"Ratio","REMARK":"Remark","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"LC_SuspendResumption":{"INNERCODE":"InnerCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","SUSPENDDATE":"SuspendDate","SUSPENDTIME":"SuspendTime","SUSPENDREASON":"SuspendReason","SUSPENDSTATEMENT":"SuspendStatement","SUSPENDTERM":"SuspendTerm","RESUMPTIONDATE":"ResumptionDate","RESUMPTIONTIME":"ResumptionTime","RESUMPTIONSTATEMENT":"ResumptionStatement","UPDATETIME":"UpdateTime","INSERTTIME":"InsertTime","SUSPENDTYPE":"SuspendType"},"MF_AdjustingFactor":{"INNERCODE":"InnerCode","EXDIVIDATE":"ExDiviDate","GROWTHRATEFACTOR":"GrowthRateFactor","YIELDRATEFACTOR":"YieldRateFactor","REGDATE":"RegDate","REINVESTDATE":"ReinvestDate","REINVESTRATEFACTOR":"ReinvestRateFactor"},"MF_AssetAllocation":{"INNERCODE":"InnerCode","INFOPUBLDATE":"InfoPublDate","REPORTDATE":"ReportDate","ASSETTYPE":"AssetType","MARKETVALUE":"MarketValue","RATIOINTOTALASSET":"RatioInTotalAsset","RATIOINNV":"RatioInNV","ASSETTYPECODE":"AssetTypeCode","INFOSOURCE":"InfoSource","TRANSCODE":"TransCode","INSERTTIME":"InsertTime"},"MF_BondPortifolioDetail":{"INNERCODE":"InnerCode","REPORTDATE":"ReportDate","SERIALNUMBER":"SerialNumber","BONDCODE":"BondCode","HOLDVOLUME":"HoldVolume","MARKETVALUE":"MarketValue","RATIOINNV":"RatioInNV","IFINCONVERTIBLETERM":"IfInConvertibleTerm","INFOPUBLDATE":"InfoPublDate","TRANSCODE":"TransCode","INSERTTIME":"InsertTime"},"MF_Dividend":{"INNERCODE":"InnerCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","ENDDATE":"EndDate","UNITPROFIT":"UnitProfit","UNITRETAINEDPROFIT":"UnitRetainedProfit","IFDISTRIBUTED":"IfDistributed","DIVIDENDRATIOBEFORETAX":"DividendRatioBeforeTax","ACTUALRATIOAFTERTAX":"ActualRatioAfterTax","DIVIDENDSUM":"Dividendsum","REDATE":"ReDate","EXRIGHTDATE":"ExRightDate","EXECUTEDATE":"ExecuteDate","SCHEMEMODIFICATION":"SchemeModification","REINVESTDAY":"ReinvestDay","ACCOUNTDAY":"AccountDay","REDEMPTIONDAY":"RedemptionDay","UNITPROFITYTD":"UnitProfitYTD","DIVIDENDSUMYTD":"DividendSumYTD","DIVIDENDTIMESYTD":"DividendTimesYTD","DIVISUMSINCEINCEPTION":"DiviSumSinceInception","DIVITIMESSINCEINCEPION":"DiviTimesSinceIncepion","EVENTPROCEDURECODE":"EventProcedureCode","EVENTPROCEDURE":"EventProcedure","EXRIGHTDATEEX":"ExRightDateEX","EXRIGHTDATECURBEX":"ExRightDateCurbEX","EXECUTEDATEEX":"ExecuteDateEX","EXECUTEDATECURBEX":"ExecuteDateCurbEX","DISTRIBUTABLEPROFITS":"DistributableProfits","ALLOCATIONVALUE":"AllocationValue","PROFITDISTDATE":"ProfitDistDate","DISTRIBUTEDRANGE":"DistributedRange","TRANSCODE":"TransCode","DIVIDENDIMPLEMENTDATE":"DividendImplementDate","REDATEEX":"ReDateEX"},"MF_FundArchives":{"INNERCODE":"InnerCode","ESTABLISHMENTDATE":"EstablishmentDate","LISTEDDATE":"ListedDate","DURATION":"Duration","STARTDATE":"StartDate","EXPIREDATE":"ExpireDate","MANAGER":"Manager","INVESTADVISORCODE":"InvestAdvisorCode","TRUSTEECODE":"TrusteeCode","WARRANTOR":"Warrantor","TYPE":"Type","INVESTMENTTYPE":"InvestmentType","INVESTSTYLE":"InvestStyle","FOUNDEDSIZE":"FoundedSize","INVESTORIENTATION":"InvestOrientation","INVESTTARGET":"InvestTarget","PERFORMANCEBENCHMARK":"PerformanceBenchMark","PROFITDISTRIBUTIONRULE":"ProfitDistributionRule","INVESTFIELD":"InvestField","BRIEFINTRO":"BriefIntro","APPLYINGCODEFRONT":"ApplyingCodeFront","APPLYINGCODEBACK":"ApplyingCodeBack","GUARANTEEDPERIOD":"GuaranteedPeriod","RISKRETURNCHARACTER":"RiskReturncharacter","LOWESTSUMSUBSCRIBING":"LowestSumSubscribing","LOWESTSUMREDEMPTION":"LowestSumRedemption","LSFRDESCRIPTION":"LSFRDescription","LOWESTSUMFORHOLDING":"LowestSumForHolding","LSFHDESCRIPTION":"LSFHDescription","FUNDNATURE":"FundNature","FUNDTYPECODE":"FundTypeCode","FUNDTYPE":"FundType","CARRYOVERDATE":"CarryOverDate","CARRYOVERDATEREMARK":"CarryOverDateRemark","CARRYOVERTYPE":"CarryOverType","REGINSTCODE":"RegInstCode","SECURITYCODE":"SecurityCode","DELIVERYDAYS":"DeliveryDays","RISKRETURNCODE":"RiskReturnCode","FLOATTYPE":"FloatType","CUSTODYMARKET":"CustodyMarket","OPERATIONPERIOD":"OperationPeriod","OPERATIONPDUNITCODE":"OperationPDUnitCode","OPERATIONPDUNITNAME":"OperationPDUnitName","IFINITIATINGFUND":"IfInitiatingFund","CLASSIFICATIONFUNDTYPE":"ClassificationFundType","AGRBENCHMKRATEOFSHAREA":"AgrBenchmkRateOfShareA","AGRBENCHMKRATEOFSHAREANOTES":"AgrBenchmkRateOfShareANotes","REGULARSHARECONVERSIONNOTES":"RegularShareConversionNotes","NONREGULARSHARECONVERSIONNOTES":"NonRegularShareConversionNotes","EXAPPLYINGMARKET":"ExApplyingMarket","EXAPPLYINGCODE":"ExApplyingCode","EXAPPLYINGABBR":"ExApplyingAbbr","SHAREPROPERTIES":"ShareProperties","STCLEARINGDATE":"StClearingDate","ENCLEARINGDATE":"EnClearingDate","LOWESTSUMSUBLL":"LowestSumSubLL","LOWESTSUMPURLL":"LowestSumPurLL","MAINCODE":"MainCode","EXPROFITDISTRI":"ExProfitDistri","OTCPROFITDISTRI":"OTCProfitDistri","IFFOF":"IfFOF","IFPENSIONTARGET":"IfPensionTarget","PRCONFIRMATIONDATE":"PRconfirmationdate","ESTABLISHMENTDATEII":"EstablishmentDateII","INSERTTIME":"InsertTime","TRANSCODE":"TransCode","LARGEREDEMPTIONRATIO":"LargeRedemptionRatio","LASTOPERATIONDATE":"LastOperationDate","SECUCODE":"SecuCode"},"MF_FundFuturesDetail":{"INNERCODE":"InnerCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","REPORTDATE":"ReportDate","SERIALNUMBER":"SerialNumber","CONTRACTINNERCODE":"ContractInnerCode","FUTEXCHANGECODE":"FutExchangeCode","CONTRACTNAME":"ContractName","CONTRACTTYPE":"ContractType","SHARESNATURE":"SharesNature","SHARESHOLDING":"SharesHolding","MARKETVALUE":"MarketValue","FUTFAIRVALUECHANGE":"FutFairValueChange","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","TRANSCODE":"TransCode"},"MF_FundManagerNew":{"INNERCODE":"InnerCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","PERSONALCODE":"PersonalCode","NAME":"Name","POSTNAME":"PostName","INCUMBENT":"Incumbent","ACCESSIONDATE":"AccessionDate","DIMISSIONDATE":"DimissionDate","MANAGEMENTTIME":"ManagementTime","PERFORMANCE":"Performance","NOTES":"Notes","UPDATETIME":"UpdateTime","SERIALNUMBER":"SerialNumber"},"MF_InvestAdvisorOutline":{"INVESTADVISORCODE":"InvestAdvisorCode","INVESTADVISORNAME":"InvestAdvisorName","INVESTADVISORABBRNAME":"InvestAdvisorAbbrName","LEGALREPR":"LegalRepr","GENERALMANAGER":"GeneralManager","ESTABLISHMENTDATE":"EstablishmentDate","ORGANIZATIONFORM":"OrganizationForm","REGCAPITAL":"RegCapital","REGADDR":"RegAddr","OFFICEADDR":"OfficeAddr","ZIPCODE":"ZipCode","EMAIL":"Email","CONTACTADDR":"ContactAddr","TEL":"Tel","FAX":"Fax","WEBSITE":"WebSite","LINKMAN":"LinkMan","BACKGROUND":"Background","REGION":"Region","SERVICELINE":"ServiceLine","MATURITYENDDATE":"MaturityEndDate","TACODE":"TACode","CSRCCODE":"CSRCCode","REGCAPITALCURRENCY":"RegCapitalCurrency","EMPLOYEENUM":"EmployeeNum"},"MF_KeyStockPortfolio":{"INNERCODE":"InnerCode","REPORTDATE":"ReportDate","SERIALNUMBER":"SerialNumber","STOCKINNERCODE":"StockInnerCode","SHARESHOLDING":"SharesHolding","MARKETVALUE":"MarketValue","RATIOINNV":"RatioInNV","INVESTTYPE":"InvestType","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","CHANGEOFSHARESHOLDING":"ChangeOfSharesHolding","TRANSCODE":"TransCode","INSERTTIME":"InsertTime"},"MF_NetValue":{"INNERCODE":"InnerCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","ENDDATE":"EndDate","UNITNV":"UnitNV","ACCUMULATEDUNITNV":"AccumulatedUnitNV","DAILYPROFIT":"DailyProfit","LATESTWEEKLYYIELD":"LatestWeeklyYield","NVDAILYGROWTHRATE":"NVDailyGrowthRate","NVWEEKLYGROWTHRATE":"NVWeeklyGrowthRate","DISCOUNTRATIO":"DiscountRatio","INVOLVEDDAYS":"InvolvedDays"},"MF_SharesChange":{"INNERCODE":"InnerCode","INFOSOURCE":"InfoSource","STARTDATE":"StartDate","ENDDATE":"EndDate","STATPERIOD":"StatPeriod","STARTSHARES":"StartShares","APPLYINGSHARES":"ApplyingShares","REDEEMSHARES":"RedeemShares","ENDSHARES":"EndShares","FLOATSHARES":"FloatShares","DIVIDENDREINVESTMENT":"DividendReinvestment","SHGIFTIN":"ShgiftIn","SHIFTOUT":"ShiftOut","SHARESCHANGE":"SharesChange","RATEOFSHARESCHANGE":"RateOfSharesChange","IFCOMBINE":"IfCombine","SPLITSHARES":"SplitShares","INFOPUBLDATE":"InfoPublDate","TRANSCODE":"TransCode","INSERTTIME":"InsertTime"},"MF_StockPortfolioDetail":{"INNERCODE":"InnerCode","REPORTDATE":"ReportDate","INVESTTYPE":"InvestType","SERIALNUMBER":"SerialNumber","STOCKINNERCODE":"StockInnerCode","SHARESHOLDING":"SharesHolding","MARKETVALUE":"MarketValue","RATIOINNV":"RatioInNV","INFOPUBLDATE":"InfoPublDate","CHANGEOFSHARESHOLDING":"ChangeOfSharesHolding","TRANSCODE":"TransCode","INSERTTIME":"InsertTime"},"MF_TrusteeOutline":{"TRUSTEECODE":"TrusteeCode","TRUSTEENAME":"TrusteeName","LEGALREPR":"LegalRepr","TRUSTEEFUNCTIONARY":"TrusteeFunctionary","LINKMAN":"LinkMan","ESTABLISHMENTDATE":"EstablishmentDate","ORGANIZATIONFORM":"OrganizationForm","REGCAPITAL":"RegCapital","REGADDR":"RegAddr","OFFICEADDR":"OfficeAddr","ZIPCODE":"ZipCode","WEBSITE":"WebSite","EMAIL":"Email","CONTACTADDR":"ContactAddr","TEL":"Tel","FAX":"Fax","BACKGROUND":"Background"},"MT_TradingStat":{"INFOSOURCE":"InfoSource","TRADINGDAY":"TradingDay","SECUMARKET":"SecuMarket","REPORTPERIOD":"ReportPeriod","FINANCEVALUE":"FinanceValue","FINANCEBUYVALUE":"FinanceBuyValue","FINANCEREFUNDVALUE":"FinanceRefundValue","SECURITYVALUE":"SecurityValue","SECURITYSELLVOLUME":"SecuritySellVolume","TRADINGVALUE":"TradingValue","FINAINTVRATIO":"FinaInTVRatio","TVCHANGERATIO":"TVChangeRatio","TVCHANGERATIOHS":"TVChangeRatioHS","UPDATETIME":"UpdateTime","SECURITYVOLUME":"SecurityVolume","FINANCINGMARGIN":"FinancingMargin","SECURITIESSALES":"SecuritiesSales","SECURITIESREPAY":"SecuritiesRepay","FLOATSHARES":"FloatShares","NEGOTIABLEMV":"NegotiableMV","TURNOVERVALUE":"TurnoverValue"},"Opt_DailyGreeks":{"INFOPUBDATE":"InfoPubDate","INNERCODE":"InnerCode","CONTRACTCODE":"ContractCode","TRADINGDATE":"TradingDate","TRADINGCODE":"TradingCode","CONTRACTABBR":"ContractAbbr","DELTA":"Delta","THETA":"Theta","GAMMA":"Gamma","VEGA":"Vega","RHO":"Rho","UPDATETIME":"UpdateTime"},"Opt_DailyQuote":{"INNERCODE":"InnerCode","TRADINGDATE":"TradingDate","CONTRACTCODE":"ContractCode","PREVSETTLEPRICE":"PrevSettlePrice","OPENPRICE":"OpenPrice","HIGHPRICE":"HighPrice","LOWPRICE":"LowPrice","CLOSEPRICE":"ClosePrice","SETTLEPRICE":"SettlePrice","VOLUME":"Volume","TURNOVER":"Turnover","OPENINTEREST":"OpenInterest","UPDATETIME":"UpdateTime","CHANGEOF1":"ChangeOF1","CHANGEOF2":"ChangeOF2","CHANGEPCT1":"ChangePCT1","CHANGEPCT2":"ChangePCT2","OPENINTERESTCHANGE":"OpenInterestChange","IMPLIEDVOLATILITY":"ImpliedVolatility","EXERCISEQUANTITY":"ExerciseQuantity"},"Opt_OptionContract":{"INNERCODE":"InnerCode","CONTRACTCODE":"ContractCode","TRADINGCODE":"TradingCode","CONTRACTABBR":"ContractAbbr","ULAINNERCODE":"ULAInnerCode","ULANAME":"ULAName","ULATYPE":"ULAType","EXCHANGE":"Exchange","CONTRACTTYPE":"ContractType","STRIKEPRICE":"StrikePrice","CONTRACTSIZE":"ContractSize","CONTRACTSTATE":"ContractState","EXPIRATIONYEAR":"ExpirationYear","EXPIRATIONMONTH":"ExpirationMonth","EXPIRATIONDATE":"ExpirationDate","LASTTRADINGDATE":"LastTradingDate","EXERCISEDATE":"ExerciseDate","SETTLEMENTDATE":"SettlementDate","LISTINGDATE":"ListingDate","LISTINGREASON":"ListingReason","LISTINGPRICE":"ListingPrice","LISTINGDAYPC":"ListingDayPC","LISTINGDAYPF":"ListingDayPF","IFADJUSTED":"IfAdjusted","DELISTINGDATE":"DelistingDate","DELISTINGREASON":"DelistingReason","UPDATETIME":"UpdateTime","IFREAL":"IfReal","VARIETYULAINNERCODE":"VarietyULAInnerCode","CONTRACTSIZEDIMENSION":"ContractSizeDimension","EXERCISESTYLE":"ExerciseStyle"},"PIT_BalanceSheet":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ACTPUBLTIME":"ActPublTime","BULLETINDATE":"BulletinDate","BULLETINTYPE":"BulletinType","INFOSOURCECODE":"InfoSourceCode","ENDDATE":"EndDate","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","IFCOMPLETE":"IfComplete","ENTERPRISETYPE":"EnterpriseType","CASHEQUIVALENTS":"CashEquivalents","CASH":"Cash","CLIENTDEPOSIT":"ClientDeposit","DEPOSITINCENTRALBANK":"DepositInCentralBank","SETTLEMENTPROVI":"SettlementProvi","CLIENTPROVI":"ClientProvi","LENDCAPITAL":"LendCapital","FINANCING":"Financing","DEPOSITININTERBANK":"DepositInInterbank","DEPOSITINASSOCIATE":"DepositInAssociate","RMETAL":"RMetal","TRADINGASSETS":"TradingAssets","DERIVATIVEASSETS":"DerivativeAssets","REFUNDABLEDEPOSIT":"RefundableDeposit","BILLACCRECEIVABLE":"BillAccReceivable","BILLRECEIVABLE":"BillReceivable","ACCOUNTRECEIVABLE":"AccountReceivable","RECEIVABLESFIN":"ReceivablesFin","ADVANCEPAYMENT":"AdvancePayment","INSURANCERECEIVABLES":"InsuranceReceivables","RECEIVABLESUBROGATIONFEE":"ReceivableSubrogationFee","REINSURANCERECEIVABLES":"ReinsuranceReceivables","RESREIRECECONTRACTS":"ResReiReceContracts","RECEIVABLEUNEARNEDR":"ReceivableUnearnedR","RECEIVABLECLAIMSR":"ReceivableClaimsR","RECEIVABLELIFER":"ReceivableLifeR","RECEIVABLELTHEALTHR":"ReceivableLTHealthR","OTHERRECEIVABLEED":"OtherReceivableED","OTHERRECEIVABLE":"OtherReceivable","DIVIDENDRECEIVABLE":"DividendReceivable","INTERESTRECEIVABLE":"InterestReceivable","FINLEASERECEIVABLE":"FinLeaseReceivable","RECEIVABLES":"Receivables","CASHDEPOSITRECEIVE":"CashDepositReceive","PLEDGDEPOSITRECEIVE":"PledgDepositReceive","SETTLEMENTRECEIVE":"SettlementReceive","RISKOFLOSSRECEIVE":"RiskOfLossReceive","FEECOMMISSIONRECEIVE":"FeeCommissionReceive","BOUGHTSELLBACKASSETS":"BoughtSellbackAssets","INVENTORIES":"Inventories","BEARERBIOLOGICALASSETS":"BearerBiologicalAssets","CONTRACTUALASSETS":"ContractualAssets","AGENCYBUSASSETS":"AgencyBusAssets","HOLDANDFSASSETS":"HoldAndFSAssets","DEFERREDEXPENSE":"DeferredExpense","INSURERIMPAWNLOAN":"InsurerImpawnLoan","NONCURRENTASSETIN1YEAR":"NonCurrentAssetIn1Year","OTHERCURRENTASSETS":"OtherCurrentAssets","CAEXCEPTIONALITEMS":"CAExceptionalItems","CAADJUSTMENTITEMS":"CAAdjustmentItems","TOTALCURRENTASSETS":"TotalCurrentAssets","LOANANDADVANCE":"LoanAndAdvance","LOANANDACCOUNTRECEIVABLES":"LoanAndAccountReceivables","FIXEDDEPOSIT":"FixedDeposit","DEBTINVESTMENT":"DebtInvestment","OTHDEBTINVESTMENT":"OthDebtInvestment","OTHEQUITYINSTRUMENT":"OthEquityInstrument","FINASSETSATFVALTOCI":"FinAssetsAtFValTOCI","HOLDTOMATURITYINVESTMENTS":"HoldToMaturityInvestments","HOLDFORSALEASSETS":"HoldForSaleAssets","OTHNONCURFINASSETS":"OthNonCurFinAssets","SUBLOAN":"SubLoan","LONGTERMRECEIVABLEACCOUNT":"LongtermReceivableAccount","LONGTERMEQUITYINVEST":"LongtermEquityInvest","REFUNDABLECAPITALDEPOSIT":"RefundableCapitalDeposit","INVESTMENTPROPERTY":"InvestmentProperty","TOTALFIXEDASSET":"TotalFixedAsset","FIXEDASSETS":"FixedAssets","FIXEDASSETSLIQUIDATION":"FixedAssetsLiquidation","TCONSTRUINPROCESS":"TConstruInProcess","CONSTRUINPROCESS":"ConstruInProcess","CONSTRUCTIONMATERIALS":"ConstructionMaterials","BIOLOGICALASSETS":"BiologicalAssets","PUBWBIOLOGICALASSETS":"PubWBiologicalAssets","OILGASASSETS":"OilGasAssets","USUFRUCTASSETS":"UsufructAssets","INTANGIBLEASSETS":"IntangibleAssets","SEATCOSTS":"SeatCosts","DEVELOPMENTEXPENDITURE":"DevelopmentExpenditure","GOODWILL":"GoodWill","LONGDEFERREDEXPENSE":"LongDeferredExpense","INDEPENDENCEACCOUNTASSETS":"IndependenceAccountAssets","DEFERREDTAXASSETS":"DeferredTaxAssets","DEBTASSETS":"DebtAssets","FUTUREMEMBERINVESTMENT":"FutureMemberInvestment","OTHERNONCURRENTASSETS":"OtherNonCurrentAssets","NCAEXCEPTIONALITEMS":"NCAExceptionalItems","NCAADJUSTMENTITEMS":"NCAAdjustmentItems","TOTALNONCURRENTASSETS":"TotalNonCurrentAssets","FINANCIALINVESTMENT":"FinancialInvestment","OTHERASSETS":"OtherAssets","AEXCEPTIONALITEMS":"AExceptionalItems","AADJUSTMENTITEMS":"AAdjustmentItems","TOTALASSETS":"TotalAssets","SHORTTERMLOAN":"ShortTermLoan","IMPAWNEDLOAN":"ImpawnedLoan","SHORTTERMBONDPAY":"ShortTermBondPay","STBONDSPAYABLE":"STBondsPayable","BORROWINGFROMCENTRALBANK":"BorrowingFromCentralBank","BORROWINGCAPITAL":"BorrowingCapital","TRADINGLIABILITY":"TradingLiability","DERIVATIVELIABILITY":"DerivativeLiability","NOTACCOUNTSPAYABLE":"NotAccountsPayable","NOTESPAYABLE":"NotesPayable","ACCOUNTSPAYABLE":"AccountsPayable","ADVANCERECEIPTS":"AdvanceReceipts","ADVANCEINSURANCE":"AdvanceInsurance","CONTRACTLIABILITY":"ContractLiability","SOLDBUYBACKSECUPROCEEDS":"SoldBuybackSecuProceeds","ABSINTERDEPOSITS":"AbsInterDeposits","DEPOSIT":"Deposit","DEPOSITOFINTERBANK":"DepositOfInterbank","DEBITOFASSOCIATE":"DebitofAssociate","PROXYSECUPROCEEDS":"ProxySecuProceeds","SUBISSUESECUPROCEEDS":"SubIssueSecuProceeds","SALARIESPAYABLE":"SalariesPayable","TAXSPAYABLE":"TaxsPayable","OTHERPAYABLEED":"OtherPayableED","OTHERPAYABLE":"OtherPayable","DIVIDENDPAYABLE":"DividendPayable","INTERESTPAYABLE":"InterestPayable","PAYABLES":"Payables","COMMISSIONPAYABLE":"CommissionPayable","CASHDEPOSITPAY":"CashDepositPay","PLEDGDEPOSITPAY":"PledgDepositPay","FUTUREPROTECTFUNDPAY":"FutureProtectFundPay","REINSURANCEPAYABLES":"ReinsurancePayables","AGENCYBUSLIABILITY":"AgencyBusLiability","HOLDANDFSLI":"HoldAndFSLi","COMPENSATIONPAYABLE":"CompensationPayable","POLICYDIVIDENDPAYABLE":"PolicyDividendPayable","INSURERDEPOSITINVESTMENT":"InsurerDepositInvestment","INSCONTRACTRESERVE":"InsContractReserve","DEPOSITSRECEIVED":"DepositsReceived","ACCRUEDEXPENSE":"AccruedExpense","DEFERREDPROCEEDS":"DeferredProceeds","GUARANTCOMPENSATERSRV":"GuarantCompensateRSRV","GUARANTEERESERVE":"GuaranteeReserve","FUTURERISKRESERVE":"FutureRiskReserve","NONCURRENTLIABILITYIN1YEAR":"NonCurrentLiabilityIn1Year","OTHERCURRENTLIABILITY":"OtherCurrentLiability","CLEXCEPTIONALITEMS":"CLExceptionalItems","CLADJUSTMENTITEMS":"CLAdjustmentItems","TOTALCURRENTLIABILITY":"TotalCurrentLiability","LTINSCONTRACTRESERVE":"LTInsContractReserve","UNEARNEDPREMIUMRESERVE":"UnearnedPremiumReserve","OUTSTANDINGCLAIMRESERVE":"OutstandingClaimReserve","LIFEINSURANCERESERVE":"LifeInsuranceReserve","LTHEALTHINSURANCELR":"LTHealthInsuranceLR","LONGTERMLOAN":"LongtermLoan","BONDSPAYABLE":"BondsPayable","LPREFERSTOCK":"LPreferStock","LPERPETUALDEBT":"LPerpetualDebt","LEASELIABILITIES":"LeaseLiabilities","LTACCOUNTPAYABLETOTAL":"LTAccountPayableTotal","LONGTERMACCOUNTPAYABLE":"LongtermAccountPayable","SPECIFICACCOUNTPAYABLE":"SpecificAccountPayable","FINLEASESPAYABLE":"FinLeasesPayable","LONGSALARIESPAY":"LongSalariesPay","ESTIMATELIABILITY":"EstimateLiability","LONGDEFERINCOME":"LongDeferIncome","INDEPENDENCELIABILITY":"IndependenceLiability","DEFERREDTAXLIABILITY":"DeferredTaxLiability","OTHERNONCURRENTLIABILITY":"OtherNonCurrentLiability","NCLEXCEPTIONALITEMS":"NCLExceptionalItems","NCLADJUSTMENTITEMS":"NCLAdjustmentItems","TOTALNONCURRENTLIABILITY":"TotalNonCurrentLiability","OTHERLIABILITY":"OtherLiability","LEXCEPTIONALITEMS":"LExceptionalItems","LADJUSTMENTITEMS":"LAdjustmentItems","TOTALLIABILITY":"TotalLiability","PAIDINCAPITAL":"PaidInCapital","OTHEREQUITYINSTRUMENTS":"OtherEquityinstruments","EPREFERSTOCK":"EPreferStock","EPERPETUALDEBT":"EPerpetualDebt","CAPITALRESERVEFUND":"CapitalReserveFund","TREASURYSTOCK":"TreasuryStock","OTHERCOMPOSITEINCOME":"OtherCompositeIncome","SPECIFICRESERVES":"SpecificReserves","SURPLUSRESERVEFUND":"SurplusReserveFund","ORDINARYRISKRESERVEFUND":"OrdinaryRiskReserveFund","TRADERISKRSRVFD":"TradeRiskRSRVFd","OTHERRESERVES":"OtherReserves","RETAINEDPROFIT":"RetainedProfit","FOREIGNCURRENCYREPORTCONVDIFF":"ForeignCurrencyReportConvDiff","UNCERTAINEDINVESTMENTLOSS":"UncertainedInvestmentLoss","SEEXCEPTIONALITEMS":"SEExceptionalItems","SEADJUSTMENTITEMS":"SEAdjustmentItems","SEWITHOUTMI":"SEWithoutMI","SECPARENTCOMPANYOWNERS":"SECParentCompanyOwners","MINORITYINTERESTS":"MinorityInterests","TSEEXCEPTIONALITEMS":"TSEExceptionalItems","OTHERITEMSEFFECTINGSE":"OtherItemsEffectingSE","TOTALSHAREHOLDEREQUITY":"TotalShareholderEquity","LEEXCEPTIONALITEMS":"LEExceptionalItems","LEADJUSTMENTITEMS":"LEAdjustmentItems","TOTALLIABILITYANDEQUITY":"TotalLiabilityAndEquity","SPECIALFIELDREMARK":"SpecialFieldRemark","DATAMARK":"DataMark","UPDATEMARK":"UpdateMark","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"PIT_CashFlowState":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ACTPUBLTIME":"ActPublTime","BULLETINDATE":"BulletinDate","BULLETINTYPE":"BulletinType","INFOSOURCECODE":"InfoSourceCode","ENDDATE":"EndDate","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","IFCOMPLETE":"IfComplete","ENTERPRISETYPE":"EnterpriseType","GOODSSALESERVICERENDERCASH":"GoodsSaleServiceRenderCash","NETDEPOSITINCREASE":"NetDepositIncrease","NETBORROWINGFROMCENTRALBANK":"NetBorrowingFromCentralBank","NETBORROWINGFROMFINANCECO":"NetBorrowingFromFinanceCo","NETDECLOANANDADVANCE":"NetDecLoanAndAdvance","NETDECREASEINCBANDIB":"NetDecreaseInCBAndIB","NETORIGINALINSURANCECASH":"NetOriginalInsuranceCash","NETREINSURANCECASH":"NetReinsuranceCash","NETINSURERDEPOSITINVESTMENT":"NetInsurerDepositInvestment","NETINCBORFUNDS":"NetIncBorFunds","NETDECFUNDLENDING":"NetDecFundLending","NETDECFINANCIALASSET":"NetDecFinancialAsset","NETDECCAPRESBUSOPER":"NetDecCapResBusOper","NETBUYBACK":"NetBuyBack","NETCASHRECINVTS":"NetCashRecInVTS","NETCASHRECAGEUTS":"NetCashRecAgeUTS","NETDEALTRADINGASSETS":"NetDealTradingAssets","NETDECFINASSTRAPURP":"NetDecFinAssTraPurp","NETINCFINLIATRAPURP":"NetIncFinLiaTraPurp","INTERESTANDCOMMISSIONCASHIN":"InterestAndCommissionCashIn","TAXLEVYREFUND":"TaxLevyRefund","DRAWBACKLOANSCANCELED":"DrawBackLoansCanceled","OTHERCASHINRELATEDOPERATE":"OtherCashInRelatedOperate","SPECIALITEMSOCIF":"SpecialItemsOCIF","ADJUSTMENTITEMSOCIF":"AdjustmentItemsOCIF","SUBTOTALOPERATECASHINFLOW":"SubtotalOperateCashInflow","GOODSSERVICESCASHPAID":"GoodsServicesCashPaid","BFLAFVALONPLCHANGE":"BFLAFValOnPLChange","NETDECBORROWFROMCB":"NetDecBorrowFromCB","NETDECBORFROMFINANCECO":"NetDecBorFromFinanceCo","NETLOANANDADVANCEINCREASE":"NetLoanAndAdvanceIncrease","NETDEPOSITINCBANDIB":"NetDepositInCBAndIB","ORIGINALCOMPENSATIONPAID":"OriginalCompensationPaid","POLICYDIVIDENDCASHPAID":"PolicyDividendCashPaid","NETCASHFORREINSURANCE":"NetCashForReinsurance","NETDECINSURDPSTINVEST":"NetDecInsurDPSTInvest","NETDECBORROWINGCAPITAL":"NetDecBorrowingCapital","NETLENDCAPITAL":"NetLendCapital","NETINCFINANCIALASSET":"NetIncFinancialAsset","NETINCCAPRESBUSOPER":"NetIncCapResBusOper","NETDECOFBUYBACK":"NetDecOfBuyBack","NETCASHPAIDINVTS":"NetCashPaidInVTS","NETCASHPAYAGEUTS":"NetCashPayAgeUTS","NETDECDEALTRADEASSETS":"NetDecDealTradeAssets","NETINCFINASSTRAPURP":"NetIncFinAssTraPurp","NETDECFINLIATRAPURP":"NetDecFinLiaTraPurp","COMMISSIONCASHPAID":"CommissionCashPaid","STAFFBEHALFPAID":"StaffBehalfPaid","ALLTAXESPAID":"AllTaxesPaid","OPEANDADMEXPFORCASH":"OpeAndAdmExpForCash","OTHEROPERATECASHPAID":"OtherOperateCashPaid","SPECIALITEMSOCOF":"SpecialItemsOCOF","ADJUSTMENTITEMSOCOF":"AdjustmentItemsOCOF","SUBTOTALOPERATECASHOUTFLOW":"SubtotalOperateCashOutflow","ADJUSTMENTITEMSNOCF":"AdjustmentItemsNOCF","NETOPERATECASHFLOW":"NetOperateCashFlow","INVESTWITHDRAWALCASH":"InvestWithdrawalCash","INVESTPROCEEDS":"Investproceeds","FIXINTANOTHERASSETDISPOCASH":"FixIntanOtherAssetDispoCash","NETCASHDEALSUBCOMPANY":"NetCashDealSubCompany","OTHERCASHFROMINVESTACT":"OtherCashFromInvestAct","SPECIALITEMSICIF":"SpecialItemsICIF","ADJUSTMENTITEMSICIF":"AdjustmentItemsICIF","SUBTOTALINVESTCASHINFLOW":"SubtotalInvestCashInflow","FIXINTANOTHERASSETACQUICASH":"FixIntanOtherAssetAcquiCash","INVESTCASHPAID":"InvestCashPaid","NETINCCAPRESBUSINV":"NetIncCapResBusInv","IMPAWNEDLOANNETINCREASE":"ImpawnedLoanNetIncrease","NETCASHFROMSUBCOMPANY":"NetCashFromSubCompany","OTHERCASHTOINVESTACT":"OtherCashToInvestAct","SPECIALITEMSICOF":"SpecialItemsICOF","ADJUSTMENTITEMSICOF":"AdjustmentItemsICOF","SUBTOTALINVESTCASHOUTFLOW":"SubtotalInvestCashOutflow","ADJUSTMENTITEMSNICF":"AdjustmentItemsNICF","NETINVESTCASHFLOW":"NetInvestCashFlow","CASHFROMINVEST":"CashFromInvest","CASHFROMMINOSINVESTSUB":"CashFromMinoSInvestSub","CASHFROMBORROWING":"CashFromBorrowing","CASHFROMBONDSISSUE":"CashFromBondsIssue","CASHRECISSOTHEQUINS":"CashRecIssOthEquIns","NETBUYBACKFIN":"NetBuyBackFin","OTHERFINANCEACTCASH":"OtherFinanceActCash","SPECIALITEMSFCIF":"SpecialItemsFCIF","ADJUSTMENTITEMSFCIF":"AdjustmentItemsFCIF","SUBTOTALFINANCECASHINFLOW":"SubtotalFinanceCashInflow","BORROWINGREPAYMENT":"BorrowingRepayment","DIVIDENDINTERESTPAYMENT":"DividendInterestPayment","PROCEEDSFROMSUBTOMINOS":"ProceedsFromSubToMinoS","NETDECBUYBACKFIN":"NetDecBuyBackFin","OTHERFINANCEACTPAYMENT":"OtherFinanceActPayment","SPECIALITEMSFCOF":"SpecialItemsFCOF","ADJUSTMENTITEMSFCOF":"AdjustmentItemsFCOF","SUBTOTALFINANCECASHOUTFLOW":"SubtotalFinanceCashOutflow","ADJUSTMENTITEMSNFCF":"AdjustmentItemsNFCF","NETFINANCECASHFLOW":"NetFinanceCashFlow","EXCHANRATECHANGEEFFECT":"ExchanRateChangeEffect","OTHERITEMSEFFECTINGCE":"OtherItemsEffectingCE","ADJUSTMENTITEMSCE":"AdjustmentItemsCE","CASHEQUIVALENTINCREASE":"CashEquivalentIncrease","BEGINPERIODCASH":"BeginPeriodCash","OTHERITEMSEFFECTINGCEI":"OtherItemsEffectingCEI","ADJUSTMENTITEMSCEI":"AdjustmentItemsCEI","ENDPERIODCASHEQUIVALENT":"EndPeriodCashEquivalent","NETPROFIT":"NetProfit","ASSETSDEPRECIATIONRESERVES":"AssetsDepreciationReserves","CREDITIMPAIRMENTL":"CreditImpairmentL","FIXEDASSETDEPRECIATION":"FixedAssetDepreciation","USUFRUCTASSETSDA":"UsufructAssetsDA","INVESTPROPERTYDA":"InvestPropertyDA","INTANGIBLEASSETAMORTIZATION":"IntangibleAssetAmortization","DEFERREDEXPENSEAMORT":"DeferredExpenseAmort","DEFERREDEXPENSEDECREASED":"DeferredExpenseDecreased","ACCRUEDEXPENSEADDED":"AccruedExpenseAdded","FIXINTANOTHERASSETDISPOLOSS":"FixIntanOtherAssetDispoLoss","FIXEDASSETSCRAPLOSS":"FixedAssetScrapLoss","LOSSFROMFAIRVALUECHANGES":"LossFromFairValueChanges","FINANCIALEXPENSE":"FinancialExpense","INTERESTINCOME":"InterestIncome","INTERESTEXPENSE":"InterestExpense","EXCHANGELOSS":"ExchangeLoss","INVESTLOSS":"InvestLoss","INCRESFUNDING":"IncResFunding","INCSPERESERVES":"IncSpeReserves","DEFPROCEEDSAMO":"DefProceedsAmo","INCESTLIABILITY":"IncEstLiability","DEFEREDTAXASSETDECREASE":"DeferedTaxAssetDecrease","DEFEREDTAXLIABILITYINCREASE":"DeferedTaxLiabilityIncrease","DEFERREDTAXCREDIT":"DeferredTaxCredit","INVENTORYDECREASE":"InventoryDecrease","SHAREPAYMENT":"SharePayment","DECREASETRADEASSETS":"DecreaseTradeAssets","DECAVAILABLESALEASSETS":"DecAvailableSaleAssets","DECREASELOAN":"DecreaseLoan","OPERATERECEIVABLEDECREASE":"OperateReceivableDecrease","OPERATEPAYABLEINCREASE":"OperatePayableIncrease","OTHERS":"Others","SPECIALITEMSNOCF1":"SpecialItemsNOCF1","ADJUSTMENTITEMSNOCF1":"AdjustmentItemsNOCF1","NETOPERATECASHFLOWNOTES":"NetOperateCashFlowNotes","CONTRASTADJUTMENTNOCF":"ContrastAdjutmentNOCF","DEBTTOCAPTICAL":"DebtToCaptical","CBSEXPIRINGWITHIN1Y":"CBsExpiringWithin1Y","FIXEDASSETSFINANCELEASES":"FixedAssetsFinanceLeases","CASHATENDOFYEAR":"CashAtEndOfYear","CASHATBEGINNINGOFYEAR":"CashAtBeginningOfYear","CASHEQUIVALENTSATENDOFYEAR":"CashEquivalentsAtEndOfYear","CASHEQUIVALENTSATBEGINNING":"CashEquivalentsAtBeginning","SPECIALITEMSC":"SpecialItemsC","ADJUSTMENTITEMSC":"AdjustmentItemsC","NETINCRINCASHANDEQUIVALENTS":"NetIncrInCashAndEquivalents","CONTRASTADJUTMENTNC":"ContrastAdjutmentNC","SPECIALFIELDREMARK":"SpecialFieldRemark","DATAMARK":"DataMark","UPDATEMARK":"UpdateMark","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"PIT_CashFlowStateTTM":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ACTPUBLTIME":"ActPublTime","BULLETINDATE":"BulletinDate","ENDDATE":"EndDate","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","IFCOMPLETE":"IfComplete","ENTERPRISETYPE":"EnterpriseType","GOODSSALESERVICERENDERCASH":"GoodsSaleServiceRenderCash","NETDEPOSITINCREASE":"NetDepositIncrease","NETBORROWINGFROMCENTRALBANK":"NetBorrowingFromCentralBank","NETBORROWINGFROMFINANCECO":"NetBorrowingFromFinanceCo","NETDECLOANANDADVANCE":"NetDecLoanAndAdvance","NETDECREASEINCBANDIB":"NetDecreaseInCBAndIB","NETORIGINALINSURANCECASH":"NetOriginalInsuranceCash","NETREINSURANCECASH":"NetReinsuranceCash","NETINSURERDEPOSITINVESTMENT":"NetInsurerDepositInvestment","NETINCBORFUNDS":"NetIncBorFunds","NETDECFUNDLENDING":"NetDecFundLending","NETDECFINANCIALASSET":"NetDecFinancialAsset","NETDECCAPRESBUSOPER":"NetDecCapResBusOper","NETBUYBACK":"NetBuyBack","NETCASHRECINVTS":"NetCashRecInVTS","NETCASHRECAGEUTS":"NetCashRecAgeUTS","NETDEALTRADINGASSETS":"NetDealTradingAssets","NETDECFINASSTRAPURP":"NetDecFinAssTraPurp","NETINCFINLIATRAPURP":"NetIncFinLiaTraPurp","INTERESTANDCOMMISSIONCASHIN":"InterestAndCommissionCashIn","TAXLEVYREFUND":"TaxLevyRefund","DRAWBACKLOANSCANCELED":"DrawBackLoansCanceled","OTHERCASHINRELATEDOPERATE":"OtherCashInRelatedOperate","SPECIALITEMSOCIF":"SpecialItemsOCIF","ADJUSTMENTITEMSOCIF":"AdjustmentItemsOCIF","SUBTOTALOPERATECASHINFLOW":"SubtotalOperateCashInflow","GOODSSERVICESCASHPAID":"GoodsServicesCashPaid","BFLAFVALONPLCHANGE":"BFLAFValOnPLChange","NETDECBORROWFROMCB":"NetDecBorrowFromCB","NETDECBORFROMFINANCECO":"NetDecBorFromFinanceCo","NETLOANANDADVANCEINCREASE":"NetLoanAndAdvanceIncrease","NETDEPOSITINCBANDIB":"NetDepositInCBAndIB","ORIGINALCOMPENSATIONPAID":"OriginalCompensationPaid","POLICYDIVIDENDCASHPAID":"PolicyDividendCashPaid","NETCASHFORREINSURANCE":"NetCashForReinsurance","NETDECINSURDPSTINVEST":"NetDecInsurDPSTInvest","NETDECBORROWINGCAPITAL":"NetDecBorrowingCapital","NETLENDCAPITAL":"NetLendCapital","NETINCFINANCIALASSET":"NetIncFinancialAsset","NETINCCAPRESBUSOPER":"NetIncCapResBusOper","NETDECOFBUYBACK":"NetDecOfBuyBack","NETCASHPAIDINVTS":"NetCashPaidInVTS","NETCASHPAYAGEUTS":"NetCashPayAgeUTS","NETDECDEALTRADEASSETS":"NetDecDealTradeAssets","NETINCFINASSTRAPURP":"NetIncFinAssTraPurp","NETDECFINLIATRAPURP":"NetDecFinLiaTraPurp","COMMISSIONCASHPAID":"CommissionCashPaid","STAFFBEHALFPAID":"StaffBehalfPaid","ALLTAXESPAID":"AllTaxesPaid","OPEANDADMEXPFORCASH":"OpeAndAdmExpForCash","OTHEROPERATECASHPAID":"OtherOperateCashPaid","SPECIALITEMSOCOF":"SpecialItemsOCOF","ADJUSTMENTITEMSOCOF":"AdjustmentItemsOCOF","SUBTOTALOPERATECASHOUTFLOW":"SubtotalOperateCashOutflow","ADJUSTMENTITEMSNOCF":"AdjustmentItemsNOCF","NETOPERATECASHFLOW":"NetOperateCashFlow","INVESTWITHDRAWALCASH":"InvestWithdrawalCash","INVESTPROCEEDS":"Investproceeds","FIXINTANOTHERASSETDISPOCASH":"FixIntanOtherAssetDispoCash","NETCASHDEALSUBCOMPANY":"NetCashDealSubCompany","OTHERCASHFROMINVESTACT":"OtherCashFromInvestAct","SPECIALITEMSICIF":"SpecialItemsICIF","ADJUSTMENTITEMSICIF":"AdjustmentItemsICIF","SUBTOTALINVESTCASHINFLOW":"SubtotalInvestCashInflow","FIXINTANOTHERASSETACQUICASH":"FixIntanOtherAssetAcquiCash","INVESTCASHPAID":"InvestCashPaid","NETINCCAPRESBUSINV":"NetIncCapResBusInv","IMPAWNEDLOANNETINCREASE":"ImpawnedLoanNetIncrease","NETCASHFROMSUBCOMPANY":"NetCashFromSubCompany","OTHERCASHTOINVESTACT":"OtherCashToInvestAct","SPECIALITEMSICOF":"SpecialItemsICOF","ADJUSTMENTITEMSICOF":"AdjustmentItemsICOF","SUBTOTALINVESTCASHOUTFLOW":"SubtotalInvestCashOutflow","ADJUSTMENTITEMSNICF":"AdjustmentItemsNICF","NETINVESTCASHFLOW":"NetInvestCashFlow","CASHFROMINVEST":"CashFromInvest","CASHFROMMINOSINVESTSUB":"CashFromMinoSInvestSub","CASHFROMBORROWING":"CashFromBorrowing","CASHFROMBONDSISSUE":"CashFromBondsIssue","CASHRECISSOTHEQUINS":"CashRecIssOthEquIns","NETBUYBACKFIN":"NetBuyBackFin","OTHERFINANCEACTCASH":"OtherFinanceActCash","SPECIALITEMSFCIF":"SpecialItemsFCIF","ADJUSTMENTITEMSFCIF":"AdjustmentItemsFCIF","SUBTOTALFINANCECASHINFLOW":"SubtotalFinanceCashInflow","BORROWINGREPAYMENT":"BorrowingRepayment","DIVIDENDINTERESTPAYMENT":"DividendInterestPayment","PROCEEDSFROMSUBTOMINOS":"ProceedsFromSubToMinoS","NETDECBUYBACKFIN":"NetDecBuyBackFin","OTHERFINANCEACTPAYMENT":"OtherFinanceActPayment","SPECIALITEMSFCOF":"SpecialItemsFCOF","ADJUSTMENTITEMSFCOF":"AdjustmentItemsFCOF","SUBTOTALFINANCECASHOUTFLOW":"SubtotalFinanceCashOutflow","ADJUSTMENTITEMSNFCF":"AdjustmentItemsNFCF","NETFINANCECASHFLOW":"NetFinanceCashFlow","EXCHANRATECHANGEEFFECT":"ExchanRateChangeEffect","OTHERITEMSEFFECTINGCE":"OtherItemsEffectingCE","ADJUSTMENTITEMSCE":"AdjustmentItemsCE","CASHEQUIVALENTINCREASE":"CashEquivalentIncrease","BEGINPERIODCASH":"BeginPeriodCash","OTHERITEMSEFFECTINGCEI":"OtherItemsEffectingCEI","ADJUSTMENTITEMSCEI":"AdjustmentItemsCEI","ENDPERIODCASHEQUIVALENT":"EndPeriodCashEquivalent","IFRECALCULATED":"IfRecalculated","DATAMARK":"DataMark","UPDATEMARK":"UpdateMark","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"PIT_IncomeState":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ACTPUBLTIME":"ActPublTime","BULLETINDATE":"BulletinDate","BULLETINTYPE":"BulletinType","INFOSOURCECODE":"InfoSourceCode","ENDDATE":"EndDate","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","IFCOMPLETE":"IfComplete","ENTERPRISETYPE":"EnterpriseType","TOTALOPERATINGREVENUE":"TotalOperatingRevenue","OPERATINGREVENUE":"OperatingRevenue","NETINTERESTINCOME":"NetInterestIncome","INTERESTINCOME":"InterestIncome","INTERESTEXPENSE":"InterestExpense","PREMIUMSEARNED":"PremiumsEarned","PREMIUMSINCOME":"PremiumsIncome","REINSURANCEINCOME":"ReinsuranceIncome","REINSURANCE":"Reinsurance","UNEARNEDPREMIUMRESERVE":"UnearnedPremiumReserve","NETCOMMISSIONINCOME":"NetCommissionIncome","COMMISSIONINCOME":"CommissionIncome","COMMISSIONEXPENSE":"CommissionExpense","GUARANTEEINCOME":"GuaranteeIncome","OTHEROPERATINGREVENUE":"OtherOperatingRevenue","SPECIALITEMSOR":"SpecialItemsOR","ADJUSTMENTITEMSOR":"AdjustmentItemsOR","TOTALOPERATINGCOST":"TotalOperatingCost","TOTALOCINIMPAIRLOSS":"TotalOCInImpairLoss","TOTALOCNOINIMPAIRLOSS":"TotalOCNoInImpairLoss","OPERATINGPAYOUT":"OperatingPayout","REFUNDEDPREMIUMS":"RefundedPremiums","PREINSURRSRV":"PreInsurRSRV","EXTRACTFUTURERISK":"ExtractFutureRisk","WITHDRAWGUARANTEERESER":"WithdrawGuaranteeReser","GUARANTCOMPRSRV":"GuarantCompRSRV","NETCLAIMINCURRED":"NetClaimIncurred","COMPENSATIONEXPENSE":"CompensationExpense","AMORTIZATIONEXPENSE":"AmortizationExpense","NETPREMIUMRESERVE":"NetPremiumReserve","PREMIUMRESERVE":"PremiumReserve","AMORTIZATIONPREMIUMRESERVE":"AmortizationPremiumReserve","POLICYDIVIDENDPAYOUT":"PolicyDividendPayout","REINSURANCECOST":"ReinsuranceCost","OTHEROPERATINGCOST":"OtherOperatingCost","OPERATINGCOST":"OperatingCost","OPERATINGTAXSURCHARGES":"OperatingTaxSurcharges","OPERATINGEXPENSE":"OperatingExpense","TOTALADMINEXPENSE":"TotalAdminExpense","ADMINISTRATIONEXPENSE":"AdministrationExpense","OPERATINGANDADMINEXPENSE":"OperatingAndAdminExpense","AMORTIZATIONREINSURANCECOST":"AmortizationReinsuranceCost","RANDD":"RAndD","FINANCIALEXPENSE":"FinancialExpense","INTERESTFINEXP":"InterestFinExp","INTERESTINCOMEFIN":"InterestIncomeFin","EXPLORATIONCOST":"ExplorationCost","SPECIALITEMSTOC":"SpecialItemsTOC","ADJUSTMENTITEMSTOC":"AdjustmentItemsTOC","OTHERREVENUE":"OtherRevenue","INVESTINCOME":"InvestIncome","INVESTINCOMEASSOCIATES":"InvestIncomeAssociates","AMORTISEDCOSTINCOME":"AmortisedcostIncome","EXCHANGEINCOME":"ExchangeIncome","NETOPENHEDGEINCOME":"NetOpenHedgeIncome","FAIRVALUECHANGEINCOME":"FairValueChangeIncome","CREDITIMPAIRMENTP":"CreditImpairmentP","ASSETIMPAIRMENTLOSSP":"AssetImpairmentLossP","ASSETDEALINCOME":"AssetDealIncome","OTHERITEMSEFFECTINGOP":"OtherItemsEffectingOP","ADJUSTEDITEMSEFFECTINGOP":"AdjustedItemsEffectingOP","OPERATINGPROFIT":"OperatingProfit","NONOPERATINGINCOME":"NonoperatingIncome","NONOPERATINGEXPENSE":"NonoperatingExpense","NONCURRENTASSETSSDEALLOSS":"NonCurrentAssetssDealLoss","OTHERITEMSEFFECTINGTP":"OtherItemsEffectingTP","ADJUSTEDITEMSEFFECTINGTP":"AdjustedItemsEffectingTP","TOTALPROFIT":"TotalProfit","UNCERTAINEDINVESTMENTLOSSES":"UncertainedInvestmentLosses","INCOMETAXCOST":"IncomeTaxCost","OTHERITEMSEFFECTINGNP":"OtherItemsEffectingNP","ADJUSTEDITEMSEFFECTINGNP":"AdjustedItemsEffectingNP","NETPROFIT":"NetProfit","OPERSUSTNETP":"OperSustNetP","DISCONOPERNETP":"DisconOperNetP","NPPARENTCOMPANYOWNERS":"NPParentCompanyOwners","NPCPARENTCOMPANYOWNERS":"NPCParentCompanyOwners","NPOTHEREQINSTRUMENTS":"NPOtherEqinstruments","MINORITYPROFIT":"MinorityProfit","OTHERITEMSEFFECTINGNPP":"OtherItemsEffectingNPP","ADJUSTEDITEMSEFFECTINGNPP":"AdjustedItemsEffectingNPP","OTHERCOMPOSITEINCOME":"OtherCompositeIncome","OCIPARENTCOMPANYOWNERS":"OCIParentCompanyOwners","OCIMINORITYOWNERS":"OCIMinorityOwners","OTHERITEMSEFFECTINGCI":"OtherItemsEffectingCI","ADJUSTEDITEMSEFFECTINGCI":"AdjustedItemsEffectingCI","TOTALCOMPOSITEINCOME":"TotalCompositeIncome","CIPARENTCOMPANYOWNERS":"CIParentCompanyOwners","CICPARENTCOMPANYOWNERS":"CICParentCompanyOwners","CIOTHEREQINSTRUMENTS":"CIOtherEqinstruments","CIMINORITYOWNERS":"CIMinorityOwners","ADJUSTEDITEMSEFFECTINGPCI":"AdjustedItemsEffectingPCI","BASICEPS":"BasicEPS","DILUTEDEPS":"DilutedEPS","SPECIALFIELDREMARK":"SpecialFieldRemark","DATAMARK":"DataMark","UPDATEMARK":"UpdateMark","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"PIT_IncomeStateTTM":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ACTPUBLTIME":"ActPublTime","BULLETINDATE":"BulletinDate","ENDDATE":"EndDate","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","IFCOMPLETE":"IfComplete","ENTERPRISETYPE":"EnterpriseType","TOTALOPERATINGREVENUE":"TotalOperatingRevenue","OPERATINGREVENUE":"OperatingRevenue","NETINTERESTINCOME":"NetInterestIncome","INTERESTINCOME":"InterestIncome","INTERESTEXPENSE":"InterestExpense","PREMIUMSEARNED":"PremiumsEarned","PREMIUMSINCOME":"PremiumsIncome","REINSURANCEINCOME":"ReinsuranceIncome","REINSURANCE":"Reinsurance","UNEARNEDPREMIUMRESERVE":"UnearnedPremiumReserve","NETCOMMISSIONINCOME":"NetCommissionIncome","COMMISSIONINCOME":"CommissionIncome","COMMISSIONEXPENSE":"CommissionExpense","GUARANTEEINCOME":"GuaranteeIncome","OTHEROPERATINGREVENUE":"OtherOperatingRevenue","SPECIALITEMSOR":"SpecialItemsOR","ADJUSTMENTITEMSOR":"AdjustmentItemsOR","TOTALOPERATINGCOST":"TotalOperatingCost","TOTALOCINIMPAIRLOSS":"TotalOCInImpairLoss","TOTALOCNOINIMPAIRLOSS":"TotalOCNoInImpairLoss","OPERATINGPAYOUT":"OperatingPayout","REFUNDEDPREMIUMS":"RefundedPremiums","PREINSURRSRV":"PreInsurRSRV","EXTRACTFUTURERISK":"ExtractFutureRisk","WITHDRAWGUARANTEERESER":"WithdrawGuaranteeReser","GUARANTCOMPRSRV":"GuarantCompRSRV","NETCLAIMINCURRED":"NetClaimIncurred","COMPENSATIONEXPENSE":"CompensationExpense","AMORTIZATIONEXPENSE":"AmortizationExpense","NETPREMIUMRESERVE":"NetPremiumReserve","PREMIUMRESERVE":"PremiumReserve","AMORTIZATIONPREMIUMRESERVE":"AmortizationPremiumReserve","POLICYDIVIDENDPAYOUT":"PolicyDividendPayout","REINSURANCECOST":"ReinsuranceCost","OTHEROPERATINGCOST":"OtherOperatingCost","OPERATINGCOST":"OperatingCost","OPERATINGTAXSURCHARGES":"OperatingTaxSurcharges","OPERATINGEXPENSE":"OperatingExpense","TOTALADMINEXPENSE":"TotalAdminExpense","ADMINISTRATIONEXPENSE":"AdministrationExpense","OPERATINGANDADMINEXPENSE":"OperatingAndAdminExpense","AMORTIZATIONREINSURANCECOST":"AmortizationReinsuranceCost","RANDD":"RAndD","FINANCIALEXPENSE":"FinancialExpense","INTERESTFINEXP":"InterestFinExp","INTERESTINCOMEFIN":"InterestIncomeFin","EXPLORATIONCOST":"ExplorationCost","SPECIALITEMSTOC":"SpecialItemsTOC","ADJUSTMENTITEMSTOC":"AdjustmentItemsTOC","OTHERREVENUE":"OtherRevenue","INVESTINCOME":"InvestIncome","INVESTINCOMEASSOCIATES":"InvestIncomeAssociates","AMORTISEDCOSTINCOME":"AmortisedcostIncome","EXCHANGEINCOME":"ExchangeIncome","NETOPENHEDGEINCOME":"NetOpenHedgeIncome","FAIRVALUECHANGEINCOME":"FairValueChangeIncome","CREDITIMPAIRMENTP":"CreditImpairmentP","ASSETIMPAIRMENTLOSSP":"AssetImpairmentLossP","ASSETDEALINCOME":"AssetDealIncome","OTHERITEMSEFFECTINGOP":"OtherItemsEffectingOP","ADJUSTEDITEMSEFFECTINGOP":"AdjustedItemsEffectingOP","OPERATINGPROFIT":"OperatingProfit","NONOPERATINGINCOME":"NonoperatingIncome","NONOPERATINGEXPENSE":"NonoperatingExpense","NONCURRENTASSETSSDEALLOSS":"NonCurrentAssetssDealLoss","OTHERITEMSEFFECTINGTP":"OtherItemsEffectingTP","ADJUSTEDITEMSEFFECTINGTP":"AdjustedItemsEffectingTP","TOTALPROFIT":"TotalProfit","UNCERTAINEDINVESTMENTLOSSES":"UncertainedInvestmentLosses","INCOMETAXCOST":"IncomeTaxCost","OTHERITEMSEFFECTINGNP":"OtherItemsEffectingNP","ADJUSTEDITEMSEFFECTINGNP":"AdjustedItemsEffectingNP","NETPROFIT":"NetProfit","OPERSUSTNETP":"OperSustNetP","DISCONOPERNETP":"DisconOperNetP","NPPARENTCOMPANYOWNERS":"NPParentCompanyOwners","NPCPARENTCOMPANYOWNERS":"NPCParentCompanyOwners","NPOTHEREQINSTRUMENTS":"NPOtherEqinstruments","MINORITYPROFIT":"MinorityProfit","OTHERITEMSEFFECTINGNPP":"OtherItemsEffectingNPP","ADJUSTEDITEMSEFFECTINGNPP":"AdjustedItemsEffectingNPP","OTHERCOMPOSITEINCOME":"OtherCompositeIncome","OCIPARENTCOMPANYOWNERS":"OCIParentCompanyOwners","OCIMINORITYOWNERS":"OCIMinorityOwners","OTHERITEMSEFFECTINGCI":"OtherItemsEffectingCI","ADJUSTEDITEMSEFFECTINGCI":"AdjustedItemsEffectingCI","TOTALCOMPOSITEINCOME":"TotalCompositeIncome","CIPARENTCOMPANYOWNERS":"CIParentCompanyOwners","CICPARENTCOMPANYOWNERS":"CICParentCompanyOwners","CIOTHEREQINSTRUMENTS":"CIOtherEqinstruments","CIMINORITYOWNERS":"CIMinorityOwners","ADJUSTEDITEMSEFFECTINGPCI":"AdjustedItemsEffectingPCI","IFRECALCULATED":"IfRecalculated","DATAMARK":"DataMark","UPDATEMARK":"UpdateMark","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"PIT_QCashFlowState":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","ACTPUBLTIME":"ActPublTime","BULLETINDATE":"BulletinDate","ENDDATE":"EndDate","IFMERGED":"IfMerged","IFADJUSTED":"IfAdjusted","IFCOMPLETE":"IfComplete","ENTERPRISETYPE":"EnterpriseType","GOODSSALESERVICERENDERCASH":"GoodsSaleServiceRenderCash","NETDEPOSITINCREASE":"NetDepositIncrease","NETBORROWINGFROMCENTRALBANK":"NetBorrowingFromCentralBank","NETBORROWINGFROMFINANCECO":"NetBorrowingFromFinanceCo","NETDECLOANANDADVANCE":"NetDecLoanAndAdvance","NETDECREASEINCBANDIB":"NetDecreaseInCBAndIB","NETORIGINALINSURANCECASH":"NetOriginalInsuranceCash","NETREINSURANCECASH":"NetReinsuranceCash","NETINSURERDEPOSITINVESTMENT":"NetInsurerDepositInvestment","NETINCBORFUNDS":"NetIncBorFunds","NETDECFUNDLENDING":"NetDecFundLending","NETDECFINANCIALASSET":"NetDecFinancialAsset","NETDECCAPRESBUSOPER":"NetDecCapResBusOper","NETBUYBACK":"NetBuyBack","NETCASHRECINVTS":"NetCashRecInVTS","NETCASHRECAGEUTS":"NetCashRecAgeUTS","NETDEALTRADINGASSETS":"NetDealTradingAssets","NETDECFINASSTRAPURP":"NetDecFinAssTraPurp","NETINCFINLIATRAPURP":"NetIncFinLiaTraPurp","INTERESTANDCOMMISSIONCASHIN":"InterestAndCommissionCashIn","TAXLEVYREFUND":"TaxLevyRefund","DRAWBACKLOANSCANCELED":"DrawBackLoansCanceled","OTHERCASHINRELATEDOPERATE":"OtherCashInRelatedOperate","SPECIALITEMSOCIF":"SpecialItemsOCIF","ADJUSTMENTITEMSOCIF":"AdjustmentItemsOCIF","SUBTOTALOPERATECASHINFLOW":"SubtotalOperateCashInflow","GOODSSERVICESCASHPAID":"GoodsServicesCashPaid","BFLAFVALONPLCHANGE":"BFLAFValOnPLChange","NETDECBORROWFROMCB":"NetDecBorrowFromCB","NETDECBORFROMFINANCECO":"NetDecBorFromFinanceCo","NETLOANANDADVANCEINCREASE":"NetLoanAndAdvanceIncrease","NETDEPOSITINCBANDIB":"NetDepositInCBAndIB","ORIGINALCOMPENSATIONPAID":"OriginalCompensationPaid","POLICYDIVIDENDCASHPAID":"PolicyDividendCashPaid","NETCASHFORREINSURANCE":"NetCashForReinsurance","NETDECINSURDPSTINVEST":"NetDecInsurDPSTInvest","NETDECBORROWINGCAPITAL":"NetDecBorrowingCapital","NETLENDCAPITAL":"NetLendCapital","NETINCFINANCIALASSET":"NetIncFinancialAsset","NETINCCAPRESBUSOPER":"NetIncCapResBusOper","NETDECOFBUYBACK":"NetDecOfBuyBack","NETCASHPAIDINVTS":"NetCashPaidInVTS","NETCASHPAYAGEUTS":"NetCashPayAgeUTS","NETDECDEALTRADEASSETS":"NetDecDealTradeAssets","NETINCFINASSTRAPURP":"NetIncFinAssTraPurp","NETDECFINLIATRAPURP":"NetDecFinLiaTraPurp","COMMISSIONCASHPAID":"CommissionCashPaid","STAFFBEHALFPAID":"StaffBehalfPaid","ALLTAXESPAID":"AllTaxesPaid","OPEANDADMEXPFORCASH":"OpeAndAdmExpForCash","OTHEROPERATECASHPAID":"OtherOperateCashPaid","SPECIALITEMSOCOF":"SpecialItemsOCOF","ADJUSTMENTITEMSOCOF":"AdjustmentItemsOCOF","SUBTOTALOPERATECASHOUTFLOW":"SubtotalOperateCashOutflow","ADJUSTMENTITEMSNOCF":"AdjustmentItemsNOCF","NETOPERATECASHFLOW":"NetOperateCashFlow","INVESTWITHDRAWALCASH":"InvestWithdrawalCash","INVESTPROCEEDS":"Investproceeds","FIXINTANOTHERASSETDISPOCASH":"FixIntanOtherAssetDispoCash","NETCASHDEALSUBCOMPANY":"NetCashDealSubCompany","OTHERCASHFROMINVESTACT":"OtherCashFromInvestAct","SPECIALITEMSICIF":"SpecialItemsICIF","ADJUSTMENTITEMSICIF":"AdjustmentItemsICIF","SUBTOTALINVESTCASHINFLOW":"SubtotalInvestCashInflow","FIXINTANOTHERASSETACQUICASH":"FixIntanOtherAssetAcquiCash","INVESTCASHPAID":"InvestCashPaid","NETINCCAPRESBUSINV":"NetIncCapResBusInv","IMPAWNEDLOANNETINCREASE":"ImpawnedLoanNetIncrease","NETCASHFROMSUBCOMPANY":"NetCashFromSubCompany","OTHERCASHTOINVESTACT":"OtherCashToInvestAct","SPECIALITEMSICOF":"SpecialItemsICOF","ADJUSTMENTITEMSICOF":"AdjustmentItemsICOF","SUBTOTALINVESTCASHOUTFLOW":"SubtotalInvestCashOutflow","ADJUSTMENTITEMSNICF":"AdjustmentItemsNICF","NETINVESTCASHFLOW":"NetInvestCashFlow","CASHFROMINVEST":"CashFromInvest","CASHFROMMINOSINVESTSUB":"CashFromMinoSInvestSub","CASHFROMBORROWING":"CashFromBorrowing","CASHFROMBONDSISSUE":"CashFromBondsIssue","CASHRECISSOTHEQUINS":"CashRecIssOthEquIns","NETBUYBACKFIN":"NetBuyBackFin","OTHERFINANCEACTCASH":"OtherFinanceActCash","SPECIALITEMSFCIF":"SpecialItemsFCIF","ADJUSTMENTITEMSFCIF":"AdjustmentItemsFCIF","SUBTOTALFINANCECASHINFLOW":"SubtotalFinanceCashInflow","BORROWINGREPAYMENT":"BorrowingRepayment","DIVIDENDINTERESTPAYMENT":"DividendInterestPayment","PROCEEDSFROMSUBTOMINOS":"ProceedsFromSubToMinoS","NETDECBUYBACKFIN":"NetDecBuyBackFin","OTHERFINANCEACTPAYMENT":"OtherFinanceActPayment","SPECIALITEMSFCOF":"SpecialItemsFCOF","ADJUSTMENTITEMSFCOF":"AdjustmentItemsFCOF","SUBTOTALFINANCECASHOUTFLOW":"SubtotalFinanceCashOutflow","ADJUSTMENTITEMSNFCF":"AdjustmentItemsNFCF","NETFINANCECASHFLOW":"NetFinanceCashFlow","EXCHANRATECHANGEEFFECT":"ExchanRateChangeEffect","OTHERITEMSEFFECTINGCE":"OtherItemsEffectingCE","ADJUSTMENTITEMSCE":"AdjustmentItemsCE","CASHEQUIVALENTINCREASE":"CashEquivalentIncrease","BEGINPERIODCASH":"BeginPeriodCash","OTHERITEMSEFFECTINGCEI":"OtherItemsEffectingCEI","ADJUSTMENTITEMSCEI":"AdjustmentItemsCEI","ENDPERIODCASHEQUIVALENT":"EndPeriodCashEquivalent","IFRECALCULATED":"IfRecalculated","DATAMARK":"DataMark","UPDATEMARK":"UpdateMark","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"QT_DailyQuote":{"INNERCODE":"InnerCode","TRADINGDAY":"TradingDay","PREVCLOSEPRICE":"PrevClosePrice","OPENPRICE":"OpenPrice","HIGHPRICE":"HighPrice","LOWPRICE":"LowPrice","CLOSEPRICE":"ClosePrice","TURNOVERVOLUME":"TurnoverVolume","TURNOVERVALUE":"TurnoverValue","TURNOVERDEALS":"TurnoverDeals"},"QT_HKDailyQuote":{"TRADINGDAY":"TradingDay","INNERCODE":"InnerCode","CLOSEPRICE":"ClosePrice","HIGHPRICE":"HighPrice","LOWPRICE":"LowPrice","TURNOVERVALUE":"TurnoverValue","TURNOVERVOLUME":"TurnoverVolume","LOT":"Lot","OPENPRICE":"OpenPrice","CHANGE":"Change","PREVCLOSEPRICE":"PrevClosePrice","PERATIO":"PERatio","DIVIDENDYIELD":"DividendYield","BIDVOLUME":"BidVolume","ASKVOLUME":"AskVolume","BIDPRICE":"BidPrice","ASKPRICE":"AskPrice","CHANGEPCT":"ChangePCT","CURRENCY":"Currency","ANNUALHIGH":"AnnualHigh","ANNUALLOW":"AnnualLow","MONTHHIGH":"MonthHigh","MONTHLOW":"MonthLow","CURRENCYUNITCODE":"CurrencyUnitCode","MARK":"Mark","NEXPREVCLOSEPRICE":"NExPrevClosePrice"},"QT_HKDailyQuoteIndex":{"INNERCODE":"InnerCode","TRADINGDAY":"TradingDay","CLOSEPRICE":"ClosePrice","MINPRICECHG":"MinPriceChg","TURNOVERVOLUME":"TurnoverVolume","TURNOVERVALUE":"TurnoverValue","HKSTKSHARES":"HKStkShares","HKSTKMV":"HKStkMV","NOTHKSTKSHARES":"NotHKStkShares","ASHARES":"Ashares","BSHARES":"Bshares","TURNOVERRATE":"TurnoverRate","PERATIO":"PERatio","UPDATETIME":"UpdateTime","DIVIDENDRATIOFY":"DividendRatioFY","DIVIDENDRATIORW":"DividendRatioRW","LIMITEDSHARES":"LimitedShares","NEGOTIABLEMV":"NegotiableMV","INSERTTIME":"InsertTime","YVOLATILITY":"Yvolatility"},"QT_IndexQuote":{"INNERCODE":"InnerCode","TRADINGDAY":"TradingDay","PREVCLOSEPRICE":"PrevClosePrice","OPENPRICE":"OpenPrice","HIGHPRICE":"HighPrice","LOWPRICE":"LowPrice","CLOSEPRICE":"ClosePrice","TURNOVERVOLUME":"TurnoverVolume","TURNOVERVALUE":"TurnoverValue","TURNOVERDEALS":"TurnoverDeals","CHANGEPCT":"ChangePCT","NEGOTIABLEMV":"NegotiableMV"},"QT_OSIndexQuote":{"INDEXCODE":"IndexCode","TRADINGDAY":"TradingDay","REVEALINDICES":"RevealIndices","REVEALINSTICODE":"RevealInstiCode","TRANSCURRENCY":"TransCurrency","PREVCLOSEPRICE":"PrevClosePrice","OPENPRICE":"OpenPrice","HIGHPRICE":"HighPrice","LOWPRICE":"LowPrice","CLOSEPRICE":"ClosePrice","TURNOVERVOLUME":"TurnoverVolume","TURNOVERVALUE":"TurnoverValue","CHANGEOF":"ChangeOF","CHANGEPCT":"ChangePCT","UPDATETIME":"UpdateTime","INSERTTIME":"InsertTime"},"QT_PriceLimit":{"INNERCODE":"InnerCode","TRADINGDAY":"TradingDay","PREVCLOSEPRICE":"PrevClosePrice","PRICECEILING":"PriceCeiling","PRICEFLOOR":"PriceFloor","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","BUYNUMUNIT":"BuyNumUnit","SELLNUMUNIT":"SellNumUnit","LMTORDMIN":"LmtOrdMin","LMTORDMAX":"LmtOrdMax","MKTORDMIN":"MktOrdMin","MKTORDMAX":"MktOrdMax"},"QT_StockAdjustFactor":{"INNERCODE":"InnerCode","EXDIVIDATE":"ExDiviDate","ADJUSTINGFACTOR":"AdjustingFactor","UPDATETIME":"UpdateTime","INSERTTIME":"InsertTime"},"SecuMain":{"INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","SECUCODE":"SecuCode","CHINAME":"ChiName","CHINAMEABBR":"ChiNameAbbr","ENGNAME":"EngName","ENGNAMEABBR":"EngNameAbbr","SECUABBR":"SecuAbbr","CHISPELLING":"ChiSpelling","SECUMARKET":"SecuMarket","SECUCATEGORY":"SecuCategory","LISTEDDATE":"ListedDate","LISTEDSECTOR":"ListedSector","LISTEDSTATE":"ListedState","EXTENDEDABBR":"ExtendedAbbr","EXTENDEDSPELLING":"ExtendedSpelling"},"US_CapEvents":{"INNERCODE":"InnerCode","SECUMARKET":"SecuMarket","EVENTTYPE":"EventType","EVENTSUPPLEMENTF":"EventSupplementF","EVENTCODE":"EventCode","IFCOMPLETE":"IFComplete","PUBDATE":"PubDate","RIGHTREGDATE":"RightRegDate","EFFECTIVEDATE":"EffectiveDate","EXDIVIDATE":"ExDiviDate","FIRSTDAYONEWSHARE":"FirstDayONewShare","RIGHTSTRANSFERDEADLINE":"RightsTransferDeadline","RIGHTSLASTTRADINGDAY":"RightsLastTradingday","SHARECHANGERATIOX":"SharechangeRatioX","SHARECHANGERATIOY":"SharechangeRatioY","ADJUSTMENTFACTOR":"AdjustmentFactor","ISSUEPRICE":"IssuePrice","ISSUEPRICECURRENCY":"IssuePriceCurrency","EXRIGHTLASTDAYPRICE":"ExRightLastDayPrice","ERLASTDAYPRICECURR":"ERLastDayPriceCurr","EXRIGHTSPRICE":"ExRightsPrice","EXRIGHTSPRICECURR":"ExRightsPriceCurr","NUMBEROFSTAGES":"NumberOfStages","FIRSTPAYMENTDATE":"FirstPaymentDate","FIRSTPAYMENTAMOUNT":"FirstPaymentAmount","COMPLEXEVENTSCOMP":"ComplexEventsComp","COMPLEVEISSBENCHMARK":"ComplEveIssBenchmark","COMPLEXEVENTSCATEGORYF":"ComplexEventsCategoryF","COMPEVEOSHARECHGRATIOX":"CompEveOShareChgRatioX","COMPEVEOSHARECHGRATIOY":"CompEveOShareChgRatioY","COMPEVEOISSUEPRICE":"CompEveOIssuePrice","COMPEVEOISSUEPRICECURR":"CompEveOIssuePriceCurr","COMPLEXEVENTSCATEGORYS":"ComplexEventsCategoryS","COMPEVESSHARECHGRATIOX":"CompEveSShareChgRatioX","COMPEVESSHARECHGRATIOY":"CompEveSShareChgRatioY","COMPEVESISSUEPRICE":"CompEveSIssuePrice","COMPEVESISSUEPRICECURR":"CompEveSIssuePriceCurr","EVENTSUPPLEMENTS":"EventSupplementS","RELATEDAINNERCODE":"RelatedAInnerCode","RELATEDBINNERCODE":"RelatedBInnerCode","RELATEDCINNERCODE":"RelatedCInnerCode","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"US_CodeRelationship":{"CODEDEFINE":"CodeDefine","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","SECUMARKET":"SecuMarket","LISTEDSTATE":"ListedState","RELATEDINNERCODE":"RelatedInnerCode","RELATEDMARKET":"RelatedMarket","RELATEDLISTEDSTATE":"RelatedListedState","EFFECTIVEDATE":"EffectiveDate","EXPIRYDATE":"ExpiryDate","IFEFFECTED":"IfEffected","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","SECUCODE":"SecuCode","RELATEDSECUCODE":"RelatedSecuCode"},"US_CompanyChanges":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","INFOSOURCEDES":"InfoSourceDes","EVENT":"Event","EVENTDES":"EventDes","EVENTTYPE":"EventType","EVENTTYPEDES":"EventTypeDes","BEFORECHANGE":"BeforeChange","AFTERCHANGE":"AfterChange","CHANGECAUSE":"ChangeCause","EFFECTIVEDATE":"EffectiveDate","EXPIRYDATE":"ExpiryDate","IFEFFECTED":"IfEffected","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"US_DailyQuote":{"TRADINGDAY":"TradingDay","INNERCODE":"InnerCode","OPEN":"Open","HIGH":"High","LOW":"Low","CLOSE":"Close","VOLUME":"Volume","MARKETCAP":"MarketCap","SHAREOST":"ShareOST","UPDATETIME":"UpdateTime","PREVCLOSEPRICE":"PrevClosePrice","CHANGEPCT":"ChangePCT","AVGPRICE":"AvgPrice","TURNOVERVALUE":"TurnoverValue","CHANGEOF":"ChangeOF"},"US_Dividend":{"INNERCODE":"InnerCode","BONUSTYPE":"BonusType","SECUMARKET":"SecuMarket","DIRDECIPUBLDATE":"DirDeciPublDate","RIGHTREGDATE":"RightRegDate","EXRIGHTDATE":"ExRightDate","DIVIDENDPAYABLEDATE":"DividendPayableDate","FISCALYEAR":"FiscalYear","DISREPORTTYPE":"DisReportType","SPECFISCALYEARMARK":"SpecFiscalYearMark","DIVIDENDPS":"DividendPS","DIVIDENDUNIT":"DividendUnit","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"US_ExgIndustry":{"COMPANYCODE":"CompanyCode","INFOPUBLDATE":"InfoPublDate","STANDARD":"Standard","INDUSTRY":"Industry","IFEXECUTED":"IfExecuted","EFFECTIVEDATE":"EffectiveDate","CANCELDATE":"CancelDate","FIRSTINDUSTRYCODE":"FirstIndustryCode","FIRSTINDUSTRYNAME":"FirstIndustryName","SECONDINDUSTRYCODE":"SecondIndustryCode","SECONDINDUSTRYNAME":"SecondIndustryName","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"US_IPOIssue":{"INNERCODE":"InnerCode","ISSUEPROCESS":"IssueProcess","CURRENCY":"Currency","ISSUEMETHOD":"IssueMethod","ISSUESECUTYPE":"IssueSecuType","ISSUEPRICECEILING":"IssuePriceCeiling","ISSUEPRICEFLOOR":"IssuePriceFloor","PLANNEDISSUEPRICE":"PlannedIssuePrice","PLANNEDISSUEVOL":"PlannedIssueVol","PLANNEDPROCEEDS":"PlannedProceeds","ISSUEPRICE":"IssuePrice","ISSUEVOL":"IssueVol","IPOPROCEEDS":"IPOProceeds","SECUCODE":"SecuCode","LISTEDDATE":"ListedDate","PREPAREDLISTEXCHANGE":"PreparedListExchange","UNDERWRITER":"UnderWriter","RAISINGMETHOD":"RaisingMethod","RAISINGPURPOSE":"RaisingPurpose","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","PROSPECTUSPUBLDATE":"ProspectusPublDate","PRICINGDATE":"PricingDate","PAYDATE":"PayDate","PLANNEDSHSELLVOL":"PlannedSHSellVol","PLANNEDNETPROCEEDS":"PlannedNetProceeds","SHSELLVOL":"SHSellVol","OVERALLOTOPTION":"OverAllotOption","IPONETPROCEEDS":"IPONetProceeds"},"US_SecuChanges":{"INNERCODE":"InnerCode","INFOPUBLDATE":"InfoPublDate","INFOSOURCE":"InfoSource","INFOSOURCEDES":"InfoSourceDes","EVENT":"Event","EVENTDES":"EventDes","EVENTTYPE":"EventType","EVENTTYPEDES":"EventTypeDes","BEFORECHANGE":"BeforeChange","AFTERCHANGE":"AfterChange","CHANGECAUSE":"ChangeCause","EFFECTIVEDATE":"EffectiveDate","EXPIRYDATE":"ExpiryDate","IFEFFECTED":"IfEffected","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"US_SecuMain":{"INNERCODE":"InnerCode","SECUCODE":"SecuCode","SECUABBR":"SecuAbbr","CHISPELLING":"ChiSpelling","SECUCATEGORY":"SecuCategory","SECUMARKET":"SecuMarket","LISTEDSECTOR":"ListedSector","LISTEDDATE":"ListedDate","LISTEDSTATE":"ListedState","COMPANYCODE":"CompanyCode","UPDATETIME":"UpdateTime","DELISTINGDATE":"DelistingDate","INSERTTIME":"InsertTime","ENGNAME":"EngName","CHINAME":"ChiName"},"US_SecuMarking":{"INNERCODE":"InnerCode","CURRENCY":"Currency","IFINITIALISSUE":"IfInitialIssue","ADRPROPORTION":"ADRProportion","NEWREPORTYEAR":"NewReportYear","LISTEDSTATE":"ListedState","IFDUALLISTING":"IfDuallisting","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"US_ShareStru":{"INNERCODE":"InnerCode","COMPANYCODE":"CompanyCode","ENDDATE":"EndDate","COMPTOTALSHARE":"CompTotalShare","COMPINSIDHLDSHARE":"CompInsidHldShare","COMPFREEFLOAT":"CompFreeFloat","SECUTOTALSHARE":"SecuTotalShare","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime"},"LC_StockArchives":{"COMPANYCODE":"CompanyCode","STATE":"State","SECRETARYBD":"SecretaryBD","SECUAFFAIRSREPR":"SecuAffairsRepr","AUTHREPRSBD":"AuthReprSBD","CONTACTTEL":"ContactTel","CONTACTFAX":"ContactFax","CONTACTEMAIL":"ContactEmail","REGADDR":"RegAddr","REGZIPCODE":"RegZipCode","OFFICEADDR":"OfficeAddr","OFFICEZIPCODE":"OfficeZipCode","CONTACTADDR":"ContactAddr","CONATACTZIPCODE":"ConatactZipCode","EMAIL":"Email","WEBSITE":"Website","DISCLOSUREWEBSITES":"DisclosureWebsites","DISCLOSUREPAPERS":"DisclosurePapers","ESTABLISHMENTDATE":"EstablishmentDate","IREGPLACE":"IRegPlace","LEGALREPR":"LegalRepr","GENERALMANAGER":"GeneralManager","LEGALCONSULTANT":"LegalConsultant","ACCOUNTINGFIRM":"AccountingFirm","INDUCSRC":"InduCSRC","BUSINESSMAJOR":"BusinessMajor","BUSINESSMINOR":"BusinessMinor","ASHAREABBR":"AShareAbbr","ASTOCKCODE":"AStockCode","BSHAREABBR":"BShareAbbr","BSTOCKCODE":"BStockCode","HSHAREABBR":"HShareAbbr","HSTOCKCODE":"HStockCode","BRIEFINTROTEXT":"BriefIntroText","CHINAME":"ChiName","BUSINESSREGNUMBER":"BusinessRegNumber","SECRETARYBDTEL":"SecretaryBDTel","SECRETARYBDFAX":"SecretaryBDFax","SECRETARYBDEMAIL":"SecretaryBDEmail","SECUAFFAIRSREPRTEL":"SecuAffairsReprTel","SECUAFFAIRSREPRFAX":"SecuAffairsReprFax","SECUAFFAIRSREPREMAIL":"SecuAffairsReprEmail","CITYCODE":"CityCode","CDRSHAREABBR":"CDRShareAbbr","CDRSTOCKCODE":"CDRStockCode","EXTENDEDABBR":"ExtendedAbbr","UNPROFITABLEMARK":"UnprofitableMark","SPECIALVOTEMARK":"SpecialVoteMark","VIEMARK":"VIEMark","REDCHIPMARK":"RedChipMark","REGAREA":"RegArea"},"LC_STIBStockArchives":{"COMPANYCODE":"CompanyCode","CHINAME":"ChiName","ENGNAME":"EngName","ESTABLISHMENTDATE":"EstablishmentDate","IREGPLACE":"IRegPlace","CREDITCODE":"CreditCode","LEGALPERSONREPR":"LegalPersonRepr","REGCAPITAL":"RegCapital","REGADDR":"RegAddr","PROVINCE":"Province","CITY":"City","REGAREA":"RegArea","GENERALMANAGER":"GeneralManager","SECRETARYBD":"SecretaryBD","SECRETARYBDTEL":"SecretaryBDTel","SECRETARYBDFAX":"SecretaryBDFax","SECRETARYBDEMAIL":"SecretaryBDEmail","OFFICEADDR":"OfficeAddr","OFFICEZIPCODE":"OfficeZipCode","CONTACTADDR":"ContactAddr","CONTACTZIP":"ContactZip","CONTACTTEL":"ContactTel","CONTACTFAX":"ContactFax","EMAIL":"Email","WEBSITE":"Website","BRIEFINTROTEXT":"BriefIntroText","INSERTTIME":"InsertTime","UPDATETIME":"UpdateTime","AEXTENDEDABBR":"AExtendedAbbr","UNPROFITABLEMARK":"UnprofitableMark","SPECIALVOTEMARK":"SpecialVoteMark","REDCHIPMARK":"RedChipMark","CURRENCYUNIT":"CurrencyUnit"}}''')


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


def _rows_of(path: Path) -> int:
    """已存在分片的真实行数 —— --resume 跳过时要拿它填 manifest, 不能记 0。"""
    try:
        import pyarrow.parquet as pq
        return pq.ParquetFile(str(path)).metadata.num_rows
    except Exception:  # noqa: BLE001
        return 0


def _rename(df: pd.DataFrame, table: str) -> pd.DataFrame:
    """按字典写法还原列名。不动列的顺序和数量。

    两步:
    ① COLUMN_RENAME 把全大写还原成字典的驼峰 (INNERCODE → InnerCode)。
    ② 映射表没覆盖到的列, 把全小写的还原成大写。

    ★ 为什么需要第 ② 步: SQLAlchemy 的 Oracle 方言把「全大写」标识符当成大小写
      不敏感, 返回时折成小写。而 COLUMN_RENAME 是按"字典写法是混合大小写"生成的,
      字典里本来就全大写的列 (ID / JSID / XGRQ / EPS / ISIN / EBIT …) 一条映射都
      没有 —— 于是这些列一路小写落进 parquet。实测已落地 138 张里有 126 张中招,
      `id` / `jsid` 各 126 次、`xgrq` 45 次。这不是约定, 是漏改。
    """
    ren = {c: c.upper() for c in df.columns
           if c == c.lower() and c != c.upper()}      # 有字母且全小写 → 还原
    m = COLUMN_RENAME.get(table)
    if m:
        up = {c.upper(): c for c in df.columns}
        ren.update({up[k.upper()]: v for k, v in m.items() if k.upper() in up})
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
            dbt = _dbtypes_cached(engine, dataset["_table"])
            chunk = _coerce_by_db_types(_rename(chunk, dataset["_table"]), dbt)
            if schema is None:
                schema = _schema_from_db(chunk, dbt)     # 首选: 按库类型定死
            if schema is not None:
                try:
                    table = pa.Table.from_pandas(chunk, schema=schema, preserve_index=False)
                except Exception as e:       # noqa: BLE001
                    raise RuntimeError(
                        f"{dataset['_table']}: 这一片的数据装不进已定的 schema。"
                        f"{'库列类型取不到, 退回了按首片数据猜类型的老路 (见上面的「取列类型失败」告警) —— 只要库类型能取到就不会走到这里' if _dbtypes_cached(engine, dataset['_table']) == {} else '库类型与实际数据不符, 把这条报错发我'}"
                        f"。原始错误: {type(e).__name__}: {str(e)[:200]}") from e
            else:
                table = pa.Table.from_pandas(chunk, preserve_index=False)
            if writer is None:
                if schema is None:
                    # 退路: 库类型拿不到时才靠首片推断 (null 列提升为 float64)
                    fields = [pa.field(f.name, pa.float64(), nullable=True)
                              if pa.types.is_null(f.type) else f for f in table.schema]
                    schema = pa.schema(fields, metadata=table.schema.metadata)
                    table = table.cast(schema)
                writer = pq.ParquetWriter(str(tmp_path), schema, compression="zstd")
            elif table.schema != schema:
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
    except Exception as e:  # noqa: BLE001
        # 不静默: 拿不到类型 = 下面整套"按库类型定 schema"全部失效, 退回靠 chunk
        # 内容猜 —— 那正是 2026-09-09 那次 C_EX_Stock 导不出来的老路。
        _log(f"  ⚠ {table}: 取列类型失败, 本表退回按数据推断 schema "
             f"({type(e).__name__}: {str(e)[:100]})")
        return {}
    out = {}
    for col in desc or []:
        name, tcode = col[0], col[1]
        prec = col[4] if len(col) > 4 else None
        scale = col[5] if len(col) > 5 else None
        t = str(tcode).upper()
        if "DATE" in t or "TIMESTAMP" in t:
            out[name.upper()] = "date"
        elif "NUMBER" in t or "FLOAT" in t or "BINARY_DOUBLE" in t or "BINARY_FLOAT" in t:
            # 整数型 (标度 0) 落 int64, 带小数的落 double —— 与已落地的 126 张一致
            intish = (scale in (0, None)) and (prec is None or prec <= 19)
            out[name.upper()] = "int" if intish and "NUMBER" in t else "num"
        else:
            out[name.upper()] = "str"
    return out


def _arrow_type(kind: str):
    import pyarrow as pa
    return {"date": pa.timestamp("us"), "int": pa.int64(),
            "num": pa.float64(), "str": pa.large_string()}.get(kind)


def _schema_from_db(df, dbtypes: dict):
    """按**库里的列类型**定 arrow schema, 而不是靠这一片数据长什么样去猜。

    ★ 为什么必须这样: 按年分片是每年独立写的, 某一年某列恰好全空就会被推成
      null/double, 另一年有值则是 timestamp/int64 —— 同一张表的分片之间类型打架,
      整目录读就炸 (`Unsupported cast from timestamp[us] to double`)。
      已落地数据里能直接看到: 9-09 那批按年导的 5 张表全都有跨年漂移,
      9-10 走一次扫描(单一 schema)的 126 张一张都没有。
      库类型是全表唯一的事实, 据它定 schema, 分片之间天生一致。

    拿不到库类型时返回 None, 调用方退回原来的推断逻辑 (不因为取不到类型就不导)。
    """
    import pyarrow as pa
    if not dbtypes:
        return None
    fields = []
    for c in df.columns:
        t = _arrow_type(dbtypes.get(str(c).upper()))
        if t is None:                       # 库里没有这列 (理论上不会), 交给推断
            return None
        fields.append(pa.field(str(c), t, nullable=True))
    return pa.schema(fields)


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

    out_dir = staging / table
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
            print("\n[中断] 再次收到 Ctrl+C, 强制退出 (可能留下半成品分片, "
                  "但没有完成标记, --resume 会自动重导那张表)", flush=True)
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
    base = f"gild_export_{datetime.now():%Y%m%d_%H%M%S}"
    _warn_foreign_parts(output, base)
    tar_gz_path = output / f"{base}.tar.gz"
    print(f"\n[打包] 创建 tar.gz...", end="", flush=True)
    t0 = time.time()
    with tarfile.open(tar_gz_path, "w:gz", compresslevel=9) as tar:
        tar.add(str(staging), arcname="gild")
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
             {"y0": datetime(year, 1, 1), "y1": datetime(year + 1, 1, 1)}),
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

        python3 gild_export.py --bench QT_DailyQuote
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
#: `SELECT MIN(日期列) FROM 表` 在没有索引的大表上就是一次全表扫描, 74 张分年表
#: 每次 --resume 都重来一遍 —— 屏幕停在"[探测] …"很久不动, 看起来就像从头跑。
#: 起点是表的历史左端, 续跑期间不会变, 缓存即可。
PROBE_CACHE = "_probe.json"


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


#: 配置的年份列在这个实例上不存在时, 按这个顺序找替代 (聚源的常见写法)。
#: 本地数据字典比实例新是常态 —— wind 侧已两次撞上 (ChinaMutualFundShare.END_DT
#: 字典里有、实例报 ORA-00904; AShareDescription 少 IS_DELISTED)。聚源同理,
#: 且这次要导的 9 张科创板/资金流表从没实测过, 更需要兜底。
YEAR_COL_FALLBACKS = (
    "TRADINGDAY", "TRADINGDATE", "TRADEDATE", "ENDDATE", "INFOPUBLDATE",
    "PUBLDATE", "EXDIVIDATE", "REPORTDATE", "STATDATE", "EFFECTIVEDATE",
    "DECLAREDATE", "INDATE", "INSERTTIME", "UPDATETIME",
)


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
            # 写回 TABLES: run_task 建 SQL、_task_path 起 NULL 片文件名、
            # _save_scan_split 找分流列读的都是它, 只改 plan 会对不上
            TABLES[t]["year_col"] = eff
        need_probe = [t for t in need_probe if ycols[t]]

    starts: dict[str, int | None] = {}
    if not dry_run:
        # --resume 复用上一轮的探测结果 —— 起点是表的历史左端, 续跑期间不会变,
        # 而每次重探在无索引大表上就是一次全表扫描 × 表数。
        cached = _load_probe_cache(staging) if resume else {}
        hit = [t for t in need_probe if t in cached]
        if hit:
            print(f"[探测] 复用上一轮结果 {len(hit)} 张 (--resume)")
            starts.update({t: cached[t] for t in hit})
            need_probe = [t for t in need_probe if t not in cached]
    if need_probe and not dry_run:
        print(f"[探测] {len(need_probe)} 张分年表的起点 (并发 {workers})...", flush=True)
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_probe_min_year_of, engine, t, TABLES[t]["year_col"]): t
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
                return (staging / t / SCAN_DONE).exists()
            return _task_path(staging, t, y).exists()
        plan = [(t, y) for t, y in plan if not _done(t, y)]
        if before - len(plan):
            print(f"[续跑] 跳过已存在的 {before - len(plan)} 个分片")
    return plan


def _task_path(staging: Path, table: str, year) -> Path:
    if year == "__SCAN__":
        return staging / table          # 目录, scan 模式产出多个文件
    if year is None:
        return staging / table / "all.parquet"
    if year == "__NULL__":
        ycol = TABLES[table]["year_col"]
        return staging / table / f"_null_{ycol.lower()}.parquet"
    return staging / table / f"{year}.parquet"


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
        params = {"y0": datetime(year, 1, 1), "y1": datetime(year + 1, 1, 1)}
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="+", help="只导指定表 (表名, 非数据集名)")
    ap.add_argument("--exclude", nargs="+")
    ap.add_argument("--years", metavar="SPEC", help="只导指定年份, 如 2020-2024 或 1995,2003")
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
                    help="并发连接数 (默认 2)。聚源是共享库, 调高前先确认不会挤占他人")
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
                  f"有完成标记的表会跳过, 没导完的整张重来。"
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
