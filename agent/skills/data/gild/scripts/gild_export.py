#!/usr/bin/env python3
"""聚源数据库一键导出脚本（自包含，单文件部署）。

> AQH 内置 (2026-05-12 从 AlchemistAutoQuant 物理迁移)
> 配套位置: agent/plugins/common/auto-data/skills/gild/scripts/gild_export.py
> 本机导入侧: agent/plugins/common/auto-data/skills/gild/scripts/{gild_import,gild_merge_incr,merge_adj_factor,validate_import}.py
> 远端导出 → 邮件搬运 tar.gz → AQH 本地 gild_import → .data/raw/gild/
> STIB (科创板) 已合并到本主流程, 无需独立 backfill 脚本

将此文件复制到聚源数据库 (Oracle 11.x) 可达的环境中执行 (非 AQH 本机)。
Oracle 11.x → parquet (zstd) → tar.gz → ≤48MB 分片 → 邮件搬运。

依赖 (仅在远端 Oracle 服务器侧): pip install oracledb sqlalchemy pandas pyarrow

用法:
    python3 gild_export.py --list
    python3 gild_export.py --only bs is cf notes_bs notes_is fund_portfolio index_members index_weight
    python3 gild_export.py --only bs is cf --year-start 2015
    python3 gild_export.py --dry-run --only bs
    python3 gild_export.py --max-mb 40

    # 增量模式 — 仅导出最近 N 天 (默认 10), by_year 变为 date >= SYSDATE-N:
    python3 gild_export.py --incremental
    python3 gild_export.py -i 15               # 最近 15 天
    python3 gild_export.py -i --only stock_quote_1d valuation_1d fund_nav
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
import time
import traceback
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

import pandas as pd

# oracledb / sqlalchemy 仅在远端 Oracle 服务器上需要;
# AQH 本机用 --list / --dry-run 时不应触发 ImportError.
try:
    import oracledb
    from sqlalchemy import create_engine, text
    _HAS_ORACLE = True
except ImportError:
    oracledb = None
    create_engine = None
    text = None
    _HAS_ORACLE = False

# =============================================================================
# 配置区
# =============================================================================
# Oracle Thick Mode (需要 Oracle Instant Client)
ORACLE_CLIENT_DIR = None  # 如需指定: "/path/to/oracle/client"
if _HAS_ORACLE:
    oracledb.init_oracle_client(config_dir=ORACLE_CLIENT_DIR)

# 聚源落地库连接 (Oracle 11.x) — 凭据不硬编码, 运行时解析 (见 resolve_conn_str)。
# 本脚本自包含, 会被 cp 到远端 Oracle 环境执行, 因此不依赖 AQH 的 config 层。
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

# 年份范围 (时序数据按年导出)
YEAR_END = datetime.now().year + 1

# 输出
OUTPUT_DIR = Path("./gild_packages")
STAGING_DIR = Path("./gild_staging")
MAX_MB = 48  # 每包上限 (MB)，留 2MB headroom

# Schema 前缀 (如果聚源表在独立 schema 下，设置如 "JYDB.")
TABLE_SCHEMA = ""


# =============================================================================
# 工具函数
# =============================================================================
def T(name: str) -> str:
    return f"{TABLE_SCHEMA}{name}" if TABLE_SCHEMA else name


def to_snake_case(name: str) -> str:
    if not name:
        return name
    if "_" in name and name == name.lower():
        return name
    if name.isupper() or (not any(c.islower() for c in name)):
        return name.lower()
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    s = re.sub(r"([a-z\d])([A-Z])", r"\1_\2", s)
    return s.lower()


def _sql_to_incremental(sql: str, lookback_days: int, override_date_expr: str | None = None):
    """将 by_year SQL 的 EXTRACT(YEAR FROM x)=:year 替换为披露日 >= SYSDATE - N。

    Args:
        sql: 原 by_year SQL
        lookback_days: 回溯天数
        override_date_expr: 可选, 用此列代替自动检测的 EXTRACT 列做增量过滤
                             (财报数据应传 't.InfoPublDate' 而非默认 t.EndDate, 否则错过跨年披露)

    Returns (modified_sql, date_col_snake) or None if no year filter found.
    """
    m = re.search(r"EXTRACT\(YEAR FROM (\S+)\)\s*=\s*:year", sql)
    if not m:
        return None
    date_expr = m.group(1)
    # 增量过滤列: 优先用 override (披露日), 兜底原检测列 (报告期)
    filter_expr = override_date_expr or date_expr
    new_sql = re.sub(
        r"EXTRACT\(YEAR FROM \S+\)\s*=\s*:year",
        f"{filter_expr} >= TRUNC(SYSDATE) - {lookback_days}",
        sql,
    )
    # parquet 落地的 date_col 仍用原列 (做主键/分区), 不受过滤列影响
    col_name = date_expr.split(".")[-1]
    alias_m = re.search(re.escape(date_expr) + r"\s+AS\s+(\w+)", sql, re.IGNORECASE)
    if alias_m:
        col_name = alias_m.group(1)
    return new_sql, to_snake_case(col_name)


def _sql_add_since_filter(sql: str, since_col: str, lookback_days: int) -> str:
    """为 snapshot SQL 追加 since_col >= SYSDATE-N 过滤。

    在 ORDER BY 前插入 WHERE/AND 子句。
    since_col: 带表别名的 Oracle 列表达式 (如 'sa.XGRQ' / 't.UpdateTime')。
    """
    condition = f"{since_col} >= TRUNC(SYSDATE) - {lookback_days}"
    # 已有 WHERE: 追加 AND
    if re.search(r"\bWHERE\b", sql, re.IGNORECASE):
        sql = re.sub(r"\bORDER BY\b", f"AND {condition}\nORDER BY", sql, flags=re.IGNORECASE)
    # 有 ORDER BY 无 WHERE: 在 ORDER BY 前加 WHERE
    elif re.search(r"\bORDER BY\b", sql, re.IGNORECASE):
        sql = re.sub(r"\bORDER BY\b", f"WHERE {condition}\nORDER BY", sql, flags=re.IGNORECASE)
    else:
        sql = sql.rstrip() + f"\nWHERE {condition}"
    return sql


# =============================================================================
# SQL 定义
# =============================================================================
def _sql_stock_basic():
    """A 股证券主表 + 公司概况 (主板/创业板/科创板/北交所统一).
    主表: LC_StockArchives (sa, 55 列); 科创板独立表: LC_STIBStockArchives (sas, 36 列).
    UNION ALL 合并; 字段以主表为准, STIB 独有列保留 (CreditCode/RegCapital/CurrencyUnit), 主表独有列在 STIB 行 NULL.
    所有 LB 字段加 CT_SystemConst JOIN, 派生 *_name 列."""
    return f"""
WITH base AS (
    -- 主板/创业板 (LC_StockArchives)
    SELECT
        sm.SecuCode AS secu_code,
        sm.SecuAbbr AS secu_abbr,
        CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
        sm.ListedDate AS listed_date,
        sm.ListedState AS listed_state,
        sm.ListedSector AS listed_sector,
        sa.CompanyCode AS company_code,
        sa.ChiName AS chi_name,
        sa.ExtendedAbbr AS extended_abbr,
        sa.UnprofitableMark AS unprofitable_mark,
        sa.SpecialVoteMark AS special_vote_mark,
        sa.VIEMark AS vie_mark,
        sa.RedChipMark AS red_chip_mark,
        sa.State AS state,
        sa.CityCode AS city_code,
        sa.RegArea AS reg_area,
        sa.SecretaryBD AS secretary_bd,
        sa.SecretaryBDTel AS secretary_bd_tel,
        sa.SecretaryBDEmail AS secretary_bd_email,
        sa.SecuAffairsRepr AS secu_affairs_repr,
        sa.ContactTel AS contact_tel,
        sa.ContactFax AS contact_fax,
        sa.ContactEmail AS contact_email,
        sa.RegAddr AS reg_addr,
        sa.OfficeAddr AS office_addr,
        sa.Email AS email,
        sa.Website AS website,
        sa.DisclosureWebsites AS disclosure_websites,
        sa.EstablishmentDate AS establishment_date,
        sa.LegalRepr AS legal_repr,
        sa.GeneralManager AS general_manager,
        sa.LegalConsultant AS legal_consultant,
        sa.AccountingFirm AS accounting_firm,
        sa.InduCSRC AS indu_csrc,
        sa.BusinessMajor AS business_major,
        sa.AShareAbbr AS a_share_abbr,
        sa.AStockCode AS a_stock_code,
        sa.HShareAbbr AS h_share_abbr,
        sa.HStockCode AS h_stock_code,
        sa.BriefIntroText AS brief_intro_text,
        sa.XGRQ AS xgrq,
        -- STIB 独有列 — 主板行 NULL
        CAST(NULL AS VARCHAR2(50)) AS credit_code,
        CAST(NULL AS NUMBER(19,4)) AS reg_capital,
        CAST(NULL AS NUMBER(10)) AS currency_unit
    FROM {T('SecuMain')} sm
    JOIN {T('LC_StockArchives')} sa ON sm.CompanyCode = sa.CompanyCode

    UNION ALL

    -- 科创板 (LC_STIBStockArchives) — 字段名差异已映射对齐
    SELECT
        sm.SecuCode AS secu_code,
        sm.SecuAbbr AS secu_abbr,
        'SH' AS exchange,
        sm.ListedDate AS listed_date,
        sm.ListedState AS listed_state,
        sm.ListedSector AS listed_sector,
        sas.CompanyCode AS company_code,
        sas.ChiName AS chi_name,
        sas.AExtendedAbbr AS extended_abbr,
        sas.UnprofitableMark AS unprofitable_mark,
        sas.SpecialVoteMark AS special_vote_mark,
        CAST(NULL AS VARCHAR2(10)) AS vie_mark,         -- STIB 无 VIEMark
        sas.RedChipMark AS red_chip_mark,
        sas.Province AS state,                          -- STIB: Province ↔ 主表 State
        sas.City AS city_code,                          -- STIB: City ↔ 主表 CityCode
        sas.RegArea AS reg_area,                        -- STIB 有 RegArea
        sas.SecretaryBD AS secretary_bd,
        sas.SecretaryBDTel AS secretary_bd_tel,
        sas.SecretaryBDEmail AS secretary_bd_email,
        CAST(NULL AS VARCHAR2(100)) AS secu_affairs_repr, -- STIB 无 SecuAffairsRepr
        sas.ContactTel AS contact_tel,
        sas.ContactFax AS contact_fax,
        sas.Email AS contact_email,                     -- STIB: Email ↔ 主表 ContactEmail
        sas.RegAddr AS reg_addr,
        sas.OfficeAddr AS office_addr,
        sas.Email AS email,
        sas.Website AS website,
        CAST(NULL AS VARCHAR2(200)) AS disclosure_websites, -- STIB 无 DisclosureWebsites
        sas.EstablishmentDate AS establishment_date,
        sas.LegalPersonRepr AS legal_repr,              -- STIB: LegalPersonRepr ↔ 主表 LegalRepr
        sas.GeneralManager AS general_manager,
        CAST(NULL AS VARCHAR2(100)) AS legal_consultant, -- STIB 无 LegalConsultant
        CAST(NULL AS VARCHAR2(100)) AS accounting_firm, -- STIB 无 AccountingFirm
        CAST(NULL AS NUMBER(10)) AS indu_csrc,          -- STIB 无 InduCSRC
        TO_CLOB(NULL) AS business_major,                -- STIB 无 BusinessMajor (主表为 CLOB)
        sas.AExtendedAbbr AS a_share_abbr,              -- STIB: AExtendedAbbr 即 A股简称
        sm.SecuCode AS a_stock_code,                    -- STIB 无 AStockCode, 用 SecuMain.SecuCode
        CAST(NULL AS VARCHAR2(20)) AS h_share_abbr,
        CAST(NULL AS VARCHAR2(10)) AS h_stock_code,
        sas.BriefIntroText AS brief_intro_text,
        sas.UpdateTime AS xgrq,                         -- STIB: UpdateTime ↔ 主表 XGRQ
        sas.CreditCode AS credit_code,
        sas.RegCapital AS reg_capital,
        sas.CurrencyUnit AS currency_unit
    FROM {T('SecuMain')} sm
    JOIN {T('LC_STIBStockArchives')} sas ON sm.CompanyCode = sas.CompanyCode

)
SELECT
    b.*,
    ac1.AreaChiName AS state_name,
    ac2.AreaChiName AS city_name,
    ac3.AreaChiName AS reg_area_name,
    ci.IndustryName AS industry_csrc_name,
    cst_lstst.MS AS listed_state_name,
    cst_lstsec.MS AS listed_sector_name,
    cst_cur.MS AS currency_unit_name
FROM base b
LEFT JOIN {T('LC_AreaCode')} ac1 ON b.state = ac1.AreaInnerCode
LEFT JOIN {T('LC_AreaCode')} ac2 ON b.city_code = ac2.AreaInnerCode
LEFT JOIN {T('LC_AreaCode')} ac3 ON b.reg_area = ac3.AreaInnerCode
LEFT JOIN {T('CT_IndustryType')} ci ON b.indu_csrc = ci.IndustryNum AND ci.Standard = 1
LEFT JOIN {T('CT_SystemConst')} cst_lstst  ON cst_lstst.DM = b.listed_state AND cst_lstst.LB = 1176
LEFT JOIN {T('CT_SystemConst')} cst_lstsec ON cst_lstsec.DM = b.listed_sector AND cst_lstsec.LB = 207
LEFT JOIN {T('CT_SystemConst')} cst_cur    ON cst_cur.DM = b.currency_unit AND cst_cur.LB = 1068
ORDER BY b.secu_code"""


# ── 美股 (US_*) ───────────────────────────────────────────────────────────────
# 聚源美股库分组: 基本资料(157) / 行情交易(159) / 融资分红(160) / 公司行为(4065)
#
# 全类别口径 (2026-09-03 起): 不再过滤 SecuCategory —— 普通股74 / ADR75 / 优先股55 /
#   ETF62 / 临时证券78 / GDR101 / 其他DR 201-208 全量收录, 消费端按 secucategory 列自行过滤。
# 主键纪律: secucode 会被退市公司复用 (主表 1.8k 行重复), innercode 才是稳定主键,
#   所有美股表一律导出 innercode; 关联历史行情/事件必须用 innercode。
# 市场范围: US_SecuMain 是"美国等境外市场"主表, 含约 700 行非美交易所证券
#   (新加坡/台湾/澳洲等)。不在 SQL 层裁剪, 保留 secumarket 列供下游过滤
#   (美国市场: 76-AMEX / 77-NASDAQ / 78-NYSE / 79-其他 / 91-OTCBB / 92-OtherOTC /
#    360-NYSE Arca / 370-BATS / 420/430/440 / 460-OTC)。


def _sql_us_stock_basic():
    """美股证券主表 (US_SecuMain, table_id=896, 全证券类别, 1899 至今)。"""
    return f"""
SELECT sm.InnerCode, sm.SecuCode, sm.EngName, sm.ChiName, sm.SecuAbbr, sm.ChiSpelling,
    sm.SecuCategory,
    cst_cat.MS AS secu_category_name,
    sm.SecuMarket,
    cst_mkt.MS AS secu_market_name,
    sm.ListedSector,
    cst_sec.MS AS listed_sector_name,
    sm.ListedDate, sm.DelistingDate,
    sm.ListedState,
    cst_st.MS AS listed_state_name,
    sm.CompanyCode, sm.ISIN,
    sm.InsertTime, sm.UpdateTime
FROM {T('US_SecuMain')} sm
LEFT JOIN {T('CT_SystemConst')} cst_cat ON cst_cat.DM = sm.SecuCategory AND cst_cat.LB = 1177
LEFT JOIN {T('CT_SystemConst')} cst_mkt ON cst_mkt.DM = sm.SecuMarket AND cst_mkt.LB = 201
LEFT JOIN {T('CT_SystemConst')} cst_sec ON cst_sec.DM = sm.ListedSector AND cst_sec.LB = 207
LEFT JOIN {T('CT_SystemConst')} cst_st ON cst_st.DM = sm.ListedState AND cst_st.LB = 1176
ORDER BY sm.SecuCode"""


def _sql_us_stock_quote_1d():
    """美股日行情 (US_DailyQuote, table_id=903, 全证券类别, 1990 至今).

    对比旧版: 去掉 SecuCategory=74 过滤, 补 innercode / secucategory /
    avgprice / changeof / epsttm / shareost 六列。口径变更后需全量重导。
    """
    return f"""
SELECT sm.InnerCode, sm.SecuCode, sm.SecuMarket, sm.SecuCategory,
    q.TradingDay, q.Open, q.High, q.Low, q.Close,
    q.PrevClosePrice, q.AvgPrice,
    q.Volume, q.TurnoverValue,
    q.ChangeOF, q.ChangePCT,
    q.EPSTTM, q.MarketCap, q.ShareOST
FROM {T('US_DailyQuote')} q
LEFT JOIN {T('US_SecuMain')} sm ON q.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, sm.SecuCode"""


def _probe_us_stock_quote_1d():
    """查 US_DailyQuote 是否存在不在 US_SecuMain 的 innercode (--probe 用)。

    起因: 2026-09-04 复权表 us_stock_adj_quote_1d 落地后实测 7.33% 的行 innercode 不在
    US_SecuMain (2020-2026 涉及 863 个, 其中 399 只 2026 年仍在交易 —— 不是退市清理,
    是 US_SecuMain 有覆盖缺口)。而 us_stock_quote_1d 的 SQL 用的是 INNER JOIN,
    本地缓存里查不到这批 innercode —— 但本地无法区分两种成因:
      (a) US_DailyQuote 源表本就没有这些证券的行情 → 与 JOIN 无关, 无需处理;
      (b) 源表有, 被 INNER JOIN 过滤掉了 → 未复权行情少了数据, 该改 LEFT JOIN 重导。
    只有在库侧才能分辨, 故加此探测。
    """
    return [
        (
            "US_DailyQuote 孤儿行 (不在 US_SecuMain 的 innercode) 总量",
            f"""
SELECT COUNT(*) AS total_rows,
    SUM(CASE WHEN sm.InnerCode IS NULL THEN 1 ELSE 0 END) AS orphan_rows,
    COUNT(DISTINCT CASE WHEN sm.InnerCode IS NULL THEN q.InnerCode END) AS orphan_innercodes,
    MIN(CASE WHEN sm.InnerCode IS NULL THEN q.TradingDay END) AS orphan_min_day,
    MAX(CASE WHEN sm.InnerCode IS NULL THEN q.TradingDay END) AS orphan_max_day
FROM {T('US_DailyQuote')} q
LEFT JOIN {T('US_SecuMain')} sm ON q.InnerCode = sm.InnerCode""",
        ),
        (
            "对照: 复权表与未复权表的孤儿 innercode 是否同一批 (取 2026 年)",
            f"""
SELECT 'adj_quote' AS src,
    COUNT(DISTINCT aq.InnerCode) AS orphan_innercodes
FROM {T('US_AdjustedDailyQuote')} aq
LEFT JOIN {T('US_SecuMain')} sm ON aq.InnerCode = sm.InnerCode
WHERE sm.InnerCode IS NULL AND EXTRACT(YEAR FROM aq.TradingDay) = 2026
UNION ALL
SELECT 'raw_quote' AS src,
    COUNT(DISTINCT q.InnerCode) AS orphan_innercodes
FROM {T('US_DailyQuote')} q
LEFT JOIN {T('US_SecuMain')} sm ON q.InnerCode = sm.InnerCode
WHERE sm.InnerCode IS NULL AND EXTRACT(YEAR FROM q.TradingDay) = 2026""",
        ),
    ]


def _sql_us_stock_adj_quote_1d():
    """美股复权日行情 (US_AdjustedDailyQuote, 复权 OHLC).

    ★ 该表数据字典 (dd.gildata.com) 未收录, 表结构以用户提供的 DDL 为准 (2026-09-04)。
    与 US_DailyQuote (未复权) 同频, 主键多一层复权类型:
    源表 UNIQUE INDEX = (INNERCODE, TRADINGDAY, REHABILITYPE)。

    ★ 列名 REHABILITYPE 是源表原样拼写 (聚源少写一个 T), 不是 RehabilityType ——
      写成后者会 ORA-00904。落盘列名 rehabilitype。

    复权类型 (CT_SystemConst LB=2311 "复权类型", 与该列中文注释逐字吻合):
    字典定义 1=前复权 / 2=后复权 / 3=不复权; **本库实存只有 1 和 2, 无 3**。
    不做常量 JOIN 派生名列 —— 与 us_stock_quote_1d 带 secucategory 不带解码名一致,
    大表少一次 hash join, 映射写在 references/tables_us_stock.md。

    2026-09-04 probe 实测 (每类型各 35,122,570 行, 合计 7024 万; 25,777 只证券):
      - 覆盖 1980-07-28 ~ 2026-09-02, 比未复权 US_DailyQuote (1990起) 还早 10 年;
        1980-1996 量极小 (年 100~9000 行), 1997 起才上 37 万/年。
      - **LEFT JOIN 而非 JOIN**: 实测 2,574,993 行 (7.3%) 的 innercode 不在 US_SecuMain,
        INNER JOIN 会把它们静默丢掉。innercode 才是主键, secucode 只作展示,
        孤儿行保留 (secucode/secumarket/secucategory 为 NULL), 落地后再查其成因。
      - type=1 前复权锚定最新日, 任何新分红都会重算该票全部历史 —— 增量不友好;
        type=2 后复权锚定上市首日, 历史值恒定, 只追加新交易日 —— 增量友好。
        (AAPL 2020-08-31 4:1 拆股实测: type1 比值 4.1274 = 4 x 1.03185 累计分红;
         type2 比值 58.14 → 232.37, 差 4 倍, 232 倍对得上自 1980 年 224 倍拆股 + 分红)

    带 UpdateTime 的原因 (与 us_stock_quote_1d 的有意差异): 复权价是回溯性数据 ——
    一次拆股会重算该证券全部历史复权价, 按 TradingDay 做增量抓不到旧年份的修订,
    故声明 incr_pub_col=aq.UpdateTime, 并落盘该列供本地 merge 判定版本新旧。

    复权因子 (复权价 / 同日未复权价) 属加工口径, 由 matrix 层推导, raw 层只忠实落源表。
    ClosePrice 源表 NOT NULL; OpenPrice / HighPrice / LowPrice 可空。
    """
    return f"""
SELECT aq.InnerCode, sm.SecuCode, sm.SecuMarket, sm.SecuCategory,
    aq.TradingDay, aq.REHABILITYPE,
    aq.OpenPrice, aq.HighPrice, aq.LowPrice, aq.ClosePrice,
    aq.UpdateTime
FROM {T('US_AdjustedDailyQuote')} aq
LEFT JOIN {T('US_SecuMain')} sm ON aq.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM aq.TradingDay) = :year
ORDER BY aq.TradingDay, aq.InnerCode, aq.REHABILITYPE"""


def _probe_us_stock_adj_quote_1d():
    """US_AdjustedDailyQuote 口径探测 (--probe 用, 结果直接打印, 不落盘不搬运).

    字典未收录该表, 全量导出前必须实测三件事:
      ① REHABILITYPE 的取值域 (决定是否需要分类型裁剪, 直接影响体积);
      ② 时间覆盖与逐年行数 (决定 year_start 与分片数量, 即用户要发多少封邮件);
      ③ JOIN US_SecuMain 的孤儿行数 (正式 SQL 用 INNER JOIN, 孤儿会被静默丢弃)。
    """
    return [
        (
            "复权类型常量候选 (CT_SystemConst 全库搜 '复权'; 2026-09-04 实测 LB=2311 命中)",
            f"""
SELECT LB, DM, MS
FROM {T('CT_SystemConst')}
WHERE MS LIKE '%复权%'
ORDER BY LB, DM""",
        ),
        (
            "总览: 按复权类型 (全表扫描, 亿行量级预计数分钟)",
            f"""
SELECT aq.REHABILITYPE AS rehabilitype,
    MAX(cst.MS) AS lb2311_name,
    COUNT(*) AS row_cnt,
    COUNT(DISTINCT aq.InnerCode) AS innercode_cnt,
    MIN(aq.TradingDay) AS min_trading_day,
    MAX(aq.TradingDay) AS max_trading_day,
    SUM(CASE WHEN sm.InnerCode IS NULL THEN 1 ELSE 0 END) AS orphan_rows,
    SUM(CASE WHEN aq.OpenPrice IS NULL THEN 1 ELSE 0 END) AS null_open_rows,
    MAX(aq.UpdateTime) AS max_update_time
FROM {T('US_AdjustedDailyQuote')} aq
LEFT JOIN {T('US_SecuMain')} sm ON aq.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst ON cst.DM = aq.REHABILITYPE AND cst.LB = 2311
GROUP BY aq.REHABILITYPE
ORDER BY aq.REHABILITYPE""",
        ),
        (
            "逐年 x 复权类型 行数分布 (定 year_start 与分片规模)",
            f"""
SELECT EXTRACT(YEAR FROM aq.TradingDay) AS trading_year,
    aq.REHABILITYPE AS rehabilitype,
    COUNT(*) AS row_cnt
FROM {T('US_AdjustedDailyQuote')} aq
GROUP BY EXTRACT(YEAR FROM aq.TradingDay), aq.REHABILITYPE
ORDER BY trading_year, rehabilitype""",
        ),
        (
            "复权方向判读: AAPL 4:1 拆股 (2020-08-31 生效) 前后复权价 vs 未复权价",
            # 拆股窗口是判读 REHABILITYPE 语义最省事的样本。
            # 本地 us_eq_stock_quote_1d/2020.parquet 实测未复权基准 (innercode=7006136,
            # secucode='AAPL' + secumarket=77 唯一命中, 无 ticker 复用歧义):
            #   08-28 close=499.23 / 08-31 close=129.04  ← 4:1 拆股在 08-31 生效
            # 据此判读每个 rehabilitype (LB=2311 已给名, 这里做值层面的复核):
            #   拆股前显示 ~124.81 (=499.23/4)  → 前复权 (历史价向拆股后看齐)
            #   拆股后显示 ~516.16 (=129.04*4)  → 后复权 (新价向拆股前看齐)
            #   与 raw_close 全等                → 不复权
            f"""
SELECT aq.InnerCode, sm.SecuCode, aq.TradingDay, aq.REHABILITYPE,
    q.Close AS raw_close, aq.ClosePrice AS adj_close,
    q.Open AS raw_open, aq.OpenPrice AS adj_open
FROM {T('US_AdjustedDailyQuote')} aq
JOIN {T('US_SecuMain')} sm ON aq.InnerCode = sm.InnerCode
LEFT JOIN {T('US_DailyQuote')} q
    ON q.InnerCode = aq.InnerCode AND q.TradingDay = aq.TradingDay
WHERE sm.SecuCode = 'AAPL' AND sm.SecuMarket = 77
  AND aq.TradingDay BETWEEN DATE '2020-08-26' AND DATE '2020-09-03'
ORDER BY aq.TradingDay, aq.REHABILITYPE""",
        ),
    ]


def _sql_us_company_info():
    """美股公司概况 (US_CompanyInfo, table_id=895, 日更新).

    clob 取舍: 中文业务简介 BusinessDcrp 为 varchar2(3000) 直取;
    中文公司简介 BriefIntroText 是 clob, 用 DBMS_LOB.SUBSTR 截 3000 字符转 varchar2;
    英文 clob (BusinessDcrpEng / BriefIntroTextEng) 体积大且中文研究场景价值低, 不导出。
    """
    return f"""
SELECT ci.CompanyCode, ci.EngName, ci.EngNameAbbr, ci.ChiName,
    ci.CompanyType,
    cst_ct.MS AS company_type_name,
    ci.IfHeadOffice,
    ci.PEOAddress, ci.PEOCity, ci.PEOState, ci.PEOZip,
    ci.CountryCode, ci.PEOStatus,
    ci.PEOTel, ci.Fax, ci.LinkAddress,
    ci.EstablishmentDate, ci.EstablishmentDatePreci,
    ci.RegCountry, ci.RegState,
    ci.BusinessDcrp,
    DBMS_LOB.SUBSTR(ci.BriefIntroText, 3000, 1) AS brief_intro_text,
    ci.InsertTime, ci.UpdateTime
FROM {T('US_CompanyInfo')} ci
LEFT JOIN {T('CT_SystemConst')} cst_ct ON cst_ct.DM = ci.CompanyType AND cst_ct.LB = 2261
ORDER BY ci.CompanyCode"""


def _sql_us_stock_marking():
    """美股证券标识 (US_SecuMarking, table_id=2838): 交易币种 / 最新 ADR 比例 / 是否双重上市。"""
    return f"""
SELECT mk.InnerCode, sm.SecuCode, sm.SecuMarket,
    mk.Currency,
    cst_cur.MS AS currency_name,
    mk.IfInitialIssue, mk.ADRProportion, mk.NewReportYear,
    mk.ListedState,
    cst_st.MS AS listed_state_name,
    mk.IfDuallisting,
    mk.InsertTime, mk.UpdateTime
FROM {T('US_SecuMarking')} mk
LEFT JOIN {T('US_SecuMain')} sm ON mk.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_cur ON cst_cur.DM = mk.Currency AND cst_cur.LB = 1068
LEFT JOIN {T('CT_SystemConst')} cst_st ON cst_st.DM = mk.ListedState AND cst_st.LB = 1176
ORDER BY mk.InnerCode"""


def _sql_us_stock_adr_ratio():
    """美股 ADR 比例变更 (US_ADRRatioChange, table_id=2846, 2019-12-19 至今)。

    ADR 比例变更等同于一次拆并股, 复权计算需与 US_CapEvents 合并考虑。
    """
    return f"""
SELECT ar.InnerCode, sm.SecuCode, sm.SecuMarket,
    ar.InfoPublDate, ar.CurrentADRRatio, ar.BeforeADRRatio,
    ar.EffectiveDate, ar.ExpiryDate, ar.IfEffected,
    ar.InsertTime, ar.UpdateTime
FROM {T('US_ADRRatioChange')} ar
LEFT JOIN {T('US_SecuMain')} sm ON ar.InnerCode = sm.InnerCode
ORDER BY ar.InnerCode, ar.InfoPublDate"""


def _sql_us_stock_secu_changes():
    """美股证券事项变更 (US_SecuChanges, table_id=2171, 1921 至今).

    事项: 1100-上市变更 / 1200-交易要素; 类别: 1101-上市状态变更 /
    1201-证券代码变更 / 1202-ADR兑换比例变更。
    枚举描述直接用表自带的 EventDes / EventTypeDes (LB=2130 需 IVALUE 区分
    Event 与 EventType, 不做 CT_SystemConst JOIN 以免行重复)。
    """
    return f"""
SELECT sc.InnerCode, sm.SecuCode, sm.SecuMarket,
    sc.InfoPublDate, sc.InfoSource, sc.InfoSourceDes,
    sc.Event, sc.EventDes,
    sc.EventType, sc.EventTypeDes,
    sc.BeforeChange, sc.AfterChange, sc.ChangeCause,
    sc.EffectiveDate, sc.ExpiryDate, sc.IfEffected,
    sc.InsertTime, sc.UpdateTime
FROM {T('US_SecuChanges')} sc
LEFT JOIN {T('US_SecuMain')} sm ON sc.InnerCode = sm.InnerCode
ORDER BY sc.InnerCode, sc.EffectiveDate"""


def _sql_us_company_changes():
    """美股公司事项变更 (US_CompanyChanges, table_id=2172).

    覆盖: 中概股全部历史, 其余公司追溯到 2017 年。
    事项 1300-公司名称变更 / 1400-公司地址变更 / 9900-其他变更。
    """
    return f"""
SELECT cc.CompanyCode, ci.EngName AS company_eng_name,
    cc.InfoPublDate, cc.InfoSource, cc.InfoSourceDes,
    cc.Event, cc.EventDes,
    cc.EventType, cc.EventTypeDes,
    cc.BeforeChange, cc.AfterChange, cc.ChangeCause,
    cc.EffectiveDate, cc.ExpiryDate, cc.IfEffected,
    cc.InsertTime, cc.UpdateTime
FROM {T('US_CompanyChanges')} cc
LEFT JOIN {T('US_CompanyInfo')} ci ON cc.CompanyCode = ci.CompanyCode
ORDER BY cc.CompanyCode, cc.EffectiveDate"""


def _sql_us_stock_code_rel():
    """美股代码关联 (US_CodeRelationship, table_id=2174, 2008-03-06 至今).

    记录交易所/板块变更前后的 innercode 对应关系 —— 拼接跨市场迁移证券的
    连续行情序列必须用本表 (RelatedInnerCode 指向变更前的 US_DailyQuote 序列)。
    """
    return f"""
SELECT cr.InnerCode, cr.SecuCode, cr.CompanyCode,
    cr.CodeDefine,
    cst_cd.MS AS code_define_name,
    cr.InfoPublDate, cr.InfoSource,
    cr.SecuMarket, cr.ListedState,
    cr.RelatedInnerCode, cr.RelatedSecuCode,
    cr.RelatedMarket, cr.RelatedListedState,
    cr.EffectiveDate, cr.ExpiryDate, cr.IfEffected,
    cr.InsertTime, cr.UpdateTime
FROM {T('US_CodeRelationship')} cr
LEFT JOIN {T('CT_SystemConst')} cst_cd ON cst_cd.DM = cr.CodeDefine AND cst_cd.LB = 2137
ORDER BY cr.InnerCode, cr.EffectiveDate"""


def _sql_us_stock_ipo():
    """美股 IPO 发行与上市 (US_IPOIssue, table_id=2839, 2006-07-11 至今).

    募资用途 RaisingPurpose 为 clob, 截 3000 字符。
    """
    return f"""
SELECT ip.InnerCode, ip.SecuCode, sm.SecuMarket,
    ip.ProspectusPublDate, ip.PricingDate, ip.PayDate,
    ip.IssueProcess,
    cst_pr.MS AS issue_process_name,
    ip.Currency,
    cst_cur.MS AS currency_name,
    ip.IssueMethod,
    cst_im.MS AS issue_method_name,
    ip.IssueSecuType,
    ip.IssuePriceCeiling, ip.IssuePriceFloor, ip.PlannedIssuePrice,
    ip.PlannedIssueVol, ip.PlannedSHSellVol,
    ip.PlannedProceeds, ip.PlannedNetProceeds,
    ip.IssuePrice, ip.IssueVol, ip.SHSellVol, ip.OverAllotOption,
    ip.IPOProceeds, ip.IPONetProceeds,
    ip.ListedDate,
    ip.PreparedListExchange,
    cst_ex.MS AS prepared_list_exchange_name,
    ip.UnderWriter,
    ip.RaisingMethod,
    cst_rm.MS AS raising_method_name,
    DBMS_LOB.SUBSTR(ip.RaisingPurpose, 3000, 1) AS raising_purpose,
    ip.InsertTime, ip.UpdateTime
FROM {T('US_IPOIssue')} ip
LEFT JOIN {T('US_SecuMain')} sm ON ip.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_pr ON cst_pr.DM = ip.IssueProcess AND cst_pr.LB = 1722
LEFT JOIN {T('CT_SystemConst')} cst_cur ON cst_cur.DM = ip.Currency AND cst_cur.LB = 1068
LEFT JOIN {T('CT_SystemConst')} cst_im ON cst_im.DM = ip.IssueMethod AND cst_im.LB = 2253
LEFT JOIN {T('CT_SystemConst')} cst_ex ON cst_ex.DM = ip.PreparedListExchange AND cst_ex.LB = 201
LEFT JOIN {T('CT_SystemConst')} cst_rm ON cst_rm.DM = ip.RaisingMethod AND cst_rm.LB = 1021
ORDER BY ip.InnerCode"""


def _sql_us_stock_concept():
    """美股概念板块划分 (US_ConceptComponent, table_id=897, 分类 555)。

    ★ 这张表同时是**美股主要指数历史成分**的唯一落点 —— 聚源美股库 (product 105) 没有"指数"
      分组, LC_IndexComponent / LC_IndexComponentsWeight 只覆盖 A 股 (实测 stockexchange 仅
      SH/SZ), 美股旗舰指数在 SecuMain 里有条目 (SPX/NDX/DJI/RUT/IXIC) 但成分记录为 0。
      指数成分是以"概念板块"的形式表达在本表:

      ConceptCode (CT_SystemConst LB=1827):
        10  = 中概股          20  = 明星股
        101 = 标普500指数      102 = 纳斯达克100指数
        103 = 道琼斯工业平均指数 104 = 罗素1000指数
        999 = 其他

      带 InDate / OutDate / Flag, 即**含进出历史**, 可还原任意时点的指数成分快照。
      注意只有这 4 个指数, 没有罗素2000 / 标普400 / 标普600。

    LEFT JOIN US_SecuMain: 沿用 us_stock_adj_quote_1d 的教训 (那张表实测 7.33% 的 innercode
    不在主表, INNER JOIN 会静默丢行)。孤儿行 secucode 为 NULL, innercode 从 cc 取。
    """
    return f"""
SELECT cc.InnerCode, sm.SecuCode, sm.SecuMarket, sm.SecuCategory,
    cc.ConceptCode,
    cst_cp.MS AS concept_name,
    cc.InDate, cc.OutDate,
    cc.Flag,
    cst_fg.MS AS flag_name,
    cc.UpdateTime
FROM {T('US_ConceptComponent')} cc
LEFT JOIN {T('US_SecuMain')} sm ON cc.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_cp ON cst_cp.DM = cc.ConceptCode AND cst_cp.LB = 1827
LEFT JOIN {T('CT_SystemConst')} cst_fg ON cst_fg.DM = cc.Flag AND cst_fg.LB = 999
ORDER BY cc.ConceptCode, cc.InnerCode, cc.InDate"""


def _probe_us_stock_concept():
    """探测 US_ConceptComponent (--probe 用)。

    要害是"字典有表 != 实例有数据" (us_stock_ipo 2026-09-03 导 0 行、09-04 才回灌的教训),
    尤其 101-104 四个指数成分是本表最有价值的部分, 必须先确认真有数据再谈消费。
    """
    return [
        (
            "概念板块取值分布 + 指数成分覆盖 (核心: 101-104 是否真有数据)",
            f"""
SELECT cc.ConceptCode,
    MAX(cst.MS) AS concept_name,
    COUNT(*) AS row_cnt,
    COUNT(DISTINCT cc.InnerCode) AS innercode_cnt,
    SUM(CASE WHEN cc.OutDate IS NULL THEN 1 ELSE 0 END) AS still_in_cnt,
    MIN(cc.InDate) AS min_indate,
    MAX(cc.InDate) AS max_indate,
    MAX(cc.OutDate) AS max_outdate,
    SUM(CASE WHEN sm.InnerCode IS NULL THEN 1 ELSE 0 END) AS orphan_rows
FROM {T('US_ConceptComponent')} cc
LEFT JOIN {T('US_SecuMain')} sm ON cc.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst ON cst.DM = cc.ConceptCode AND cst.LB = 1827
GROUP BY cc.ConceptCode
ORDER BY cc.ConceptCode""",
        ),
        (
            "主键唯一性核验 (InnerCode, ConceptCode, InDate)",
            f"""
SELECT COUNT(*) AS total_rows,
    COUNT(DISTINCT cc.InnerCode || '_' || cc.ConceptCode || '_' ||
          TO_CHAR(cc.InDate, 'YYYYMMDD')) AS distinct_keys
FROM {T('US_ConceptComponent')} cc""",
        ),
        (
            "标普500 成分进出的年度节奏 (看历史深度是否够做 PIT 回测)",
            f"""
SELECT EXTRACT(YEAR FROM cc.InDate) AS in_year,
    COUNT(*) AS in_cnt,
    COUNT(cc.OutDate) AS with_outdate
FROM {T('US_ConceptComponent')} cc
WHERE cc.ConceptCode = 101
GROUP BY EXTRACT(YEAR FROM cc.InDate)
ORDER BY in_year""",
        ),
    ]


def _sql_us_stock_industry():
    """美股公司行业划分 (US_ExgIndustry, table_id=2861, 分类 555, 日更新)。

    Standard (CT_IndustryType.Standard): **35=FactSet 行业分类 / 36=标准产业分类 SIC**。
    两级行业: FirstIndustryCode/Name + SecondIndustryCode/Name。
    IfExecuted (LB=999): 1=是 / 2=否; 配 EffectiveDate / CancelDate 表达历史归属区间。

    **公司维度, 不 JOIN US_SecuMain** —— 关联键是 CompanyCode 而非 InnerCode, 一个美股公司
    常有多只证券 (BRK.A/BRK.B、优先股系列、ADR), JOIN 出证券会让每条行业记录成倍膨胀。
    与 us_company_info 的处理一致; 消费端用 us_eq_stock_basicinfo 的 companycode↔innercode 映射展开。

    InfoPublDate 是信息发布日, 可作 PIT 锚点; EffectiveDate 是行业归属生效日 (业务日)。
    """
    return f"""
SELECT ei.CompanyCode,
    ei.InfoPublDate,
    ei.Standard,
    ei.Industry,
    ei.IfExecuted,
    ei.EffectiveDate, ei.CancelDate,
    ei.FirstIndustryCode, ei.FirstIndustryName,
    ei.SecondIndustryCode, ei.SecondIndustryName,
    ei.InsertTime, ei.UpdateTime
FROM {T('US_ExgIndustry')} ei
ORDER BY ei.CompanyCode, ei.Standard, ei.InfoPublDate"""


def _probe_us_stock_industry():
    """探测 US_ExgIndustry (--probe 用): 确认实例有无数据 + 主键 + 两套标准的覆盖差异。"""
    return [
        (
            "行业划分标准分布 (35=FactSet / 36=SIC) + 覆盖公司数",
            f"""
SELECT ei.Standard,
    COUNT(*) AS row_cnt,
    COUNT(DISTINCT ei.CompanyCode) AS company_cnt,
    COUNT(DISTINCT ei.FirstIndustryCode) AS l1_cnt,
    COUNT(DISTINCT ei.SecondIndustryCode) AS l2_cnt,
    SUM(CASE WHEN ei.CancelDate IS NULL THEN 1 ELSE 0 END) AS active_cnt,
    MIN(ei.InfoPublDate) AS min_publ,
    MAX(ei.InfoPublDate) AS max_publ
FROM {T('US_ExgIndustry')} ei
GROUP BY ei.Standard
ORDER BY ei.Standard""",
        ),
        (
            "主键唯一性核验 (CompanyCode, Standard, InfoPublDate, Industry)",
            f"""
SELECT COUNT(*) AS total_rows,
    COUNT(DISTINCT ei.CompanyCode || '_' || ei.Standard || '_' ||
          TO_CHAR(ei.InfoPublDate, 'YYYYMMDD') || '_' || ei.Industry) AS distinct_keys
FROM {T('US_ExgIndustry')} ei""",
        ),
        (
            "一级行业清单样本 (FactSet, 看分类粒度)",
            f"""
SELECT * FROM (
    SELECT ei.FirstIndustryCode, MAX(ei.FirstIndustryName) AS l1_name,
        COUNT(DISTINCT ei.CompanyCode) AS company_cnt
    FROM {T('US_ExgIndustry')} ei
    WHERE ei.Standard = 35
    GROUP BY ei.FirstIndustryCode
    ORDER BY company_cnt DESC
) WHERE ROWNUM <= 30""",
        ),
    ]


def _sql_us_share_stru():
    """美股股本结构变动 (US_ShareStru, table_id=2840, 分类 556; 字典: 2011-05-13 至今, 日更新)。

    公司维度 CompTotalShare / CompInsidHldShare / **CompFreeFloat (自由流通股本)** + 证券维度
    SecuTotalShare。是聚源美股库里唯一的自由流通股本来源 (US_DailyQuote 只有总股本 ShareOST)。
    全表导出: 不按类别/市场裁剪, LEFT JOIN US_SecuMain 只取展示列 (孤儿行保留, 沿用 us_stock_adj_quote_1d
    的教训)。按 EndDate 分年。DDL (用户 2026-09-06 提供): 11 列, INNERCODE / COMPANYCODE / ENDDATE /
    INSERTTIME / UPDATETIME NOT NULL, 四个股本列可空; UNIQUE INDEX (INNERCODE, ENDDATE) 即主键;
    ID / JSID 为物理主键 (各自唯一索引), 不导。
    """
    return f"""
SELECT ss.InnerCode, sm.SecuCode, sm.SecuMarket, sm.SecuCategory,
    ss.CompanyCode, ss.EndDate,
    ss.CompTotalShare, ss.CompInsidHldShare, ss.CompFreeFloat, ss.SecuTotalShare,
    ss.InsertTime, ss.UpdateTime
FROM {T('US_ShareStru')} ss
LEFT JOIN {T('US_SecuMain')} sm ON ss.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM ss.EndDate) = :year
ORDER BY ss.EndDate, ss.InnerCode"""


def _probe_us_share_stru():
    """探测 US_ShareStru (--probe 用): 逐年覆盖 / 披露节奏 / 自由流通比例合理性 / 主板普通股覆盖 / 样本。

    主键不用探: 用户 2026-09-06 提供的 DDL 有 UNIQUE INDEX IX_US_SHARESTRU (INNERCODE, ENDDATE),
    另有 ID / JSID 两个唯一索引 (物理键, 不导)。

    背景 (2026-09-06): us_abcm 要用 "自由流通市值 x 换手率" 构建流动性池, 需先知道自由流通股本
    从哪年起、每年多少只主板普通股有值、更新节奏 (季度还是事件驱动)。字典称 2011-05-13 起。
    """
    return [
        (
            "逐年覆盖: 行数 / 证券数 / 公司数 / 自由流通股本非空数 / 孤儿行 (定 year_start 与分片)",
            f"""
SELECT EXTRACT(YEAR FROM ss.EndDate) AS yr,
    COUNT(*) AS row_cnt,
    COUNT(DISTINCT ss.InnerCode) AS innercode_cnt,
    COUNT(DISTINCT ss.CompanyCode) AS company_cnt,
    COUNT(ss.CompFreeFloat) AS freefloat_nonnull,
    COUNT(ss.CompTotalShare) AS comptotal_nonnull,
    COUNT(ss.SecuTotalShare) AS secutotal_nonnull,
    SUM(CASE WHEN sm.InnerCode IS NULL THEN 1 ELSE 0 END) AS orphan_rows,
    MIN(ss.EndDate) AS min_enddate, MAX(ss.EndDate) AS max_enddate
FROM {T('US_ShareStru')} ss
LEFT JOIN {T('US_SecuMain')} sm ON ss.InnerCode = sm.InnerCode
GROUP BY EXTRACT(YEAR FROM ss.EndDate)
ORDER BY yr""",
        ),
        (
            "更新节奏: 每证券每年记录数分布 (季度披露≈4, 事件驱动则离散)",
            f"""
SELECT yr, MIN(n) AS min_n, MEDIAN(n) AS med_n, MAX(n) AS max_n, COUNT(*) AS secu_cnt
FROM (SELECT InnerCode, EXTRACT(YEAR FROM EndDate) AS yr, COUNT(*) AS n
      FROM {T('US_ShareStru')} GROUP BY InnerCode, EXTRACT(YEAR FROM EndDate))
GROUP BY yr ORDER BY yr""",
        ),
        (
            "自由流通比例合理性: 比例分位 / 超出 (0,1] 的行数",
            f"""
SELECT EXTRACT(YEAR FROM EndDate) AS yr,
    COUNT(*) AS n_ratio,
    ROUND(MEDIAN(CompFreeFloat / CompTotalShare), 4) AS med_ratio,
    ROUND(PERCENTILE_CONT(0.1) WITHIN GROUP (ORDER BY CompFreeFloat / CompTotalShare), 4) AS p10_ratio,
    SUM(CASE WHEN CompFreeFloat > CompTotalShare THEN 1 ELSE 0 END) AS ff_gt_total,
    SUM(CASE WHEN CompFreeFloat <= 0 THEN 1 ELSE 0 END) AS ff_le_0
FROM {T('US_ShareStru')}
WHERE CompFreeFloat IS NOT NULL AND CompTotalShare > 0
GROUP BY EXTRACT(YEAR FROM EndDate) ORDER BY yr""",
        ),
        (
            "主板普通股 (SecuCategory=74, SecuMarket 76/77/78) 逐年有自由流通股本的证券数 —— 流动性池可用样本上界",
            f"""
SELECT EXTRACT(YEAR FROM ss.EndDate) AS yr,
    COUNT(DISTINCT ss.InnerCode) AS common_mainboard_secu,
    COUNT(DISTINCT CASE WHEN ss.CompFreeFloat IS NOT NULL THEN ss.InnerCode END) AS with_freefloat
FROM {T('US_ShareStru')} ss
JOIN {T('US_SecuMain')} sm ON ss.InnerCode = sm.InnerCode
WHERE sm.SecuCategory = 74 AND sm.SecuMarket IN (76, 77, 78)
GROUP BY EXTRACT(YEAR FROM ss.EndDate) ORDER BY yr""",
        ),
        (
            "样本: AAPL 最近 8 条 (看 EndDate 节奏与三个股本字段的量级关系)",
            f"""
SELECT * FROM (
    SELECT sm.SecuCode, ss.EndDate, ss.CompTotalShare, ss.CompInsidHldShare, ss.CompFreeFloat,
        ss.SecuTotalShare, ss.UpdateTime
    FROM {T('US_ShareStru')} ss
    JOIN {T('US_SecuMain')} sm ON ss.InnerCode = sm.InnerCode
    WHERE sm.SecuCode = 'AAPL' AND sm.SecuMarket = 77
    ORDER BY ss.EndDate DESC
) WHERE ROWNUM <= 8""",
        ),
    ]


def _sql_us_stock_dividend():
    """美股分红 (US_Dividend, table_id=2994, 2015-03-26 至今).

    BonusType: 80-特殊支付 / 490-股票股利(同一证券) / 680-正常现金股利 / 690-有选择权的股利。
    DividendPS 语义随类型切换: BonusType=490 时是"每 100 股送股股数", 其余类型是"每 1 股股息"。
    现金分红在此表, 拆并股/送红股在 US_CapEvents —— 复权因子需两表合起来算。
    """
    return f"""
SELECT dv.InnerCode, sm.SecuCode,
    dv.SecuMarket,
    cst_mkt.MS AS secu_market_name,
    dv.BonusType,
    cst_bt.MS AS bonus_type_name,
    dv.DirDeciPublDate, dv.RightRegDate, dv.ExRightDate, dv.DividendPayableDate,
    dv.FiscalYear,
    dv.DisReportType,
    cst_rt.MS AS dis_report_type_name,
    dv.SpecFiscalYearMark,
    cst_fy.MS AS spec_fiscal_year_mark_name,
    dv.DividendPS,
    dv.DividendUnit,
    cst_du.MS AS dividend_unit_name,
    dv.InsertTime, dv.UpdateTime
FROM {T('US_Dividend')} dv
LEFT JOIN {T('US_SecuMain')} sm ON dv.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_mkt ON cst_mkt.DM = dv.SecuMarket AND cst_mkt.LB = 201
LEFT JOIN {T('CT_SystemConst')} cst_bt ON cst_bt.DM = dv.BonusType AND cst_bt.LB = 2309
LEFT JOIN {T('CT_SystemConst')} cst_rt ON cst_rt.DM = dv.DisReportType AND cst_rt.LB = 2306
LEFT JOIN {T('CT_SystemConst')} cst_fy ON cst_fy.DM = dv.SpecFiscalYearMark AND cst_fy.LB = 2307
LEFT JOIN {T('CT_SystemConst')} cst_du ON cst_du.DM = dv.DividendUnit AND cst_du.LB = 1068
ORDER BY dv.InnerCode, dv.ExRightDate"""


# ── 美股基本面 (分类 158, FactSet 源, 近 5 年) + 一致预期 (分类 557) ──
# 全表导出铁律: 不裁 Mark / ReportType / IndicatorType / StatPeriod / ForecastYearType /
#   Classification 等任何口径维度, 判别列一律 SELECT 出来由消费端过滤。
# 一律 LEFT JOIN US_SecuMain (沿用 us_stock_adj_quote_1d 实测 7.33% 孤儿 innercode 的教训),
#   innercode 从事实表取而非主表, 否则孤儿行主键会变 NULL。


def _sql_us_fininfo_vertical(table_name: str):
    """美股财务报表竖表 (FS_USBalanceSheet / FS_USIncomeState / FS_USCashFlowState /
    FS_USMainData, 19 列同构; table_id 2848/2851/2852/2849)。

    竖表结构: 一行一个科目 (ItemCode + DataValue), 需配 us_item_code 字典解读中文释义。
    主键 (DDL UNIQUE INDEX): (InnerCode, EndDate, ReportType, ItemCode) —— Mark 不在键内。
    Mark 合并调整标志: 字典标注固定常量 2-合并未调整 (仍导出, 不作为过滤条件)。
    ReportType (LB=1968): 3-中期 / 5-年度 / 30-累计 / 31-季度 / 32-更正年度 / 34-更正累计。
    FiscalPeriodIndicator: 仅当 ReportType in (3,30,31,34) 有值。
    ⚠️ InfoPublDate 是 PIT 锚点但 **DDL 允许为空**, 做 PIT 切片前必须处理空值
    (空值行无法判定可见时点, 不能假定等于 EndDate)。
    """
    return f"""
SELECT t.InnerCode, t.CompanyCode,
    sm.SecuCode, sm.SecuMarket, sm.SecuCategory,
    t.InfoPublDate, t.EndDate, t.BeginDate,
    t.FiscalYear, t.FiscalYearLength, t.FiscalPeriodIndicator,
    t.Mark,
    t.ReportType,
    cst_rt.MS AS report_type_name,
    t.AccountingStandards,
    t.OriNameSubject, t.ItemCode,
    t.CurrencyUnit,
    cst_cu.MS AS currency_unit_name,
    t.DataValue,
    t.UpdateTime
FROM {T(table_name)} t
LEFT JOIN {T('US_SecuMain')} sm ON t.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_rt ON cst_rt.DM = t.ReportType AND cst_rt.LB = 1968
LEFT JOIN {T('CT_SystemConst')} cst_cu ON cst_cu.DM = t.CurrencyUnit AND cst_cu.LB = 1068
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY t.InnerCode, t.EndDate, t.ItemCode"""


def _sql_us_fin_derived():
    """美股衍生报表数据 (FS_USDerivedData, table_id=2850)。

    与四张竖表同构, 多一列 ServiceTypeCode (业务类型代码) —— 同一科目可按不同业务口径出多行,
    故它必须进主键 (DDL UNIQUE INDEX 已含)。

    ⚠️ **本表 DDL 没有 InfoPublDate 列** (BS/IS/CF 有) —— 只有 EndDate 报告期, 无信息发布日,
    因此**无法判定数据的可见时点, 不能用于 PIT 安全的回测**。若需 PIT, 只能借 BS/IS/CF
    同 (innercode, enddate, reporttype) 的 InfoPublDate 近似, 且该近似本身未经验证。
    """
    return f"""
SELECT t.InnerCode, t.CompanyCode,
    sm.SecuCode, sm.SecuMarket, sm.SecuCategory,
    t.EndDate, t.BeginDate,
    t.FiscalYear, t.FiscalYearLength, t.FiscalPeriodIndicator,
    t.Mark,
    t.ReportType,
    cst_rt.MS AS report_type_name,
    t.ServiceTypeCode,
    t.AccountingStandards,
    t.OriNameSubject, t.ItemCode,
    t.CurrencyUnit,
    cst_cu.MS AS currency_unit_name,
    t.DataValue,
    t.UpdateTime
FROM {T('FS_USDerivedData')} t
LEFT JOIN {T('US_SecuMain')} sm ON t.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_rt ON cst_rt.DM = t.ReportType AND cst_rt.LB = 1968
LEFT JOIN {T('CT_SystemConst')} cst_cu ON cst_cu.DM = t.CurrencyUnit AND cst_cu.LB = 1068
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY t.InnerCode, t.EndDate, t.ItemCode, t.ServiceTypeCode"""


def _sql_us_valuation_1d():
    """美股估值分析日指标 (FS_USDIndiForValue, table_id=2853, 日更新, 字典称 2020 起)。

    竖表: PE / PB / PS 等估值指标以 ItemCode + DataValue 表达, 需配 us_item_code 解读。
    日频 x 全美股 x 多指标 —— 单年行数大, 走 by_year + chunksize 流式。
    """
    return f"""
SELECT t.InnerCode, t.CompanyCode,
    sm.SecuCode, sm.SecuMarket, sm.SecuCategory,
    t.TradingDay,
    t.OriNameSubject, t.ItemCode,
    t.DataValue,
    t.CurrencyUnit,
    cst_cu.MS AS currency_unit_name,
    t.UpdateTime
FROM {T('FS_USDIndiForValue')} t
LEFT JOIN {T('US_SecuMain')} sm ON t.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_cu ON cst_cu.DM = t.CurrencyUnit AND cst_cu.LB = 1068
WHERE EXTRACT(YEAR FROM t.TradingDay) = :year
ORDER BY t.TradingDay, t.InnerCode, t.ItemCode"""


def _sql_us_section_info():
    """美股主营业务构成 (FS_USSectionInfo, table_id=2854, 近 5 年年报)。

    Classification 分类方式: 按地区 / 按业务两种口径 (常量表 LB 字典未标注, 原值导出不臆测)。
    含销售额/营业收入/资产/资本支出/折旧, 项目名有中英文两列。
    """
    return f"""
SELECT t.InnerCode, t.CompanyCode,
    sm.SecuCode, sm.SecuMarket, sm.SecuCategory,
    t.EndDate,
    t.Classification, t.SerialNumber,
    t.ProjectName, t.ProjectNameEng,
    t.Sales, t.OperatingRevenue, t.StockAssets,
    t.CapitalExp, t.Depreciation,
    t.CurrencyUnit,
    cst_cu.MS AS currency_unit_name,
    t.UpdateTime
FROM {T('FS_USSectionInfo')} t
LEFT JOIN {T('US_SecuMain')} sm ON t.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_cu ON cst_cu.DM = t.CurrencyUnit AND cst_cu.LB = 1068
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY t.InnerCode, t.EndDate, t.Classification, t.SerialNumber"""


def _sql_us_item_code():
    """美股财务科目中文对照表 (US_ItemCode, table_id=3268)。

    ★ 竖表财务/估值数据的科目字典 —— 没有它, ItemCode 就是天书。
    ⚠️ 数据字典标注该表 **授权状态为 ✗ (未授权)**, 导出可能失败 (ORA-00942 / 权限不足)。
      导出引擎对单数据集失败有捕获, 不会阻断其余数据集; 若确实无权限, 需联系聚源开通,
      在此之前竖表只能靠 OriNameSubject (科目原始英文名) 解读。
    """
    return f"""
SELECT *
FROM {T('US_ItemCode')}"""


def _sql_us_forecast_stat():
    """美股盈利预测统计 (US_EX_DataStock, table_id=2835, 日更新, 近2年历史+未来3年预测)。

    IndicatorType (LB=2260): 1-每股现金流 / 2-每股红利 / 3-每股收益 / 4-合并EPS /
      5-母公司EPS / 6-营业收入 / 7-合并营收 / 8-母公司营收。
    ForecastYearType (LB=2075): 4-季报 / 5-半年报 / 6-年报。
    StatPeriod 固定 100 天; TimeSpan: 1-最近一次定报, 2-下一次定报。
    CurrencyUnit: 1-万 / 2-原始 / 12-百万 (乘数, 消费时必须还原量纲)。
    """
    return f"""
SELECT t.InnerCode,
    sm.SecuCode, sm.SecuMarket, sm.SecuCategory,
    t.EndDate,
    t.IndicatorType,
    cst_it.MS AS indicator_type_name,
    t.ForecastYearType,
    cst_fy.MS AS forecast_year_type_name,
    t.ForecastYear, t.StatPeriod, t.TimeSpan,
    t.CurrencyCode,
    cst_cc.MS AS currency_code_name,
    t.CurrencyUnit,
    t.ForcastValueMean, t.ForcastValueMed,
    t.ForcastValueMin, t.ForcastValueMax, t.ForcastValueStdDev,
    t.ForcastNum, t.ForcastValueUpNum, t.ForcastValueDownNum,
    t.UpdateTime
FROM {T('US_EX_DataStock')} t
LEFT JOIN {T('US_SecuMain')} sm ON t.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_it ON cst_it.DM = t.IndicatorType AND cst_it.LB = 2260
LEFT JOIN {T('CT_SystemConst')} cst_fy ON cst_fy.DM = t.ForecastYearType AND cst_fy.LB = 2075
LEFT JOIN {T('CT_SystemConst')} cst_cc ON cst_cc.DM = t.CurrencyCode AND cst_cc.LB = 1068
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY t.EndDate, t.InnerCode, t.IndicatorType, t.ForecastYear"""


def _sql_us_analyst_rating():
    """美股分析师评级统计 (US_EX_Stock, table_id=2834, 日更新, 近2年历史+未来3年预测)。

    各档评级机构数 (买入/增持/中性/减持/卖出/未予评级) + 评级总数 + 评级标准分。
    StatPeriod 固定 100 天 (对照 A 股 analyst_rating 是 90 天, 口径不同勿混用)。
    """
    return f"""
SELECT t.InnerCode,
    sm.SecuCode, sm.SecuMarket, sm.SecuCategory,
    t.EndDate, t.StatPeriod,
    t.BuyNum, t.AddNum, t.NeutralNum, t.ReduceNum, t.SellNum,
    t.RatingNum, t.NoRatingOrg,
    t.StandardScore,
    t.UpdateTime
FROM {T('US_EX_Stock')} t
LEFT JOIN {T('US_SecuMain')} sm ON t.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY t.EndDate, t.InnerCode"""


def _sql_us_target_price():
    """美股目标价统计 (US_EX_TargetPrice, table_id=2833, 日更新, 近2年历史+未来3年预测)。

    平均/中位/最高/最低目标价 + 标准差 + 机构数 + 上下修正数量。
    CurrencyCode (LB=1068) 必须带出 —— 目标价可能非美元计价。
    """
    return f"""
SELECT t.InnerCode,
    sm.SecuCode, sm.SecuMarket, sm.SecuCategory,
    t.EndDate, t.StatPeriod,
    t.CurrencyCode,
    cst_cc.MS AS currency_code_name,
    t.TargetPriceAvg, t.TargetPriceMedian,
    t.TargetPriceMin, t.TargetPriceMax, t.TargetPriceSD,
    t.TargetPriceNum, t.TargetPriceUpNum, t.TargetPriceDownNum,
    t.UpdateTime
FROM {T('US_EX_TargetPrice')} t
LEFT JOIN {T('US_SecuMain')} sm ON t.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_cc ON cst_cc.DM = t.CurrencyCode AND cst_cc.LB = 1068
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY t.EndDate, t.InnerCode"""


def _probe_us_fininfo():
    """探测美股基本面 + 一致预期的实际覆盖 (--probe 用)。

    ★ 逐表独立查询, 不用 UNION ALL —— 2026-09-05 首轮 probe 的教训: 把 10 张表串成一条
      UNION ALL, 只要一张表不存在整条就 ORA-00942 挂掉, 导致"大量报错"却拿不到任何有效信息。
      run_probe 对每一项单独 try/except, 拆开后单表失败只丢那一项。

    已知 (2026-09-05 用户提供 DDL 确认):
      - 存在: FS_USBalanceSheet / FS_USIncomeState / FS_USCashFlowState /
              FS_USDerivedData / FS_USDIndiForValue
      - 不存在: US_EX_DataStock / US_EX_Stock / US_EX_TargetPrice (盈利预测本实例暂无)
      - 待确认: FS_USMainData / FS_USSectionInfo / US_ItemCode
    """
    tabs = [("FS_USBalanceSheet", "EndDate"), ("FS_USIncomeState", "EndDate"),
            ("FS_USCashFlowState", "EndDate"), ("FS_USDerivedData", "EndDate"),
            ("FS_USDIndiForValue", "TradingDay"),
            ("FS_USMainData", "EndDate"), ("FS_USSectionInfo", "EndDate"),
            ("US_EX_DataStock", "EndDate"), ("US_EX_Stock", "EndDate"),
            ("US_EX_TargetPrice", "EndDate")]
    items = [
        (
            f"[{t}] 行数 / 证券数 / 时间覆盖",
            f"""
SELECT COUNT(*) AS row_cnt,
    COUNT(DISTINCT InnerCode) AS secu_cnt,
    MIN({c}) AS min_dt, MAX({c}) AS max_dt,
    MAX(UpdateTime) AS max_update
FROM {T(t)}""",
        )
        for t, c in tabs
    ]
    items.append((
        "[US_ItemCode] 科目字典行数 (字典标注授权 ✗, 失败即无权限)",
        f"SELECT COUNT(*) AS item_cnt FROM {T('US_ItemCode')}",
    ))
    items.append((
        "[FS_USBalanceSheet] 主键唯一性 — DDL UNIQUE (InnerCode, EndDate, ReportType, ItemCode)",
        f"""
SELECT COUNT(*) AS total_rows,
    COUNT(DISTINCT t.InnerCode || '_' || TO_CHAR(t.EndDate,'YYYYMMDD') || '_' ||
          t.ReportType || '_' || t.ItemCode) AS distinct_keys,
    SUM(CASE WHEN t.InfoPublDate IS NULL THEN 1 ELSE 0 END) AS null_infopubldate,
    COUNT(DISTINCT t.Mark) AS distinct_mark,
    COUNT(DISTINCT t.ReportType) AS distinct_reporttype
FROM {T('FS_USBalanceSheet')} t""",
    ))
    items.append((
        "[FS_USBalanceSheet] ReportType 分布 (全表导出后消费端必须按此过滤)",
        f"""
SELECT t.ReportType, MAX(cst.MS) AS report_type_name,
    COUNT(*) AS row_cnt, COUNT(DISTINCT t.InnerCode) AS secu_cnt
FROM {T('FS_USBalanceSheet')} t
LEFT JOIN {T('CT_SystemConst')} cst ON cst.DM = t.ReportType AND cst.LB = 1968
GROUP BY t.ReportType
ORDER BY row_cnt DESC""",
    ))
    items.append((
        "[FS_USBalanceSheet] 孤儿 innercode (不在 US_SecuMain) — 决定 LEFT JOIN 保住多少行",
        f"""
SELECT COUNT(*) AS total_rows,
    SUM(CASE WHEN sm.InnerCode IS NULL THEN 1 ELSE 0 END) AS orphan_rows,
    COUNT(DISTINCT CASE WHEN sm.InnerCode IS NULL THEN t.InnerCode END) AS orphan_secus
FROM {T('FS_USBalanceSheet')} t
LEFT JOIN {T('US_SecuMain')} sm ON t.InnerCode = sm.InnerCode""",
    ))
    items.append((
        "[FS_USDIndiForValue] 估值科目清单 (竖表 ItemCode 有哪些指标)",
        f"""
SELECT * FROM (
    SELECT t.ItemCode, MAX(t.OriNameSubject) AS ori_name,
        COUNT(*) AS row_cnt, COUNT(DISTINCT t.InnerCode) AS secu_cnt
    FROM {T('FS_USDIndiForValue')} t
    GROUP BY t.ItemCode
    ORDER BY row_cnt DESC
) WHERE ROWNUM <= 40""",
    ))
    return items


def _sql_us_stock_cap_events():
    """美股资本事件 (US_CapEvents, table_id=2995, 2016-10-27 至今).

    EventType: 100-送红股 / 150-股票拆分或反向拆分。
    AdjustmentFactor 是聚源给出的调整因子, SharechangeRatioX:Y 是股份变动比例;
    复杂事件 (一家公司同日发生 2 个以上资本事件) 展开在 ComplexEvents* 系列列。
    这是美股复权的核心表 —— US_Dividend 只有现金分红, 拆并股/送股在此。
    """
    return f"""
SELECT ce.InnerCode, sm.SecuCode,
    ce.SecuMarket,
    cst_mkt.MS AS secu_market_name,
    ce.EventType,
    cst_et.MS AS event_type_name,
    ce.EventCode,
    ce.PubDate, ce.RightRegDate, ce.EffectiveDate, ce.ExDiviDate, ce.FirstDayONewShare,
    ce.SharechangeRatioX, ce.SharechangeRatioY, ce.AdjustmentFactor,
    ce.EventSupplementF, ce.IFComplete,
    ce.RightsTransferDeadline, ce.RightsLastTradingday,
    ce.IssuePrice, ce.IssuePriceCurrency,
    ce.ExRightLastDayPrice, ce.ERLastDayPriceCurr,
    ce.ExRightsPrice, ce.ExRightsPriceCurr,
    ce.NumberOfStages, ce.FirstPaymentDate, ce.FirstPaymentAmount,
    ce.ComplexEventsComp, ce.ComplEveIssBenchmark,
    ce.ComplexEventsCategoryF,
    ce.CompEveOShareChgRatioX, ce.CompEveOShareChgRatioY,
    ce.CompEveOIssuePrice, ce.CompEveOIssuePriceCurr,
    ce.ComplexEventsCategoryS,
    ce.CompEveSShareChgRatioX, ce.CompEveSShareChgRatioY,
    ce.CompEveSIssuePrice, ce.CompEveSIssuePriceCurr,
    ce.EventSupplementS,
    ce.RelatedAInnerCode, ce.RelatedBInnerCode, ce.RelatedCInnerCode,
    ce.InsertTime, ce.UpdateTime
FROM {T('US_CapEvents')} ce
LEFT JOIN {T('US_SecuMain')} sm ON ce.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_mkt ON cst_mkt.DM = ce.SecuMarket AND cst_mkt.LB = 201
LEFT JOIN {T('CT_SystemConst')} cst_et ON cst_et.DM = ce.EventType AND cst_et.LB = 2264
ORDER BY ce.InnerCode, ce.ExDiviDate"""


def _sql_fund_basic():
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr, sm.ListedDate,
    fa.*,
    iao.InvestAdvisorAbbrName AS invest_advisor_name,
    tto.TrusteeName AS trustee_name,
    cst1.MS AS type_name,
    cst2.MS AS fund_type_code_name,
    cst3.MS AS investment_type_name,
    cst4.MS AS invest_style_name,
    cst5.MS AS fund_nature_name
FROM {T('MF_FundArchives')} fa
LEFT JOIN {T('SecuMain')} sm ON fa.InnerCode = sm.InnerCode
LEFT JOIN {T('MF_InvestAdvisorOutline')} iao ON fa.InvestAdvisorCode = iao.InvestAdvisorCode
LEFT JOIN {T('MF_TrusteeOutline')} tto ON fa.TrusteeCode = tto.TrusteeCode
LEFT JOIN {T('CT_SystemConst')} cst1 ON cst1.DM = fa.Type AND cst1.LB = 1210
LEFT JOIN {T('CT_SystemConst')} cst2 ON cst2.DM = fa.FundTypeCode AND cst2.LB = 1249
LEFT JOIN {T('CT_SystemConst')} cst3 ON cst3.DM = fa.InvestmentType AND cst3.LB = 1094
LEFT JOIN {T('CT_SystemConst')} cst4 ON cst4.DM = fa.InvestStyle AND cst4.LB = 1093
LEFT JOIN {T('CT_SystemConst')} cst5 ON cst5.DM = fa.FundNature AND cst5.LB = 1485

ORDER BY sm.SecuCode"""


def _sql_index_basic():
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    ib.*,
    cst1.MS AS index_type_name,
    cst2.MS AS wa_method_name,
    cst3.MS AS component_type_name
FROM {T('LC_IndexBasicInfo')} ib
LEFT JOIN {T('SecuMain')} sm ON ib.IndexCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst1 ON cst1.DM = ib.IndexType AND cst1.LB = 1266
LEFT JOIN {T('CT_SystemConst')} cst2 ON cst2.DM = ib.WAMethod AND cst2.LB = 1265
LEFT JOIN {T('CT_SystemConst')} cst3 ON cst3.DM = ib.ComponentType AND cst3.LB = 1008

ORDER BY sm.SecuCode"""


def _sm_subquery_a_share(secu_market_in: str = "(83, 90)") -> str:
    """子查询: 每 CompanyCode 锁定一个代表 SecuCode (避免 JOIN 膨胀).
    用于 fininfo / derived / notes 等所有按 CompanyCode JOIN 的场景.

    ★ 2026-09-04 全表导出改造: 原先 WHERE 硬过滤 SecuCategory=1 + SecuMarket IN (83,90)
      + 标准 6 位码, 导致**只有北交所/B股代码的公司被整条丢弃** (财报三大表等全域残缺)。
      现改为全部证券参与、按 类别 → 代码规范 → 市场 的优先级挑代表:
      有 A 股码的公司选法与改前一致, 没有的公司改用自己的码, 不再丢失。
      形参 secu_market_in 已失效, 仅为兼容调用点保留。"""
    return f"""(
    SELECT CompanyCode, SecuCode, SecuMarket
    FROM (
        SELECT CompanyCode, SecuCode, SecuMarket,
               ROW_NUMBER() OVER (
                   PARTITION BY CompanyCode
                   ORDER BY CASE WHEN SecuCategory = 1 THEN 0 ELSE 1 END,
                            CASE WHEN REGEXP_LIKE(SecuCode,
                                 '^(00|30|60|68|92|83|87|43)\\d{{4}}$') THEN 0 ELSE 1 END,
                            CASE WHEN SecuMarket IN (83, 90, 81) THEN 0 ELSE 1 END,
                            NVL(ListedDate, DATE '9999-12-31') ASC, SecuCode ASC
               ) rn
        FROM {T('SecuMain')}
    ) WHERE rn = 1
)"""


def _sql_pit_fininfo(table_name: str, period_label: str = "pit") -> str:
    """PIT_* 三大表通用 SQL — 直接消费聚源量化版 (PIT_BalanceSheet / PIT_IncomeState / PIT_CashFlowState).
    境内 (沪深京) 上市企业全覆盖 (含科创板), 不需 STIB 单独合并.

    口径过滤:
    - IfMerged=1 (合并报表)
    - IfAdjusted=2 (未调整, 原始公告)

    枚举翻译 (派生 *_name 列):
    - BulletinType (LB=1311): 10=预报, 20=定期报告, 60=新会计准则定期, 70=临时公告
    - IfMerged (LB=1189): 1=合并, 2=母公司
    - IfAdjusted (LB=1188): 1/2/4-8 多种调整状态
    - IfComplete (LB=1444): 完整标志
    - AccountingStandards (LB=1455): 1=新, 9=旧
    - EnterpriseType (LB=1414): 99/13/31/33/35/...
    - InfoSourceCode (LB=2181): 信息来源

    业务唯一性: (CompanyCode, EndDate, InfoPublDate, BulletinType, AccountingStandards)
    通过 IfMerged=1, IfAdjusted=2 过滤后简化为 5 元组."""
    return f"""
SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*,
    cst_bul.MS AS bulletin_type_name,
    cst_mrg.MS AS if_merged_name,
    cst_adj.MS AS if_adjusted_name,
    cst_cmp.MS AS if_complete_name,
    cst_ent.MS AS enterprise_type_name,
    cst_src.MS AS info_source_code_name
FROM {T(table_name)} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst_bul ON cst_bul.DM = t.BulletinType        AND cst_bul.LB = 1311
LEFT JOIN {T('CT_SystemConst')} cst_mrg ON cst_mrg.DM = t.IfMerged            AND cst_mrg.LB = 1189
LEFT JOIN {T('CT_SystemConst')} cst_adj ON cst_adj.DM = t.IfAdjusted          AND cst_adj.LB = 1188
LEFT JOIN {T('CT_SystemConst')} cst_cmp ON cst_cmp.DM = t.IfComplete          AND cst_cmp.LB = 1444
LEFT JOIN {T('CT_SystemConst')} cst_ent ON cst_ent.DM = t.EnterpriseType      AND cst_ent.LB = 1414
LEFT JOIN {T('CT_SystemConst')} cst_src ON cst_src.DM = t.InfoSourceCode      AND cst_src.LB = 2181
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.InfoPublDate"""


def _sql_pit_q(table_name: str) -> str:
    """PIT_QIncomeState / PIT_QCashFlowState — 官方单季度版 (含科创板).
    优先用公告披露的单季度值, 不可得则用累计差分计算, 通过 IfCalc 区分.
    口径: IfMerged=1 (单季无 IfAdjusted 概念, 已固定为原始).
    注: PIT_Q* 表无 BulletinType/InfoSourceCode/AccountingStandards 列."""
    return f"""
SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*,
    cst_mrg.MS AS if_merged_name,
    cst_ent.MS AS enterprise_type_name
FROM {T(table_name)} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst_mrg ON cst_mrg.DM = t.IfMerged            AND cst_mrg.LB = 1189
LEFT JOIN {T('CT_SystemConst')} cst_ent ON cst_ent.DM = t.EnterpriseType      AND cst_ent.LB = 1414
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.InfoPublDate"""


def _sql_pit_ttm(table_name: str) -> str:
    """PIT_IncomeStateTTM / PIT_CashFlowStateTTM — 官方 TTM 滚动版 (含科创板).
    口径: IfMerged=1.
    注: PIT_*TTM 表无 BulletinType/InfoSourceCode/AccountingStandards 列."""
    return f"""
SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*,
    cst_mrg.MS AS if_merged_name,
    cst_ent.MS AS enterprise_type_name
FROM {T(table_name)} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst_mrg ON cst_mrg.DM = t.IfMerged            AND cst_mrg.LB = 1189
LEFT JOIN {T('CT_SystemConst')} cst_ent ON cst_ent.DM = t.EnterpriseType      AND cst_ent.LB = 1414
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.InfoPublDate"""


def _sql_derived_pit():
    """财务衍生指标 PIT 版 (LC_FSDerivedData, 旧 fin_derived) — 含 FCFF/FCFE/EBIT/EBITDA/营运资本.
    Type B 跨市场, 主表已含科创板.
    口径: IfAdjusted=2 (未调整) + AccountingStandards=1 (新准则) — 与 Wind 一致.
    业务键: (CompanyCode, EndDate, InfoPublDate, BulletinType)."""
    return f"""
SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*,
    cst_bul.MS AS bulletin_type_name,
    cst_adj.MS AS if_adjusted_name,
    cst_acc.MS AS accounting_standards_name
FROM {T('LC_FSDerivedData')} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst_bul ON cst_bul.DM = t.BulletinType        AND cst_bul.LB = 1311
LEFT JOIN {T('CT_SystemConst')} cst_adj ON cst_adj.DM = t.IfAdjusted          AND cst_adj.LB = 1188
LEFT JOIN {T('CT_SystemConst')} cst_acc ON cst_acc.DM = t.AccountingStandards AND cst_acc.LB = 1455
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.InfoPublDate"""


def _sql_derived_ttm():
    """财务 TTM 衍生指标 (FIN_TTMDerivative, 新接入, 含科创板).
    官方 TTM 计算: 最新报告期是年报则 TTM=年报值; 否则 TTM=本期+(上年年报-上年同期).
    注: FIN_TTMDerivative 无 BulletinType/IfMerged/AccountingStandards, 仅有 MARK 区分."""
    return f"""
SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*
FROM {T('FIN_TTMDerivative')} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.InfoPublDate"""


# ============================ 财务报表附注 (8 目录 + STIB 合并) ============================

def _sql_notes_bs():
    """资产负债表附注 (LC_BalanceSheetPSCN + LC_STIBBalanceSheetPS).
    主表 IfMerged: 1合并/2母公司;  STIB 表 IfMerged: 2合并/4母公司 (字典常量不同!).
    SQL 内统一映射 STIB 2→1, 4→2 与主表对齐.
    注: STIB 表无 InfoSource/CurrencyCode/ItemName/ItemCode, 用 NULL 或等价列替代."""
    return f"""
SELECT * FROM (
    SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*,
        cst_src.MS AS info_source_code_name,
        cst_cur.MS AS currency_code_name
    FROM {T('LC_BalanceSheetPSCN')} t
    JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
    LEFT JOIN {T('CT_SystemConst')} cst_src ON cst_src.DM = t.InfoSourceCode AND cst_src.LB = 2181
    LEFT JOIN {T('CT_SystemConst')} cst_cur ON cst_cur.DM = t.CurrencyCode   AND cst_cur.LB = 1068
    WHERE EXTRACT(YEAR FROM t.EndDate) = :year

    UNION ALL

    SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market,
        ts.ID, ts.CompanyCode, ts.InfoPublDate, ts.EndDate,
        CAST(NULL AS VARCHAR2(50)) AS InfoSource,
        ts.InfoSourceCode,
        CASE ts.IfMerged WHEN 2 THEN 1 WHEN 4 THEN 2 ELSE ts.IfMerged END AS IfMerged,
        ts.ItemCategory,
        ts.ProjectName AS ItemName,
        ts.ItemType AS ItemCode,
        CAST(NULL AS NUMBER(10)) AS CurrencyCode,
        ts.OpeningBalance,
        ts.CalculatingSumStart,
        ts.CurrentIncrease, ts.IncreaseByMA, ts.IncreaseByWriteBack, ts.IncreaseByOtherWay,
        ts.CurrentDecrease, ts.DecreaseByTraOut, ts.DecreaseByAmortization, ts.DecreaseByOtherWay,
        ts.EndingBalance,
        ts.CalculatingSumEnd,
        ts.InsertTime, ts.UpdateTime, ts.JSID,
        cst_src.MS AS info_source_code_name,
        CAST(NULL AS VARCHAR2(100)) AS currency_code_name
    FROM {T('LC_STIBBalanceSheetPS')} ts
    JOIN {_sm_subquery_a_share()} sm ON ts.CompanyCode = sm.CompanyCode
    LEFT JOIN {T('CT_SystemConst')} cst_src ON cst_src.DM = ts.InfoSourceCode AND cst_src.LB = 2181
    WHERE EXTRACT(YEAR FROM ts.EndDate) = :year
) ORDER BY secu_code, end_date, item_code"""


def _sql_notes_is():
    """利润表附注 (LC_IncomeStatementPSCN + LC_STIBIncomeStatePS).
    STIB IfMerged 2/4 同样映射为主表 1/2."""
    return f"""
SELECT * FROM (
    SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*,
        cst_dt.MS  AS date_type_name,
        cst_src.MS AS info_source_code_name,
        cst_cur.MS AS currency_code_name
    FROM {T('LC_IncomeStatementPSCN')} t
    JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
    LEFT JOIN {T('CT_SystemConst')} cst_dt  ON cst_dt.DM  = t.DateType       AND cst_dt.LB  = 1074
    LEFT JOIN {T('CT_SystemConst')} cst_src ON cst_src.DM = t.InfoSourceCode AND cst_src.LB = 2181
    LEFT JOIN {T('CT_SystemConst')} cst_cur ON cst_cur.DM = t.CurrencyCode   AND cst_cur.LB = 1068
    WHERE EXTRACT(YEAR FROM t.EndDate) = :year

    UNION ALL

    SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market,
        ts.ID, ts.CompanyCode, ts.InfoPublDate, ts.EndDate, ts.DateType,
        CASE ts.IfMerged WHEN 2 THEN 1 WHEN 4 THEN 2 ELSE ts.IfMerged END AS IfMerged,
        CAST(NULL AS VARCHAR2(50)) AS InfoSource, ts.InfoSourceCode,
        ts.ItemCategory, ts.ItemType AS ItemCode, ts.ProjectName AS ItemName,
        ts.AmountForCurrent, ts.AmountForLast, ts.AmountForRelations,
        ts.LastSum, CAST(NULL AS NUMBER(10)) AS CurrencyCode,
        ts.InsertTime, ts.JSID, ts.InsertTime, ts.UpdateTime,
        cst_dt.MS  AS date_type_name,
        cst_src.MS AS info_source_code_name,
        CAST(NULL AS VARCHAR2(100)) AS currency_code_name
    FROM {T('LC_STIBIncomeStatePS')} ts
    JOIN {_sm_subquery_a_share()} sm ON ts.CompanyCode = sm.CompanyCode
    LEFT JOIN {T('CT_SystemConst')} cst_dt  ON cst_dt.DM  = ts.DateType       AND cst_dt.LB  = 1074
    LEFT JOIN {T('CT_SystemConst')} cst_src ON cst_src.DM = ts.InfoSourceCode AND cst_src.LB = 2181
    WHERE EXTRACT(YEAR FROM ts.EndDate) = :year
) ORDER BY secu_code, end_date, item_code"""


def _sql_notes_fixed_assets():
    """固定资产折旧附注 (LC_FixedAssetsDepreciation, 仅主板/创业板).
    注: LC_STIBFixedIntAssets 不存在于当前库; 主表无 InfoSourceCode/CurrencyCode."""
    return f"""
SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*
FROM {T('LC_FixedAssetsDepreciation')} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.Mark"""


def _sql_notes_intangible_assets():
    """无形资产描述表 (LC_IntangibleAsset) — 结构: SN/Type/Name/Ownership 等描述字段.
    注: 此表无 EndDate/ItemCode/EndBalance 等附注结构, 按 InfoPublDate 年份分片."""
    return f"""
SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*
FROM {T('LC_IntangibleAsset')} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.InfoPublDate) = :year
ORDER BY sm.SecuCode, t.InfoPublDate, t.SN"""


def _sql_notes_intangible_assets_new():
    """无形资产明细 (新版) (LC_IntangibleAssetNew).
    注: 保守查询, 不假设 InfoSourceCode/CurrencyCode 存在."""
    return f"""
SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*
FROM {T('LC_IntangibleAssetNew')} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate"""


def _sql_notes_int_assets_detail():
    """无形资产细项 (LC_IntAssetsDetail). 注: 表无 InfoSourceCode."""
    return f"""
SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*
FROM {T('LC_IntAssetsDetail')} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate"""


def _sql_notes_other_assets():
    """其他资产附注 (LC_OtherAssets). 注: 表无 InfoSourceCode/CurrencyCode."""
    return f"""
SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*
FROM {T('LC_OtherAssets')} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate"""


def _sql_notes_financial_expense():
    """财务费用附注 (LC_FinancialExpense). 注: 表无 InfoSourceCode/CurrencyCode."""
    return f"""
SELECT sm.SecuCode AS secu_code, sm.SecuMarket AS secu_market, t.*
FROM {T('LC_FinancialExpense')} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate"""


def _sql_fund_portfolio():
    """基金重仓股 (MF_KeyStockPortfolio, 季报前10)。

    聚源字典 table_id=487 明确包含 InfoPublDate / ChangeOfSharesHolding / InvestType。
    InfoPublDate 用于 PIT 和增量水位, ReportDate 仍用于年度分区。
    """
    return f"""
SELECT
    fm.SecuCode AS FundCode, fm.SecuAbbr AS FundAbbr,
    fm.SecuMarket AS fund_secu_market, fm.SecuCategory AS fund_secu_category,
    ksp.InfoPublDate, ksp.ReportDate, ksp.SerialNumber,
    ksp.InvestType,
    stk.SecuCode AS StockCode, stk.SecuAbbr AS StockAbbr,
    CASE stk.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' ELSE 'OTHER' END AS StockExchange,
    ksp.SharesHolding, ksp.ChangeOfSharesHolding, ksp.MarketValue, ksp.RatioInNV
FROM {T('MF_KeyStockPortfolio')} ksp
LEFT JOIN {T('SecuMain')} fm ON ksp.InnerCode = fm.InnerCode
LEFT JOIN {T('SecuMain')} stk ON ksp.StockInnerCode = stk.InnerCode
WHERE EXTRACT(YEAR FROM ksp.ReportDate) = :year
ORDER BY fm.SecuCode, ksp.ReportDate, ksp.SerialNumber"""


def _sql_fund_portfolio_detail():
    """基金股票组合明细 (全持仓, 半年报/年报)。

    MF_StockPortfolioDetail 含 InfoPublDate 字段, 支持严格 PIT。
    仅披露半年报(6-30)和年报(12-31), 披露延迟通常 30-60 天。
    """
    return f"""
SELECT
    fm.SecuCode AS FundCode, fm.SecuAbbr AS FundAbbr,
    fm.SecuMarket AS fund_secu_market, fm.SecuCategory AS fund_secu_category,
    spd.InfoPublDate, spd.ReportDate, spd.SerialNumber, spd.InvestType,
    stk.SecuCode AS StockCode, stk.SecuAbbr AS StockAbbr,
    CASE stk.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' ELSE 'OTHER' END AS StockExchange,
    spd.SharesHolding, spd.ChangeOfSharesHolding, spd.MarketValue, spd.RatioInNV
FROM {T('MF_StockPortfolioDetail')} spd
LEFT JOIN {T('SecuMain')} fm ON spd.InnerCode = fm.InnerCode
LEFT JOIN {T('SecuMain')} stk ON spd.StockInnerCode = stk.InnerCode
WHERE EXTRACT(YEAR FROM spd.ReportDate) = :year
ORDER BY fm.SecuCode, spd.ReportDate, spd.SerialNumber"""


def _sql_fund_bond_portfolio_detail():
    """基金债券组合明细 (MF_BondPortifolioDetail, 半年报/年报, 含 InfoPublDate PIT)。

    注: 聚源表名拼写为 MF_BondPortifolioDetail (非 Portfolio)。
    数据范围: 2000年12月起至今。更新频率: 季度。
    IfInConvertibleTerm: 0=重仓债券, 1=转股期可转债, 2=ABS。

    bond_exchange 映射说明 (SecuMain.SecuMarket):
      83 → SH (上交所), 90 → SZ (深交所)
      89 → IB (银行间债券市场, 国开债/农发债/政金债/短融/MTN 等)
      87 → IB (历史遗留代码, 与 89 均指银行间, 保留兼容)
      其余 → OTHER (三板/上清所平台/柜台等小众市场)

    覆盖限制: 本表只录"重仓债券前N名"，不是全量债券持仓；
    银行间债券如持仓分散则可能不进重仓阈值 (bond_exchange=IB 行数因基金而异)。
    """
    return f"""
SELECT
    fm.SecuCode          AS fund_code,
    fm.SecuAbbr          AS fund_abbr,
    fm.SecuMarket        AS fund_secu_market,
    fm.SecuCategory      AS fund_secu_category,
    bpd.InfoPublDate,
    bpd.ReportDate,
    bpd.SerialNumber,
    bnd.SecuCode         AS bond_code,
    bnd.SecuAbbr         AS bond_abbr,
    CASE bnd.SecuMarket
        WHEN 83 THEN 'SH'
        WHEN 90 THEN 'SZ'
        WHEN 89 THEN 'IB'
        WHEN 87 THEN 'IB'
        ELSE 'OTHER'
    END                  AS bond_exchange,
    bpd.HoldVolume       AS shares_holding,
    bpd.MarketValue      AS market_value,
    bpd.RatioInNV        AS ratio_in_nv,
    bpd.IfInConvertibleTerm AS if_convertible
FROM {T('MF_BondPortifolioDetail')} bpd
LEFT JOIN {T('SecuMain')} fm  ON bpd.InnerCode = fm.InnerCode
LEFT JOIN {T('SecuMain')} bnd ON bpd.BondCode  = bnd.InnerCode
WHERE EXTRACT(YEAR FROM bpd.ReportDate) = :year
ORDER BY fm.SecuCode, bpd.ReportDate, bpd.SerialNumber"""


def _sql_fund_futures_detail():
    """基金期货投资明细 (MF_FundFuturesDetail, 季报, 含方向多/空)。

    数据范围: 2012-06-30 至今。更新频率: 季度。
    ContractType: 22=股指期货, 76=国债期货。
    SharesNature: 1=多, 2=空。
    通过 Fut_ContractMain JOIN 拿合约代码。
    """
    return f"""
SELECT
    fm.SecuCode              AS fund_code,
    fm.SecuAbbr              AS fund_abbr,
    fm.SecuMarket            AS fund_secu_market,
    fm.SecuCategory          AS fund_secu_category,
    ffd.InfoPublDate,
    ffd.ReportDate,
    ffd.SerialNumber,
    ffd.FutExchangeCode      AS contract_code,
    ffd.ContractName         AS contract_name,
    cm.ContractCode          AS contract_short_code,
    ffd.ContractType         AS contract_type,
    ffd.SharesNature         AS direction,
    ffd.SharesHolding        AS contracts_held,
    ffd.MarketValue          AS market_value,
    ffd.FutFairValueChange   AS fair_value_change
FROM {T('MF_FundFuturesDetail')} ffd
LEFT JOIN {T('SecuMain')} fm ON ffd.InnerCode = fm.InnerCode
LEFT JOIN {T('Fut_ContractMain')} cm ON ffd.ContractInnerCode = cm.ContractInnerCode
WHERE EXTRACT(YEAR FROM ffd.ReportDate) = :year
ORDER BY fm.SecuCode, ffd.ReportDate, ffd.SerialNumber"""


def _sql_index_members():
    return f"""
SELECT
    idx.SecuCode AS IndexCode, idx.SecuAbbr AS IndexAbbr,
    stk.SecuCode AS StockCode, stk.SecuAbbr AS StockAbbr,
    idx.SecuMarket AS index_secu_market, idx.SecuCategory AS index_secu_category,
    stk.SecuMarket AS stock_secu_market, stk.SecuCategory AS stock_secu_category,
    CASE stk.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' ELSE 'OTHER' END AS StockExchange,
    ic.InDate, ic.OutDate, ic.Flag
FROM {T('LC_IndexComponent')} ic
LEFT JOIN {T('SecuMain')} idx ON ic.IndexInnerCode = idx.InnerCode
LEFT JOIN {T('SecuMain')} stk ON ic.SecuInnerCode = stk.InnerCode

ORDER BY idx.SecuCode, ic.InDate, stk.SecuCode"""


def _probe_index_members():
    """查 LC_IndexComponent / LC_IndexComponentsWeight 源表是否含美股成分 (--probe 用)。

    起因 (2026-09-04 用户质疑): agent 曾用本地缓存 stockexchange 只有 SH/SZ 反推
    "源表只含 A 股" —— **该推理无效**, 因为两条导出 SQL 都在库侧屏蔽了美股:
      - _sql_index_members: WHERE stk.SecuMarket IN (83, 90) + JOIN SecuMain
      - _sql_index_weight : 无市场过滤, 但 JOIN SecuMain (INNER)
    美股证券登记在 **US_SecuMain**, 不在 SecuMain —— INNER JOIN SecuMain 会把美股成分全部丢掉,
    所以本地缓存无论如何都看不到美股, 与源表实际覆盖无关。只有在库侧才能分辨。

    判据不依赖 JOIN: 聚源美股 InnerCode 实测落在 7,000,001~7,148,581 段
    (取自 us_stock_adj_quote_1d 落地数据), A 股 InnerCode 远小于此。
    """
    return [
        (
            "LC_IndexComponent 成分证券落在哪个主表 (决定性: in_us_secumain > 0 即含美股)",
            f"""
SELECT COUNT(*) AS total_rows,
    COUNT(DISTINCT ic.SecuInnerCode) AS distinct_secu,
    SUM(CASE WHEN sm.InnerCode IS NOT NULL THEN 1 ELSE 0 END) AS in_cn_secumain,
    SUM(CASE WHEN usm.InnerCode IS NOT NULL THEN 1 ELSE 0 END) AS in_us_secumain,
    SUM(CASE WHEN sm.InnerCode IS NULL AND usm.InnerCode IS NULL THEN 1 ELSE 0 END) AS in_neither,
    SUM(CASE WHEN ic.SecuInnerCode >= 7000000 THEN 1 ELSE 0 END) AS innercode_ge_7m
FROM {T('LC_IndexComponent')} ic
LEFT JOIN {T('SecuMain')} sm ON ic.SecuInnerCode = sm.InnerCode
LEFT JOIN {T('US_SecuMain')} usm ON ic.SecuInnerCode = usm.InnerCode""",
        ),
        (
            "LC_IndexComponent 成分证券的 SecuMarket 分布 (含 US_SecuMain 侧; 76/77/78 = AMEX/NASDAQ/NYSE)",
            f"""
SELECT COALESCE(sm.SecuMarket, usm.SecuMarket) AS secu_market,
    CASE WHEN sm.InnerCode IS NOT NULL THEN 'SecuMain'
         WHEN usm.InnerCode IS NOT NULL THEN 'US_SecuMain'
         ELSE 'neither' END AS src_table,
    COUNT(*) AS row_cnt,
    COUNT(DISTINCT ic.SecuInnerCode) AS secu_cnt,
    COUNT(DISTINCT ic.IndexInnerCode) AS index_cnt
FROM {T('LC_IndexComponent')} ic
LEFT JOIN {T('SecuMain')} sm ON ic.SecuInnerCode = sm.InnerCode
LEFT JOIN {T('US_SecuMain')} usm ON ic.SecuInnerCode = usm.InnerCode
GROUP BY COALESCE(sm.SecuMarket, usm.SecuMarket),
    CASE WHEN sm.InnerCode IS NOT NULL THEN 'SecuMain'
         WHEN usm.InnerCode IS NOT NULL THEN 'US_SecuMain'
         ELSE 'neither' END
ORDER BY row_cnt DESC""",
        ),
        (
            "旗舰美股指数在成分表里到底有没有记录 (SPX/NDX/DJI/RUT/IXIC)",
            f"""
SELECT idx.SecuCode AS index_code, idx.SecuAbbr AS index_abbr,
    idx.SecuMarket AS index_market,
    COUNT(ic.ID) AS member_rows,
    COUNT(DISTINCT ic.SecuInnerCode) AS member_secus,
    MIN(ic.InDate) AS min_indate, MAX(ic.InDate) AS max_indate
FROM {T('SecuMain')} idx
LEFT JOIN {T('LC_IndexComponent')} ic ON ic.IndexInnerCode = idx.InnerCode
WHERE idx.SecuCode IN ('SPX', 'NDX', 'DJI', 'RUT', 'IXIC', '000300', '000905')
GROUP BY idx.SecuCode, idx.SecuAbbr, idx.SecuMarket
ORDER BY member_rows DESC""",
        ),
        (
            "同样问题问权重表 LC_IndexComponentsWeight",
            f"""
SELECT COUNT(*) AS total_rows,
    SUM(CASE WHEN sm.InnerCode IS NOT NULL THEN 1 ELSE 0 END) AS in_cn_secumain,
    SUM(CASE WHEN usm.InnerCode IS NOT NULL THEN 1 ELSE 0 END) AS in_us_secumain,
    SUM(CASE WHEN sm.InnerCode IS NULL AND usm.InnerCode IS NULL THEN 1 ELSE 0 END) AS in_neither
FROM {T('LC_IndexComponentsWeight')} cw
LEFT JOIN {T('SecuMain')} sm ON cw.InnerCode = sm.InnerCode
LEFT JOIN {T('US_SecuMain')} usm ON cw.InnerCode = usm.InnerCode""",
        ),
    ]


def _sql_index_weight():
    return f"""
SELECT
    idx.SecuCode AS IndexCode,
    stk.SecuCode AS StockCode,
    CASE stk.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' ELSE 'OTHER' END AS StockExchange,
    cw.EndDate, cw.Weight
FROM {T('LC_IndexComponentsWeight')} cw
LEFT JOIN {T('SecuMain')} idx ON cw.IndexCode = idx.InnerCode
LEFT JOIN {T('SecuMain')} stk ON cw.InnerCode = stk.InnerCode
WHERE EXTRACT(YEAR FROM cw.EndDate) = :year
ORDER BY cw.EndDate, idx.SecuCode, stk.SecuCode"""


def _sql_cpi():
    """CPI (ED_ConsumerPriceIndex). 信息发布日字段在本表为 InfoPublDate.
    补 CPIFishandSeaFood (水产品)."""
    return f"""
SELECT EndDate, InfoPublDate, Sources, ReportPeriod, ReportArea, Province,
    CPI, CPIFood, CPIGrain, CPIMeatPoultry, CPIEgg, CPIFishandSeaFood,
    CPIVegetable, CPIFruits, CPITobacco, CPICloth,
    CPIHousing, CPIMedicare, CPITrafficCommunication,
    CPIEntertainmentService, CPIFamilyEquipmentService, CPIEatOut
FROM {T('ED_ConsumerPriceIndex')}

ORDER BY EndDate"""


def _sql_ppi():
    """PPI (ED_ProducerPIForMP). 该表只有 InfoSource (varchar), 无 InfoPublDate;
    历史 SQL 误用 InfoPublDate 致 ORA-00904, 全表导出失败."""
    return f"""
SELECT EndDate, InfoSource, ReportPeriod, ReportArea, Province,
    AdjustMark, IndexType, IndexName, IndexCode, IndexValue
FROM {T('ED_ProducerPIForMP')}

ORDER BY EndDate, IndexCode"""


def _sql_yield_curve():
    """中债登债券收益率曲线 (Bond_CBYieldCurve)。

    2026-04-22 multi_asset_allocator 修正: 原 SQL 查 Bond_SAPYieldCurve 无效
    (聚源 SAP 表仅含美国/日本国债, CurveCode=188/189; 中债登曲线在 Bond_CBYieldCurve)。

    CurveCode 字典 (CT_SystemConst LB=1448):
      - 10 = 银行间固定利率国债收益率曲线  ← CGB10Y / CGB1Y 源
      - 12 = 银行间固定利率政策性金融债收益率曲线

    YieldTypeCode:
      - 1 = 到期  ← risk_free_rate 用这个
      - 2 = 即期
      - 3 = 远期的到期, 4 = 远期的即期, 5 = 远期 (不要)

    注意: `YIELD` 是 Oracle 保留字, 必须用 `yc."YIELD"` 双引号 + 大写引用。
    Oracle 默认把不带引号的标识符存为大写 (即 `Yield` DDL 实际存为 `YIELD`),
    所以引用时必须 `yc."YIELD"`。SQLAlchemy 返回时会自动 lowercase 给 Python。

    输出:
      - end_date: 交易日
      - curve_code: 10 / 12
      - curve_type: 中文名 (银行间固定利率国债...)
      - yield_type: 到期 / 即期
      - yield_type_code: 1 / 2
      - years_to_maturity: 待偿期 (年, float)
      - yield_rate: 收益率 (小数; 0.025 = 2.5%)
    """
    return f"""
SELECT
    yc.EndDate         AS end_date,
    yc.CurveCode       AS curve_code,
    yc.CurveType       AS curve_type,
    yc.YieldType       AS yield_type,
    yc.YieldTypeCode   AS yield_type_code,
    yc.YearsToMaturity AS years_to_maturity,
    yc."YIELD"         AS yield_rate
FROM {T('Bond_CBYieldCurve')} yc
  WHERE EXTRACT(YEAR FROM yc.EndDate) = :year
ORDER BY yc.EndDate, yc.CurveCode, yc.YieldTypeCode, yc.YearsToMaturity"""


def _sql_special_trade():
    return f"""
SELECT
    sm.SecuCode, sm.SecuAbbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    st.InfoPublDate, st.SecurityAbbr,
    st.SpecialTradeType,
    cst.MS AS special_trade_type_name,
    st.SpecialTradeTime, st.SpecialTradeExplain, st.SpecialTradeReason
FROM {T('LC_SpecialTrade')} st
LEFT JOIN {T('SecuMain')} sm ON st.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst ON cst.DM = st.SpecialTradeType AND cst.LB = 1185

ORDER BY sm.SecuCode, st.SpecialTradeTime"""


def _sql_consensus_forecast():
    """个股一致预期 (C_EX_DataStock, 产品13-盈利预测_衍生数据, 116列)。
    按 EndDate 年份分区。表已自带 SecuCode/SecuAbbr，JOIN SecuMain 取 exchange。
    """
    return f"""
SELECT
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    ds.*
FROM {T('C_EX_DataStock')} ds
LEFT JOIN {T('SecuMain')} sm ON ds.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM ds.EndDate) = :year
ORDER BY ds.SecuCode, ds.EndDate, ds.ForecastYear"""


def _sql_profit_forecast():
    """单篇研报盈利预测 (C_RR_ProfitForecast, 产品13-盈利预测_基础数据, 48列)。
    按 WritingDate 年份分区。表已自带 SecuCode/SecuAbbr/InnerCode。
    """
    return f"""
SELECT pf.*
FROM {T('C_RR_ProfitForecast')} pf
  WHERE EXTRACT(YEAR FROM pf.WritingDate) = :year
ORDER BY pf.SecuCode, pf.WritingDate, pf.ForecastYear"""


def _sql_macro_indicator_meta():
    """宏观指标主表 (C_ED_IndicatorMain, 产品13-新版宏观库)。
    全量导出指标元数据：名称、单位、频率、起止日期等。
    """
    return f"""
SELECT
    im.IndicatorCode, im.IndicatorName,
    im.InfoSourceCode, im.InfoSource,
    im.IndiCategory,
    cat.MS AS indi_category_name,
    im.IndiState,
    im.BeginDate, im.EndDate,
    im.UnitCode,
    unit.MS AS unit_name,
    im.UnitCodeReport,
    unit_rpt.MS AS unit_report_name,
    im.PowerNumber,
    im.DisclosureFrequency,
    freq.MS AS frequency_name,
    im.DataTable, im.IndiDimension, im.IndiRemark
FROM {T('C_ED_IndicatorMain')} im
LEFT JOIN {T('C_ED_IDXSystemConst')} cat ON cat.DM = im.IndiCategory AND cat.LB = 1001
LEFT JOIN {T('C_ED_IDXSystemConst')} unit ON unit.DM = im.UnitCode AND unit.LB = 17
LEFT JOIN {T('C_ED_IDXSystemConst')} unit_rpt ON unit_rpt.DM = im.UnitCodeReport AND unit_rpt.LB = 17
LEFT JOIN {T('C_ED_IDXSystemConst')} freq ON freq.DM = im.DisclosureFrequency AND freq.LB = 11
ORDER BY im.IndicatorCode"""


def _sql_macro_indicator_tree():
    """宏观指标树 (C_ED_IndicatorTree, 产品13-新版宏观库)。
    全量导出分类层次结构。
    """
    return f"""
SELECT t.NodeCode, t.NodeName, t.NodeAbbr, t.ChiSpelling,
    t.ParentNode, t.BrotherNo, t.LevelNumber,
    t.NoteCategory, t.NodeState, t.VersionCode
FROM {T('C_ED_IndicatorTree')} t
ORDER BY t.VersionCode, t.ParentNode, t.BrotherNo"""


def _sql_suspension():
    """停牌复牌历史 (LC_SuspendResumption, 2006至今)。
    JOIN CT_SystemConst 解码 SuspendStatement (LB=1654) 和 SuspendType (LB=2546)。
    仅取 A 股 (SecuCategory=1, SecuMarket IN 83,90)。
    """
    return f"""
SELECT
    sm.SecuCode, sm.SecuAbbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    sr.SuspendDate, sr.SuspendTime, sr.ResumptionDate, sr.ResumptionTime,
    sr.SuspendReason,
    sr.SuspendStatement,
    cst1.MS AS suspend_statement_name,
    sr.SuspendTerm,
    sr.SuspendType,
    cst2.MS AS suspend_type_name,
    sr.ResumptionStatement,
    sr.InfoPublDate
FROM {T('LC_SuspendResumption')} sr
LEFT JOIN {T('SecuMain')} sm ON sr.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst1 ON cst1.DM = sr.SuspendStatement AND cst1.LB = 1654
LEFT JOIN {T('CT_SystemConst')} cst2 ON cst2.DM = sr.SuspendType AND cst2.LB = 2546

ORDER BY sm.SecuCode, sr.SuspendDate"""


def _sql_industry_class():
    """公司行业划分 (LC_ExgIndustry, 多标准: 证监会/中信/申万/GICS等)。
    包含历史记录：IfPerformed=1 为当前生效，IfPerformed=2 + CancelDate 为历史。
    Standard 解码为行业标准名称。
    """
    return f"""
SELECT
    sm.SecuCode, sm.SecuAbbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    ei.InfoPublDate, ei.InfoSource,
    ei.Standard,
    cst.MS AS standard_name,
    ei.Industry,
    ei.IfPerformed, ei.CancelDate,
    ei.FirstIndustryCode, ei.FirstIndustryName,
    ei.SecondIndustryCode, ei.SecondIndustryName,
    ei.ThirdIndustryCode, ei.ThirdIndustryName,
    ei.FourthIndustryCode, ei.FourthIndustryName
FROM {T('LC_ExgIndustry')} ei
LEFT JOIN {T('SecuMain')} sm ON ei.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst ON cst.DM = ei.Standard AND cst.LB = 1081

ORDER BY sm.SecuCode, ei.Standard, ei.InfoPublDate"""


def _sql_industry_change():
    """公司行业变更追溯 (LC_ExgIndChange, 申万2021版等)。
    对公司从上市至今的行业变化进行追溯，同一标准下历史变更完整记录。
    """
    return f"""
SELECT
    sm.SecuCode, sm.SecuAbbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    ec.InfoPublDate, ec.InfoSource,
    ec.Standard,
    cst.MS AS standard_name,
    ec.Industry,
    ec.IfExecuted, ec.CancelDate,
    ec.FirstIndustryCode, ec.FirstIndustryName,
    ec.SecondIndustryCode, ec.SecondIndustryName,
    ec.ThirdIndustryCode, ec.ThirdIndustryName,
    ec.FourthIndustryCode, ec.FourthIndustryName
FROM {T('LC_ExgIndChange')} ec
LEFT JOIN {T('SecuMain')} sm ON ec.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst ON cst.DM = ec.Standard AND cst.LB = 1081

ORDER BY sm.SecuCode, ec.Standard, ec.InfoPublDate"""


def _sql_express_report():
    """业绩快报 (LC_FSPerformedLetters, 107列, 2003至今)。
    按 EndDate 年份分区。全量字段导出（含本期值、上年同期值、期初值、同比等）。
    关联 SecuMain 获取证券代码；过滤 PeriodMark=3(期末累计) + IfNew=1(最新)。
    """
    return f"""
SELECT sm.SecuCode, sm.SecuMarket, t.*
FROM {T('LC_FSPerformedLetters')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.InfoPublDate"""


def _sql_performance_forecast():
    """业绩预告 (LC_PerformanceForecast, 30列, 1998至今)。
    按 EndDate 年份分区。解码 ForcastType (LB=1158) 和 ForecastObject (LB=1505)。
    不导出 CLOB 字段 ForcastContent（内容描述过大）和废弃字段。

    ⚠ CompanyCode → SecuMain 一对多: 同一 CompanyCode 在 SecuMain 可能有多个
    SecuCategory=1 的 SecuCode (新三板/精选层 118xxx 临时码 / X-prefix / 99F
    等), 直接 JOIN 会产生 1200+ 行 secucode 非标 (如 118013/X23041/99FA95).
    用 ROW_NUMBER 取每 CompanyCode 最早上市的主代码作为代表."""
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.InfoPublDate, t.EndDate,
    t.ForcastType,
    cst1.MS AS forcast_type_name,
    t.ResultStatement,
    t.ForecastObject,
    cst2.MS AS forecast_object_name,
    t.EValueFloor, t.EValueCeiling,
    t.EGrowthRateFloor, t.EGrowRateFloorC,
    t.EGrowthRateCeiling, t.EGrowthRateCeilC,
    t.EEarningFloor, t.EEarningCeiling, t.LastEarning,
    t.EProfitFloor, t.EProfitCeiling, t.LastProfit,
    t.EEPSFloor, t.EEPSCeiling, t.LastEPS
FROM {T('LC_PerformanceForecast')} t
JOIN (
    SELECT CompanyCode, SecuCode, SecuMarket
    FROM (
        SELECT CompanyCode, SecuCode, SecuMarket,
               ROW_NUMBER() OVER (
                   PARTITION BY CompanyCode
                   ORDER BY CASE WHEN SecuCategory = 1 THEN 0 ELSE 1 END,
                            CASE WHEN REGEXP_LIKE(SecuCode,
                                 '^(00|30|60|68|92|83|87|43)\\d{{4}}$') THEN 0 ELSE 1 END,
                            CASE WHEN SecuMarket IN (83, 90, 81) THEN 0 ELSE 1 END,
                            NVL(ListedDate, DATE '9999-12-31') ASC, SecuCode ASC
               ) rn
        FROM {T('SecuMain')}
    ) WHERE rn = 1
) sm ON t.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst1 ON cst1.DM = t.ForcastType AND cst1.LB = 1158
LEFT JOIN {T('CT_SystemConst')} cst2 ON cst2.DM = t.ForecastObject AND cst2.LB = 1505
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.InfoPublDate"""


def _sql_share_stru():
    """股本结构变动 (LC_ShareStru, 80列, 1990至今)。
    按 CompanyCode JOIN，事件型数据（每次股本变动一条记录）。
    解码 ChangeType (LB=1022) 获取变动原因中文名。
    导出全量字段（t.*），post_process 自动清理内部字段。
    """
    return f"""
SELECT
    sm.SecuCode, sm.SecuAbbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.EndDate, t.InfoPublDate, t.PerValue,
    t.TotalShares, t.Ashares, t.AFloats,
    t.RestrictedAShares, t.NonResiSharesJY,
    t.RestrictAShareP, t.NonRestrictedShares,
    t.NonListedShares,
    t.BsharesTotal, t.ListedBShares, t.NonResiBShares,
    t.Hshares, t.RestrictedHShares, t.NonRestrictedHShares,
    t.OtherFloatShares,
    t.RestrictedShares,
    t.StateHolding, t.SLegalPersonHolding,
    t.OtherDCapitalHolding, t.DLegalPersonHolding, t.DNaturalPersonHolding,
    t.ManagementShares, t.ForeignHolding, t.FLegalPersonHolding, t.FNaturalPersonHolding,
    t.FloatShare, t.AFloatListed,
    t.StategicInvestorShares, t.CommonLPShares, t.MutualFundShares,
    t.RestrictedAFloatShares,
    t.ForeignHoldingAshares,
    t.ChangeType,
    cst.MS AS change_type_name,
    t.ChangeReason,
    t.GDRshares, t.PreferredAndOtherShares, t.PreferredShares
FROM {T('LC_ShareStru')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst ON cst.DM = t.ChangeType AND cst.LB = 1022

ORDER BY sm.SecuCode, t.EndDate"""


def _sql_free_float():
    """自由流通股本 (LC_FreeFloat, 22列, 2005至今)。
    按 InnerCode JOIN，事件型数据（每次股本变动一条记录）。
    解码 ChangeType (LB=2222) 获取变动类型中文名。
    """
    return f"""
SELECT
    sm.SecuCode, sm.SecuAbbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.ChangeDate, t.InfoPublDate,
    t.ChangeType,
    cst.MS AS change_type_name,
    t.IfCompBhv,
    t.TotalAShare, t.AFloats, t.InactiveFloats,
    t.GovInactFloats, t.NonGovInactFLoats, t.ForgnInactFloats,
    t.NaturPersnInactFloats, t.OthrSharHldInactFloats,
    t.FreeFloats, t.FreeFloatRatio,
    t.AdjFreeFloatRatio, t.AdjFreeFloats
FROM {T('LC_FreeFloat')} t
LEFT JOIN {T('SecuMain')} sm ON t.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst ON cst.DM = t.ChangeType AND cst.LB = 2222

ORDER BY sm.SecuCode, t.ChangeDate"""


def _sql_valuation_1d():
    """每日估值指标 (LC_DIndicesForValuation, 51列, 1990至今)。
    按 InnerCode JOIN，日度数据，按年分区。
    选取市值、PE/PB/PS/PCF/股息率/EV 等核心估值字段。
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.TradingDay,
    t.TotalMV, t.TotalMV2, t.TotalASMV, t.NegotiableMV,
    t.PELYR, t.PE, t.PETTMCut,
    t.ForwardPEQA, t.ForwardPEHR, t.PEG,
    t.PB, t.PBLF,
    t.PS, t.PSTTM,
    t.PCF, t.PCFTTM,
    t.PCFS, t.PCFSTTM,
    t.DividendRatioLYR, t.DividendRatio,
    t.EnterpriseValueW, t.EnterpriseValueN,
    t.EVToEBITDA, t.EVToOR
FROM {T('LC_DIndicesForValuation')} t
LEFT JOIN {T('SecuMain')} sm ON t.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM t.TradingDay) = :year
ORDER BY sm.SecuCode, t.TradingDay"""


def _sql_exec_holdings():
    """管理层持股及报酬 (LC_ExecutivesHoldings, 39列, 1989至今)。
    按 EndDate 年份分区。包含董事/监事/高管的持股数量和年度报酬。
    解码 Position (LB=1182) 获取职位代码名称。
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.InfoPublDate, t.EndDate, t.SequenceNumber,
    t.LeaderName,
    t.PositionDescription,
    t.Position,
    cst_pos.MS AS position_name,
    t.IfIn,
    t.ShareAmountBeginning, t.ShareAmount,
    t.IndirectShares,
    t.HoldAShareSum, t.HoldBShareSum, t.HoldHShareSum,
    t.ChangeReason, t.ChangeType, t.ChangeMethod,
    t.AnnualReward, t.Subsidy,
    t.CurrencyUnit,
    t.IfOtherPay,
    t.SharesExercisable, t.SharesExercised, t.ExercisePrice
FROM {T('LC_ExecutivesHoldings')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst_pos ON cst_pos.DM = t.Position AND cst_pos.LB = 1182
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.SequenceNumber"""


def _sql_reward_stat():
    """管理层报酬统计 (LC_RewardStat, 14列, 2001至今)。
    快照型。包含报酬总额、前三名董事/高管报酬、独立董事津贴等。
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.InfoPublDate, t.EndDate,
    t.TotalYearPay, t.NumPayManagers,
    t.High3Directors, t.High3Managers,
    t.TotalIndeSupeYearPay, t.TotalIndeSubsidy,
    t.Statement
FROM {T('LC_RewardStat')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode

ORDER BY sm.SecuCode, t.EndDate"""


def _sql_leader_position():
    """领导人任职情况 (LC_LeaderPosition, 17列, 全历史)。
    快照型。董事会/监事会/经营层领导人历史任职变动，含职位名称、起止日。
    解码 PositionCode (LB=1182), PositionType (LB=1420), ChangeType (LB=1338)。
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.LeaderName, t.PersonalCode,
    t.BirthYM, t.BirthYMInfo,
    t.Position,
    t.PositionCode,
    cst_pos.MS AS position_code_name,
    t.PositionType,
    cst_type.MS AS position_type_name,
    t.CandidacyDate, t.BeginningDate, t.EndDate,
    t.ChangeReason,
    t.ChangeType,
    cst_chg.MS AS change_type_name,
    t.IfPosition
FROM {T('LC_LeaderPosition')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst_pos ON cst_pos.DM = t.PositionCode AND cst_pos.LB = 1182
LEFT JOIN {T('CT_SystemConst')} cst_type ON cst_type.DM = t.PositionType AND cst_type.LB = 1420
LEFT JOIN {T('CT_SystemConst')} cst_chg ON cst_chg.DM = t.ChangeType AND cst_chg.LB = 1338

ORDER BY sm.SecuCode, t.LeaderName, t.BeginningDate"""


def _sql_holder_num():
    """股东户数 (LC_SHNumber, 71列, 1991至今)。
    按 EndDate 年份分区。聚源直接提供 A 股户均持股比例 AHoldProportionPAccount。
    因子 holder_avgpctchange 用于 Stacking 集成选股 (SPEC v1.2)。
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.EndDate, t.InfoPublDate,
    t.NumApproxiMark,
    t.SHNum, t.AverageHoldSum, t.HoldProportionPAccount, t.ProportionChange,
    t.AvgHoldSumGRQuarter, t.ProportionGRQuarter,
    t.AvgHoldSumGRHalfAYear, t.ProportionGRHalfAYear,
    t.ASHNum, t.AAverageHoldSum, t.AHoldProportionPAccount, t.AProportionChange,
    t.AAvgHoldSumGRQuarter, t.AProportionGRQuarter,
    t.AAvgHoldSumGRHalfAYear, t.AProportionGRHalfAYear,
    t.AFAverageHoldSum, t.AFHoldProportionPAccount, t.AFProportionChange,
    t.AFAvgHoldSumGRQuarter, t.AFProportionGRQuarter,
    t.AFAvgHoldSumGRHalfAYear, t.AFProportionGRHalfAYear,
    t.StaffSHNum
FROM {T('LC_SHNumber')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate"""


def _sql_stock_holding_stat():
    """股东持股统计全表 (LC_StockHoldingSt, 1991至今)。

    该表是机构/股东持股统计宽表，QFII、基金、社保、保险、券商、信托等字段
    均在同一张表内。导出必须拉取全字段，不能只拉 QFII 子集。
    """
    return f"""
SELECT
    sm.SecuCode AS secu_code,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    COALESCE(t.InsertTime, t.StatDate, t.UpdateTime, t.EndDate) AS ann_date,
    t.JSID AS source_jsid,
    'LC_StockHoldingSt' AS source_table,
    t.*
FROM {T('LC_StockHoldingSt')} t
JOIN {_sm_subquery_a_share()} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, ann_date, t.JSID"""


def _sql_analyst_rating():
    """个股评级统计 (C_EX_Stock, 30列, 2005至今)。
    统计窗口固定取 StatisPeriod=90, StatisType='d'（90日滚动评级统计）。
    关键字段:
      StandardScore   — 评级均值 (买入=1 / 卖出=5，数值越小评级越高)
      RatingAdd       — 评级提高次数（上调家数）
      RatingReduce    — 评级调低次数（下调家数）
      RatingNum       — 评级总数量
    关联: InnerCode → SecuMain.InnerCode。
    用于 macro_cycle_rf_stock SPEC §5.2 因子 rating_average / rating_change。
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.EndDate,
    t.StatisPeriod, t.StatisType,
    t.StandardScore,
    t.RatingNum,
    t.RatingAdd, t.RatingRetain, t.RatingReduce, t.RatingFirst,
    t.BuyNum, t.AddNum, t.NeutralNum, t.ReduceNum, t.SellNum,
    t.OrgBuy, t.OrgAdd, t.OrgNeutral, t.OrgReduce, t.OrgSell,
    t.RatingOrgNum, t.RatingReNum,
    t.LatestRatingDate,
    t.CalDate
FROM {T('C_EX_Stock')} t
LEFT JOIN {T('SecuMain')} sm ON t.InnerCode = sm.InnerCode
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate"""


def _sql_analyst_target_price():
    """个股一致目标价 (C_EX_TargetPrice, 26列, 2006至今)。
    统计窗口固定取 StatisPeriod=90, StatisType='d'。
    关键字段:
      TargetPriceAvg  — 平均目标价（用于计算 rating_targetprice 上行空间）
      ExTarPriAvg     — 除权后平均目标价（复权用）
    关联: InnerCode → SecuMain.InnerCode。
    用于 macro_cycle_rf_stock SPEC §5.2 因子 rating_targetprice。
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.EndDate,
    t.StatisPeriod, t.StatisType,
    t.TargetPriceAvg, t.ExTarPriAvg,
    t.TargetPriceMax, t.ExTarPriMax,
    t.TargetPriceMin, t.ExTarPriMin,
    t.TargetPriceMedian, t.ExTarPriMedian,
    t.TargetPriceSD, t.ExTarPriSD,
    t.NTargetPrice, t.NOrgTargetPrice, t.NResearcher,
    t.RemovetheMaxandMin, t.ExReMaxandMin,
    t.CalDate
FROM {T('C_EX_TargetPrice')} t
LEFT JOIN {T('SecuMain')} sm ON t.InnerCode = sm.InnerCode
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate"""


def _sql_top10_shareholders():
    """前十大股东名单 (LC_MainSHListNew, 65列, 1992至今)。
    按 EndDate 年份分区。筛选 InfoTypeCode IN (1,2): 前十大股东 + 前十流通股东。

    ⚠ CompanyCode → SecuMain 一对多陷阱: 同一家公司在 SecuMain 可能有多个
    SecuCategory=1 的 SecuCode (e.g. 新三板/精选层 118xxx 转主板后, 旧代码与
    新代码并存). 直接 JOIN 会导致 5x 行重复. 用 ROW_NUMBER 取每 CompanyCode
    最早上市的主代码作为代表."""
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.EndDate, t.InfoPublDate,
    t.InfoTypeCode,
    t.SHNo, t.SHSerial,
    t.SHList, t.SHAttribute,
    t.SHKindCode, t.SHKind,
    t.SHTypeCode, t.SHType,
    t.HoldSum,
    t.RestrainedTShare, t.UnstintedTShare,
    t.HoldChangeType, t.HoldSumChange, t.HoldSumChangeRate,
    t.PCTOfTotalShares, t.PCTOfFloatShares, t.PCTOfNRShares,
    t.HoldAShareSum, t.HoldBShareSum, t.HoldHShareSum,
    t.PledgeInvolvedSum, t.FreezeInvolvedSum,
    t.ConnectionRelation
FROM {T('LC_MainSHListNew')} t
JOIN (
    SELECT CompanyCode, SecuCode, SecuMarket
    FROM (
        SELECT CompanyCode, SecuCode, SecuMarket,
               ROW_NUMBER() OVER (
                   PARTITION BY CompanyCode
                   ORDER BY CASE WHEN SecuCategory = 1 THEN 0 ELSE 1 END,
                            CASE WHEN REGEXP_LIKE(SecuCode,
                                 '^(00|30|60|68|92|83|87|43)\\d{{4}}$') THEN 0 ELSE 1 END,
                            CASE WHEN SecuMarket IN (83, 90, 81) THEN 0 ELSE 1 END,
                            NVL(ListedDate, DATE '9999-12-31') ASC, SecuCode ASC
               ) rn
        FROM {T('SecuMain')}
    ) WHERE rn = 1
) sm ON t.CompanyCode = sm.CompanyCode
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.InfoTypeCode, t.SHNo"""


def _sql_supp_cust():
    """公司供应商与客户 (LC_SuppCustDetail, 19列, 2015至今)。
    快照型。前五大客户/供应商明细+合计，含交易金额、占比。
    RelationType: 4=客户, 6=供应商; SerialNumber: 999=前5大合计, 1-5=逐条明细。
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.InfoPublDate, t.EndDate,
    t.RelationType,
    t.SerialNumber,
    t.RelatedPartyName,
    t.TradingValue,
    t.Ratio,
    t.Remark
FROM {T('LC_SuppCustDetail')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode

ORDER BY sm.SecuCode, t.EndDate, t.RelationType, t.SerialNumber"""


def _sql_cm_opt_iv():
    """商品期权隐含波动率 (Opt_DailyQuote + Opt_OptionContract, 全品种)。
    导出所有商品期权合约的 IV，ATM 筛选在 Python 端完成。
    不限品种，拉取全市场数据。
    """
    return f"""
SELECT
    q.TradingDate AS trade_date,
    c.ContractCode AS contract_code,
    c.TradingCode AS trading_code,
    c.ULAName AS underlying_name,
    c.StrikePrice AS strike_price,
    c.ContractType AS contract_type,
    q.ClosePrice AS close_price,
    q.SettlePrice AS settle_price,
    q.ImpliedVolatility AS implied_volatility,
    q.Volume AS volume,
    q.OpenInterest AS open_interest
FROM {T('Opt_DailyQuote')} q
JOIN {T('Opt_OptionContract')} c ON q.InnerCode = c.InnerCode
  WHERE EXTRACT(YEAR FROM q.TradingDate) = :year
ORDER BY q.TradingDate, c.ULAName, c.StrikePrice"""


def _sql_eq_opt_quote_1d():
    """ETF/股指期权日行情+合约信息 (Opt_DailyQuote JOIN Opt_OptionContract, 2015至今)。

    覆盖范围:
      - SSE ETF期权 (Exchange=83, ULAType=2): 上证50ETF/沪深300ETF/中证500ETF/科创50ETF
      - SZSE ETF期权 (Exchange=90, ULAType=2): 沪深300ETF/中证500ETF/创业板ETF/深证100ETF
      - CFFEX 股指期权 (Exchange=51, ULAType=4): IO(沪深300)/HO(上证50)/MO(中证1000)

    过滤: ULAType IN (2=ETF期权, 4=股指期权), IfReal=1 (排除测试合约)
    关联: SecuMain by ULAInnerCode 获取标的证券代码 (ETF期权/股指期权时有效)
    """
    return f"""
SELECT
    q.TradingDate                   AS trade_date,
    c.TradingCode                   AS trading_code,
    c.IfReal                        AS if_real,
    c.ContractCode                  AS contract_code,
    c.ContractAbbr                  AS contract_abbr,
    c.Exchange                      AS exchange_code,
    cst_exc.MS                      AS exchange_name,
    c.ULAType                       AS ula_type,
    cst_ula.MS                      AS ula_type_name,
    c.ContractType                  AS contract_type,
    cst_ct.MS                       AS contract_type_name,
    c.ExerciseStyle                 AS exercise_style,
    cst_es.MS                       AS exercise_style_name,
    c.StrikePrice                   AS strike_price,
    c.ListingDate                   AS listing_date,
    c.ExpirationDate                AS expiration_date,
    c.LastTradingDate               AS last_trading_date,
    c.DelistingDate                 AS delist_date,
    c.ContractState                 AS contract_state,
    c.ULAInnerCode                  AS ula_inner_code,
    c.ULAName                       AS ula_name,
    CASE
        WHEN c.ULAType IN (1, 2) THEN
            CASE sm.SecuMarket WHEN 83 THEN sm.SecuCode || '.SH'
                               WHEN 90 THEN sm.SecuCode || '.SZ'
                               ELSE sm.SecuCode END
        ELSE NULL
    END                             AS ula_code,
    q.PrevSettlePrice               AS prev_settle,
    q.OpenPrice                     AS open,
    q.HighPrice                     AS high,
    q.LowPrice                      AS low,
    q.ClosePrice                    AS close,
    q.SettlePrice                   AS settle,
    q.Volume                        AS volume,
    q.Turnover                      AS turnover,
    q.OpenInterest                  AS open_interest,
    q.OpenInterestChange            AS oi_change,
    q.ExerciseQuantity              AS exercise_quantity,
    q.ImpliedVolatility             AS implied_volatility
FROM {T('Opt_DailyQuote')} q
JOIN {T('Opt_OptionContract')} c ON q.InnerCode = c.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_exc ON cst_exc.DM = c.Exchange AND cst_exc.LB = 201
LEFT JOIN {T('CT_SystemConst')} cst_ula ON cst_ula.DM = c.ULAType AND cst_ula.LB = 1809
LEFT JOIN {T('CT_SystemConst')} cst_ct  ON cst_ct.DM  = c.ContractType AND cst_ct.LB = 1808
LEFT JOIN {T('CT_SystemConst')} cst_es  ON cst_es.DM  = c.ExerciseStyle AND cst_es.LB = 1320
LEFT JOIN {T('SecuMain')} sm ON sm.InnerCode = c.ULAInnerCode AND c.ULAType IN (1, 2, 4)
  WHERE EXTRACT(YEAR FROM q.TradingDate) = :year
ORDER BY q.TradingDate, c.Exchange, c.TradingCode"""


def _sql_eq_opt_greeks_1d():
    """ETF/股指期权每日希腊字母 (Opt_DailyGreeks JOIN Opt_OptionContract, 2015至今)。

    用途: 交易所发布的原生 Greeks (Delta/Gamma/Vega/Theta/Rho), 配合 cn_eq_opt_quote_1d 使用。
          避免策略端用 BSM 反算 Delta 的误差复合 (dim4 IV_skew_surface / Variance_asymmetry /
          IV_slope_delta 等依赖 Delta 的因子直接用原生 Delta 筛选更准确)。

    覆盖范围:
      - SSE ETF 期权 (ULAType=2): 50ETF / 300ETF / 500ETF / 科创板 ETF, 全 5 希腊字母
      - SZSE ETF 期权 (ULAType=2): 300ETF / 500ETF / 创业板 ETF / 深 100ETF, 全 5 希腊字母
      - CFFEX 股指期权 (ULAType=4): IO (沪深300) / HO (上证50) / MO (中证1000), 全 5 希腊字母
      - (不含商品期权 ULAType=3: 源表只有 Delta, 本数据集不搬商品以免混淆)

    过滤: ULAType IN (2, 4), IfReal = 1
    关联: InnerCode → Opt_OptionContract, 取合约静态信息 + 标的证券代码
    注意: 源表无 ImpliedVolatility 字段, IV 仍需本地 BSM 反算 (dim4_bsm.compute_iv_batch)
    """
    return f"""
SELECT
    g.TradingDate                   AS trade_date,
    g.InfoPubDate                   AS info_pub_date,
    c.IfReal                        AS if_real,
    g.ContractCode                  AS contract_code,
    g.TradingCode                   AS trading_code,
    g.ContractAbbr                  AS contract_abbr,
    c.ULAType                       AS ula_type,
    cst_ula.MS                      AS ula_type_name,
    c.ContractType                  AS contract_type,
    cst_ct.MS                       AS contract_type_name,
    c.ULAInnerCode                  AS ula_inner_code,
    c.ULAName                       AS ula_name,
    CASE
        WHEN c.ULAType IN (1, 2) THEN
            CASE sm.SecuMarket WHEN 83 THEN sm.SecuCode || '.SH'
                               WHEN 90 THEN sm.SecuCode || '.SZ'
                               ELSE sm.SecuCode END
        ELSE NULL
    END                             AS ula_code,
    c.StrikePrice                   AS strike_price,
    c.ExpirationDate                AS expiration_date,
    g.Delta                         AS delta,
    g.Gamma                         AS gamma,
    g.Vega                          AS vega,
    g.Theta                         AS theta,
    g.Rho                           AS rho
FROM {T('Opt_DailyGreeks')} g
JOIN {T('Opt_OptionContract')} c ON g.InnerCode = c.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_ula ON cst_ula.DM = c.ULAType AND cst_ula.LB = 1809
LEFT JOIN {T('CT_SystemConst')} cst_ct  ON cst_ct.DM  = c.ContractType AND cst_ct.LB = 1808
LEFT JOIN {T('SecuMain')} sm ON sm.InnerCode = c.ULAInnerCode AND c.ULAType IN (1, 2, 4)
  WHERE EXTRACT(YEAR FROM g.TradingDate) = :year
ORDER BY g.TradingDate, g.ContractCode"""


def _sql_eq_fut_quote_1d():
    """股指期货日行情 (Fut_TradingQuote JOIN Fut_ContractMain, CFFEX, 2010至今)。

    覆盖: CFFEX (ExchangeCode=20) 股指期货品种
      - IF (沪深300): OptionCode=3145, 2010-04-16 起
      - IH (上证50):  OptionCode=46,   2015-04-16 起
      - IC (中证500): OptionCode=4978, 2015-04-16 起
      - IM (中证1000):OptionCode=39144,2022-07-22 起

    含字段:
      - SeriesFlag: 1=当月/2=下月/3=隔季/4=下季
      - MainContractMark: 1=当日持仓量最大合约
      - BasisValue: 基差 = 期货收盘 - 现货收盘
      - BasisAnnualYield: 年化贴水率

    SPEC §2.3 用途: dim4 intercept_future / slope_future 因子
    """
    return f"""
SELECT
    q.TradingDay                    AS trade_date,
    q.ContractCode                  AS contract_code,
    q.ExchangeCode                  AS exchange_code,
    cst_exc.MS                      AS exchange_name,
    q.OptionCode                    AS underlying_inner_code,
    sm_ul.SecuCode                  AS underlying_code,
    sm_ul.SecuAbbr                  AS underlying_name,
    q.SeriesFlag                    AS series_flag,
    q.MainContractMark              AS main_contract_mark,
    cm.EffectiveDate                AS listing_date,
    cm.LastTradingDate              AS last_trading_date,
    cm.DeliveryDate                 AS delivery_date,
    q.PrevSettlePrice               AS prev_settle,
    q.PrevClosePrice                AS prev_close,
    q.OpenPrice                     AS open,
    q.HighPrice                     AS high,
    q.LowPrice                      AS low,
    q.ClosePrice                    AS close,
    q.SettlePrice                   AS settle,
    q.TurnoverVolume                AS volume,
    q.OpenInterest                  AS open_interest,
    q.ChangeOfOpenInterest          AS oi_change,
    q.TurnoverValue                 AS turnover,
    q.ChangeOfCTPS                  AS change_from_prev_settle,
    q.ChangePCTCTPS                 AS change_pct_from_prev_settle,
    q.BasisValue                    AS basis,
    q.BasisAnnualYield              AS basis_annual_yield
FROM {T('Fut_TradingQuote')} q
LEFT JOIN {T('Fut_ContractMain')} cm ON q.ContractInnerCode = cm.ContractInnerCode
LEFT JOIN {T('CT_SystemConst')} cst_exc ON cst_exc.DM = q.ExchangeCode AND cst_exc.LB = 1324
LEFT JOIN {T('SecuMain')} sm_ul ON sm_ul.InnerCode = q.OptionCode
  WHERE EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, q.ContractCode"""


def _sql_eq_fut_member_rank():
    """股指期货席位持仓排名 (Fut_MemberRankByContract, CFFEX, 2010至今)。

    覆盖: CFFEX (ExchangeCode=20), IF/IC/IH/IM 各合约
    指标: IndicatorCode=3 (持买仓量) / 4 (持卖仓量)
    范围: 前20名席位 (RankNumber <= 20)

    SPEC 用途: long_top20_sum / short_top20_sum / long_short_ratio
    聚合在 Python 层 (structurer.compute_long_short_agg) 完成。

    常量 (CT_SystemConst LB=1580):
      1=成交量统计, 3=持买仓量统计, 4=持卖仓量统计
    """
    return f"""
SELECT
    r.EndDate                       AS trade_date,
    r.ContractCode                  AS contract_code,
    r.ReportPeriod                  AS report_period,
    r.ExchangeCode                  AS exchange_code,
    cst_exc.MS                      AS exchange_name,
    r.IndicatorCode                 AS indicator_code,
    r.IndicatorName                 AS indicator_name,
    r.RankNumber                    AS rank,
    r.MemberAbbr                    AS member_name,
    r.MemberCode                    AS member_code,
    r.IndicatorVolume               AS volume,
    r.ChangeVolume                  AS volume_change
FROM {T('Fut_MemberRankByContract')} r
LEFT JOIN {T('CT_SystemConst')} cst_exc ON cst_exc.DM = r.ExchangeCode AND cst_exc.LB = 1324
  WHERE EXTRACT(YEAR FROM r.EndDate) = :year
ORDER BY r.EndDate, r.ContractCode, r.IndicatorCode, r.RankNumber"""


def _sql_stock_capflow_1d():
    """个股交易资金流向 (QT_TradingCapitalFlow, 分类 136, 2008-09-25至今)。

    覆盖: A 股全市场（沪深京主板/创业板/科创板/北交所）
    字段: 超大/大/中/小单买卖金额 + 买卖量（四档展宽，Oracle 条件聚合）
    按年分区。

    原表设计:
      每行 = (InnerCode, TradingDate, QuoteType, ValueRange)
      ValueRange: 1=[0,5w)小单  2=[5w,30w)中单  3=[30w,100w)大单  4=[100w,+∞)超大单
      QuoteType 固定=1 (Level1 行情)

    注意:
      - 仅含二级市场，不含大宗交易
      - 北交所 (SecuMarket=81) 2021-11-15 前无数据
      - 不含融资融券余额/港通持股 (与 Index_CapitalFlow 差异)

    SPEC 用途: multidim_timing §5 dim2 — 个股资金流 × 指数权重聚合
    """
    return f"""
SELECT
    sm.SecuCode        AS secu_code,
    sm.SecuAbbr        AS secu_abbr,
    sm.SecuMarket      AS secu_market,
    sm.SecuCategory    AS secu_category,
    cf.QuoteType       AS quote_type,
    CASE sm.SecuMarket
        WHEN 83 THEN 'SH'
        WHEN 90 THEN 'SZ'
        WHEN 81 THEN 'BJ'
        ELSE TO_CHAR(sm.SecuMarket)
    END                AS exchange,
    p.TradingDate      AS trading_day,
    p.BuyValue_1       AS buy_value_s,
    p.SellValue_1      AS sell_value_s,
    p.BuyVolume_1      AS buy_volume_s,
    p.SellVolume_1     AS sell_volume_s,
    p.BuyValue_2       AS buy_value_m,
    p.SellValue_2      AS sell_value_m,
    p.BuyVolume_2      AS buy_volume_m,
    p.SellVolume_2     AS sell_volume_m,
    p.BuyValue_3       AS buy_value_l,
    p.SellValue_3      AS sell_value_l,
    p.BuyVolume_3      AS buy_volume_l,
    p.SellVolume_3     AS sell_volume_l,
    p.BuyValue_4       AS buy_value_xl,
    p.SellValue_4      AS sell_value_xl,
    p.BuyVolume_4      AS buy_volume_xl,
    p.SellVolume_4     AS sell_volume_xl
FROM (
    SELECT
        cf.InnerCode,
        cf.TradingDate,
        SUM(CASE WHEN cf.ValueRange = 1 THEN cf.BuyValue  END) AS BuyValue_1,
        SUM(CASE WHEN cf.ValueRange = 1 THEN cf.SellValue END) AS SellValue_1,
        SUM(CASE WHEN cf.ValueRange = 1 THEN cf.BuyVolume END) AS BuyVolume_1,
        SUM(CASE WHEN cf.ValueRange = 1 THEN cf.SellVolume END) AS SellVolume_1,
        SUM(CASE WHEN cf.ValueRange = 2 THEN cf.BuyValue  END) AS BuyValue_2,
        SUM(CASE WHEN cf.ValueRange = 2 THEN cf.SellValue END) AS SellValue_2,
        SUM(CASE WHEN cf.ValueRange = 2 THEN cf.BuyVolume END) AS BuyVolume_2,
        SUM(CASE WHEN cf.ValueRange = 2 THEN cf.SellVolume END) AS SellVolume_2,
        SUM(CASE WHEN cf.ValueRange = 3 THEN cf.BuyValue  END) AS BuyValue_3,
        SUM(CASE WHEN cf.ValueRange = 3 THEN cf.SellValue END) AS SellValue_3,
        SUM(CASE WHEN cf.ValueRange = 3 THEN cf.BuyVolume END) AS BuyVolume_3,
        SUM(CASE WHEN cf.ValueRange = 3 THEN cf.SellVolume END) AS SellVolume_3,
        SUM(CASE WHEN cf.ValueRange = 4 THEN cf.BuyValue  END) AS BuyValue_4,
        SUM(CASE WHEN cf.ValueRange = 4 THEN cf.SellValue END) AS SellValue_4,
        SUM(CASE WHEN cf.ValueRange = 4 THEN cf.BuyVolume END) AS BuyVolume_4,
        SUM(CASE WHEN cf.ValueRange = 4 THEN cf.SellVolume END) AS SellVolume_4
    FROM {T('QT_TradingCapitalFlow')} cf
    WHERE EXTRACT(YEAR FROM cf.TradingDate) = :year
    GROUP BY cf.InnerCode, cf.TradingDate
) p
LEFT JOIN {T('SecuMain')} sm ON p.InnerCode = sm.InnerCode

ORDER BY p.TradingDate, sm.SecuCode"""


def _sql_idx_capflow():
    """指数资金流动 (Index_CapitalFlow, 分类 238, 2010至今)。

    覆盖: 中证全指(000985) / 沪深300(000300) / 中证500(000905) / 中证1000(000852) / 科创50(000688)
    字段: 超大/大/中/小单买卖金额 + 融资融券余额 + 港通持股变动
    按年分区。

    注意:
      - 仅含沪深二级市场，不含北交所和大宗交易
      - HK_* 港通字段: 2014-11-17 沪港通开通前为空
      - 000688 科创50资金流: 2019-07-22 科创板开板后有数据, 之前空值

    SPEC 用途: multidim_timing §5 指数资金流 (dim2)
    """
    return f"""
SELECT
    sm.SecuCode         AS index_code,
    sm.SecuAbbr         AS index_name,
    sm.SecuMarket       AS secu_market,
    sm.SecuCategory     AS secu_category,
    cf.TradingDay       AS trading_day,
    cf.BuyValue_XL      AS buy_value_xl,
    cf.SellValue_XL     AS sell_value_xl,
    cf.BuyValue_L       AS buy_value_l,
    cf.SellValue_L      AS sell_value_l,
    cf.BuyValue_M       AS buy_value_m,
    cf.SellValue_M      AS sell_value_m,
    cf.BuyValue_S       AS buy_value_s,
    cf.SellValue_S      AS sell_value_s,
    cf.BuyValue         AS buy_value_total,
    cf.SellValue        AS sell_value_total,
    cf.NetBuyValue      AS net_buy_value,
    cf.NetBuyVolume     AS net_buy_volume,
    cf.FinanceValue     AS finance_value,
    cf.FinanceBuyValue  AS finance_buy_value,
    cf.FinanceRefundValue AS finance_refund_value,
    cf.SecurityValue    AS security_value,
    cf.HK_Holdratio     AS hk_holdratio,
    cf.HK_StockChangeRD AS hk_stock_change_rd,
    cf.HK_MVChangeRD    AS hk_mv_change_rd
FROM {T('Index_CapitalFlow')} cf
LEFT JOIN {T('SecuMain')} sm ON cf.IndexCode = sm.InnerCode
  WHERE EXTRACT(YEAR FROM cf.TradingDay) = :year
ORDER BY cf.TradingDay, sm.SecuCode"""


def _sql_margin_stat_1d():
    """融资融券市场日度汇总 (MT_TradingStat, tid=946, 2010-03-31至今).

    聚源原始数据按 SecuMarket 分 18/83/90 三所 (北/沪/深), 每日每所一行. 本 SQL 按日对
    SecuMarket 求和, 产出**全市场日度** 一行, 字段含:
      - finance_value 融资余额(元)
      - finance_buy_value 融资买入额(元) ← 原文 S_MARGIN_PURCHWITHBORROWMONEY 等价
      - finance_refund_value 融资偿还额(元)
      - security_volume 融券余量(股)
      - security_value 融券余额(元)
      - security_sell_volume 融券卖出量(股)
      - trading_value 融资融券余额(元) = finance_value + security_value
      - negotiable_mv A股流通市值(万元) (按日只取最大值, 近似)
      - turnover_value A股成交金额(万元) (按日只取最大值, 近似)

    SPEC 用途: multidim_timing §2.3.2.2 S_MARGIN_PURCHWITHBORROWMONEY (dim2 融资)
    数据范围: 2010-03-31 起 (融资融券开通日), 之前 NaN, 策略信号不产生
    """
    return f"""
SELECT
    s.TradingDay                   AS trading_day,
    s.SecuMarket                   AS secu_market,
    SUM(s.FinanceValue)            AS finance_value,
    SUM(s.FinanceBuyValue)         AS finance_buy_value,
    SUM(s.FinanceRefundValue)      AS finance_refund_value,
    SUM(s.SecurityVolume)          AS security_volume,
    SUM(s.SecurityValue)           AS security_value,
    SUM(s.SecuritySellVolume)      AS security_sell_volume,
    SUM(s.TradingValue)            AS trading_value,
    MAX(s.NegotiableMV)            AS negotiable_mv,
    MAX(s.TurnoverValue)           AS turnover_value
FROM {T('MT_TradingStat')} s
WHERE EXTRACT(YEAR FROM s.TradingDay) = :year
GROUP BY s.TradingDay
ORDER BY s.TradingDay"""


def _sql_toplist_1d():
    """龙虎榜营业部明细 (LC_7PercentChange, 分类 136, 1997至今).
    已合并科创板增量字段 (LC_STIBOpTradInfo LEFT JOIN): abnormal_type_des/abnormal_value/net_buy_sum/total_buy_sum/total_sale_sum.
    非科创板记录这些字段为 NULL."""
    return f"""
SELECT
    sm.SecuCode                 AS secu_code,
    sm.SecuAbbr                 AS secu_abbr,
    sm.SecuMarket               AS secu_market,
    sm.SecuCategory             AS secu_category,
    CASE sm.SecuMarket
        WHEN 83 THEN 'SH'
        WHEN 90 THEN 'SZ'
        WHEN 81 THEN 'BJ'
        ELSE 'OTHER'
    END                         AS exchange,
    t.TradingDay                AS trading_day,
    t.SerialNum                 AS serial_num,
    t.AbnormalType              AS abnormal_type,
    t.TradingStartDate          AS trading_start_date,
    t.SalesDepartmentName       AS sales_dept_name,
    t.BOCode                    AS bo_code,
    t.SecuCoBelongedCode        AS broker_code,
    t.SecuCoBelonged            AS broker_name,
    t.BuySum                    AS buy_sum,
    t.SaleSum                   AS sale_sum,
    t.AccuBuySum                AS accu_buy_sum,
    t.AccuSaleSum               AS accu_sale_sum,
    t.TurnoverValue             AS turnover_value,
    t.TurnoverVolume            AS turnover_volume,
    t.TurnoverProp              AS turnover_prop,
    t.TotalBuySaleSum           AS total_buy_sale_sum,
    t.ChangePCT                 AS change_pct,
    t.ChangePCTOffset           AS change_pct_offset,
    t.FluctuatingAmptitude      AS fluctuating_amplitude,
    t.TurnoverRate              AS turnover_rate,
    t.BuyingRatio               AS buying_ratio,
    t.SellingRatio              AS selling_ratio,
    t.StatType                  AS stat_type,
    cst_stat.MS                 AS stat_type_name,
    t.InvestorType              AS investor_type,
    cst_inv.MS                  AS investor_type_name,
    stib.AbnormalTypeDes        AS abnormal_type_des,
    stib.AbnormalValue          AS abnormal_value,
    stib.NetBuySum              AS net_buy_sum,
    stib.TotalBuySum            AS total_buy_sum,
    stib.TotalSaleSum           AS total_sale_sum
FROM {T('LC_7PercentChange')} t
LEFT JOIN {T('SecuMain')} sm ON t.InnerCode = sm.InnerCode
LEFT JOIN {T('LC_STIBOpTradInfo')} stib
    ON stib.InnerCode = t.InnerCode
    AND stib.TradingDay = t.TradingDay
    AND stib.AbnormalType = t.AbnormalType
LEFT JOIN {T('CT_SystemConst')} cst_stat
    ON cst_stat.DM = t.StatType AND cst_stat.LB = 1363
LEFT JOIN {T('CT_SystemConst')} cst_inv
    ON cst_inv.DM = t.InvestorType AND cst_inv.LB = 2127
WHERE EXTRACT(YEAR FROM t.TradingDay) = :year
ORDER BY t.TradingDay, sm.SecuCode, t.StatType, t.SerialNum"""


def _sql_stib_toplist_1d():
    """科创板交易所日公开信息 (LC_STIBOpTradInfo + LC_STIBOpTradInfoAtta, 2019至今)。

    覆盖: 仅科创板 688xxx (SecuMarket=83, SecuCategory=1)
    字段: 主表异动信息 (成交量/净买入/异动类型文本) + 附表营业部明细 (买卖金额/席位)
    按年分区, chunksize=200000 (数据量远小于主板)

    注意:
      - AbnormalType: CT_SystemConst LB=1099 (DM 216-229)，与主板 LC_7PercentChange 不同 LB
      - AbnormalTypeDes: 科创板主表直接含中文描述，主板无此字段（节省 CT_SystemConst JOIN）
      - LEFT JOIN 附表: 主表有记录但附表无营业部时保留行 (serial_number=NULL 为整体汇总)
      - ReportArea: LB=1363 (10=买卖金额 11=买入金额 13=卖出金额)，与主板 StatType 同常量体系
      - 附表无 InvestorType 字段 (科创板附表结构差异，主板有)
      - 数据起始: 2019-07-22 (科创板开板日)

    SPEC 用途: multidim_timing §5 龙虎榜信号 (dim3) — 科创板补充管线
    """
    return f"""
SELECT
    sm.SecuCode                     AS secu_code,
    sm.SecuAbbr                     AS secu_abbr,
    'SH'                            AS exchange,
    i.TradingDay                    AS trading_day,
    i.TradingStartDate              AS trading_start_date,
    i.AbnormalType                  AS abnormal_type,
    i.AbnormalTypeDes               AS abnormal_type_des,
    i.AbnormalValue                 AS abnormal_value,
    i.NetBuySum                     AS net_buy_sum,
    i.TotalBuySum                   AS total_buy_sum,
    i.TotalSaleSum                  AS total_sale_sum,
    i.TurnoverVolume                AS turnover_volume,
    i.TurnoverValue                 AS turnover_value,
    a.SerialNumber                  AS serial_number,
    a.SalesDepartmentName           AS sales_dept_name,
    a.BOCode                        AS bo_code,
    a.SecuCoBelongedCode            AS broker_code,
    a.SecuCoBelonged                AS broker_name,
    a.BuySum                        AS buy_sum,
    a.SaleSum                       AS sale_sum,
    a.ReportArea                    AS report_area,
    cst_ra.MS                       AS report_area_name
FROM {T('LC_STIBOpTradInfo')} i
LEFT JOIN {T('SecuMain')} sm
    ON i.InnerCode = sm.InnerCode
LEFT JOIN {T('LC_STIBOpTradInfoAtta')} a
    ON a.RID = i.ID
LEFT JOIN {T('CT_SystemConst')} cst_ra
    ON cst_ra.DM = a.ReportArea AND cst_ra.LB = 1363
WHERE sm.SecuCode LIKE '688%'
  AND EXTRACT(YEAR FROM i.TradingDay) = :year
ORDER BY i.TradingDay, sm.SecuCode, a.ReportArea, a.SerialNumber"""


def _sql_blocktrade_1d():
    """大宗交易成交明细 (LC_BlockTrading, 分类 136, 2002至今)。

    覆盖: A股全市场 (沪深京)，逐笔明细
    字段: 成交价/量/额 + 折价率 + 买卖方营业部
    按年分区

    注意:
      - TradingType: 1=协议交易 2=盘后定价交易 (LB=2258)
      - IfExclusiveTrading: 1=是 2=否
      - 折价率计算: PreCloseDiscountRate = [1-(成交价/前收盘)]*100
      - 北交所算法不同: TurnoverValueRatio = 当笔/当日总成交额（含大宗）

    SPEC 用途: multidim_timing §5 大宗交易信号 (dim3)
    """
    return f"""
SELECT
    sm.SecuCode                 AS secu_code,
    sm.SecuAbbr                 AS secu_abbr,
    sm.SecuMarket               AS secu_market,
    sm.SecuCategory             AS secu_category,
    CASE sm.SecuMarket
        WHEN 83 THEN 'SH'
        WHEN 90 THEN 'SZ'
        WHEN 81 THEN 'BJ'
        ELSE 'OTHER'
    END                         AS exchange,
    t.TradingDay                AS trading_day,
    t.SerialNumber              AS serial_number,
    t.TradingType               AS trading_type,
    cst_type.MS                 AS trading_type_name,
    t.TurnoverPrice             AS turnover_price,
    t.TurnoverValue             AS turnover_value,
    t.TurnoverVolume            AS turnover_volume,
    t.PreCloseDiscountRate      AS pre_close_discount_rate,
    t.CloseDiscountRate         AS close_discount_rate,
    t.TurnoverValueRatio        AS turnover_value_ratio,
    t.BuySalesDepartment        AS buy_sales_dept,
    t.BuyBOCode                 AS buy_bo_code,
    t.SellSalesDepartment       AS sell_sales_dept,
    t.SalesBOCode               AS sell_bo_code,
    t.IfExclusiveTrading        AS if_exclusive_trading
FROM {T('LC_BlockTrading')} t
LEFT JOIN {T('SecuMain')} sm ON t.InnerCode = sm.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst_type
    ON cst_type.DM = t.TradingType AND cst_type.LB = 2258
WHERE EXTRACT(YEAR FROM t.TradingDay) = :year
ORDER BY t.TradingDay, sm.SecuCode, t.SerialNumber"""


def _sql_fut_wr_stat():
    """期货仓单统计_按品种 (Fut_WRStatByOption, 22列, 2005至今)。
    直接查询，无需 JOIN SecuMain（品种表走 CT_Product 编码体系）。
    解码 ExchangeCode (LB=1324) 和 ReportPeriod (LB=1074)。
    """
    return f"""
SELECT
    t.VarietyInnerCode,
    t.EndDate,
    t.ExchangeCode,
    cst_ex.MS AS exchange_name,
    t.ReportPeriod,
    cst_rp.MS AS report_period_name,
    t.OptionCode,
    t.OptionName,
    t.UnitCode,
    t.UnitName,
    t.WRQPrior,
    t.WRQIncrease,
    t.WRQWriteOff,
    t.WRQCurrent,
    t.WRQPrediction,
    t.StockPrior,
    t.StockCurrent,
    t.AvailableStockPrior,
    t.AvailableStockCurrent
FROM {T('Fut_WRStatByOption')} t
LEFT JOIN {T('CT_SystemConst')} cst_ex ON cst_ex.DM = t.ExchangeCode AND cst_ex.LB = 1324
LEFT JOIN {T('CT_SystemConst')} cst_rp ON cst_rp.DM = t.ReportPeriod AND cst_rp.LB = 1074
ORDER BY t.OptionCode, t.EndDate"""


def _sql_fund_nav():
    """基金净值 (MF_NetValue LEFT JOIN MF_AdjustingFactor, 1998至今)。
    日频大表，按年导出。LEFT JOIN 复权因子，除息日有值，其余为 NULL。
    """
    return f"""
SELECT
    sm.SecuCode AS FundCode, sm.SecuAbbr AS FundAbbr,
    sm.SecuMarket AS secu_market, sm.SecuCategory AS secu_category,
    nv.EndDate,
    nv.UnitNV, nv.AccumulatedUnitNV, nv.NV,
    nv.DailyProfit, nv.LatestWeeklyYield,
    nv.NVDailyGrowthRate, nv.NVWeeklyGrowthRate, nv.DiscountRatio,
    adj.GrowthRateFactor, adj.ReinvestRateFactor
FROM {T('MF_NetValue')} nv
LEFT JOIN {T('SecuMain')} sm ON nv.InnerCode = sm.InnerCode
LEFT JOIN {T('MF_AdjustingFactor')} adj
    ON nv.InnerCode = adj.InnerCode AND nv.EndDate = adj.ExDiviDate
WHERE EXTRACT(YEAR FROM nv.EndDate) = :year
ORDER BY sm.SecuCode, nv.EndDate"""


def _sql_fund_share():
    """基金份额变动 (MF_SharesChange, 1998至今)。
    季/半年/年频，快照型导出。含期初期末份额、申购赎回、变化率。
    """
    return f"""
SELECT
    sm.SecuCode AS FundCode, sm.SecuAbbr AS FundAbbr,
    sm.SecuMarket AS secu_market, sm.SecuCategory AS secu_category,
    sc.StatPeriod, sc.StartDate, sc.EndDate,
    sc.StartShares, sc.ApplyingShares, sc.RedeemShares,
    sc.SplitShares, sc.EndShares,
    sc.SharesChange, sc.RateOfSharesChange,
    sc.FloatShares, sc.DividendReinvestment,
    sc.ShgiftIn, sc.ShiftOut, sc.IfCombine
FROM {T('MF_SharesChange')} sc
LEFT JOIN {T('SecuMain')} sm ON sc.InnerCode = sm.InnerCode

ORDER BY sm.SecuCode, sc.EndDate"""


def _sql_fund_manager():
    """基金经理变更 (MF_FundManagerNew, 1998至今)。
    快照型。历任基金经理/助理任职记录，含任职天数和期间净值增长率。
    """
    return f"""
SELECT
    sm.SecuCode AS FundCode, sm.SecuAbbr AS FundAbbr,
    sm.SecuMarket AS secu_market, sm.SecuCategory AS secu_category,
    fm.PersonalCode, fm.Name,
    fm.PostName, fm.Incumbent,
    fm.AccessionDate, fm.DimissionDate,
    fm.SerialNumber, fm.ManagementTime, fm.Performance,
    fm.Notes
FROM {T('MF_FundManagerNew')} fm
LEFT JOIN {T('SecuMain')} sm ON fm.InnerCode = sm.InnerCode

ORDER BY sm.SecuCode, fm.AccessionDate, fm.PersonalCode"""


def _sql_fund_asset_allocation():
    """基金资产配置 (MF_AssetAllocation, 季度)。
    各类资产(股票/债券/现金等)占基金总资产和净值的比例。
    """
    return f"""
SELECT
    sm.SecuCode AS FundCode, sm.SecuAbbr AS FundAbbr,
    sm.SecuMarket AS secu_market, sm.SecuCategory AS secu_category,
    aa.ReportDate,
    aa.AssetTypeCode, aa.AssetType,
    aa.MarketValue,
    aa.RatioInTotalAsset,
    aa.RatioInNV
FROM {T('MF_AssetAllocation')} aa
LEFT JOIN {T('SecuMain')} sm ON aa.InnerCode = sm.InnerCode

ORDER BY sm.SecuCode, aa.ReportDate, aa.AssetTypeCode"""


def _sql_fund_dividend():
    """基金分红明细 (MF_Dividend, 1998至今)。
    每次分红事件一行，含权益登记日、除息日（场内/场外）、每份派现金额（税前/税后）。
    过滤 IfDistributed=1（实际分红），排除未分红公告行。
    """
    return f"""
SELECT
    sm.SecuCode       AS FundCode,
    sm.SecuAbbr       AS FundAbbr,
    sm.SecuMarket     AS secu_market,
    sm.SecuCategory   AS secu_category,
    div.InfoPublDate,
    div.DividendImplementDate,
    div.ProfitDistDate,
    div.ReDate                 AS ExRegisterDate,
    div.ExRightDate            AS ExDivDate,
    div.ExRightDateEX          AS ExDivDateOnMarket,
    div.ExRightDateCurbEX      AS ExDivDateOffMarket,
    div.ExecuteDate            AS PayDate,
    div.ExecuteDateEX          AS PayDateOnMarket,
    div.ExecuteDateCurbEX      AS PayDateOffMarket,
    div.UnitProfit,
    div.UnitRetainedProfit,
    div.DividendRatioBeforeTax,
    div.ActualRatioAfterTax,
    div.Dividendsum,
    div.IfDistributed,
    div.EventProcedureCode,
    div.EventProcedure,
    div.SchemeModification,
    div.UnitProfitYTD,
    div.DividendSumYTD,
    div.DividendTimesYTD,
    div.DiviSumSinceInception,
    div.DiviTimesSinceIncepion
FROM {T('MF_Dividend')} div
LEFT JOIN {T('SecuMain')} sm ON div.InnerCode = sm.InnerCode
ORDER BY sm.SecuCode, div.ExRightDate"""


def _sql_gdp():
    """国内生产总值 (ED_GrossDomesticProduct, 季/年更新)。
    含现价/不变价 GDP 总值及分产业数据、同比增速。
    """
    return f"""
SELECT EndDate, InfoPublDate, AdjustMark, ReportPeriod, ReportArea, Province,
    GDP, GDPGrowthYOY,
    PrimaryIndustryGDP, GYOYofPrimaryIndustryGDP,
    SecondIndustryGDP, GYOYofSecondIndustryGDP,
    IndustryGDP,
    ThirdIndustryGDP, GYOYofTertiaryGDP,
    GDPPerCapita
FROM {T('ED_GrossDomesticProduct')}

ORDER BY EndDate, ReportPeriod"""


def _sql_industrial_prod():
    """工业生产 (ED_IndustryProduction, 月/年更新)。
    含工业增加值及增速（规模以上）、轻/重工业分项、产品产销率。
    """
    return f"""
SELECT EndDate, InfoPublDate, AdjustMark, ReportArea, ReportPeriod, Province,
    StatStandard,
    IndustrialValueAdded, GrowthIValueAdded,
    LIValueAdded, GrowthLIValueAdded,
    HIValueAdded, GrowthHIValueAdded,
    StateOwnedControlledCom, GrowthSOwnedControlledCom,
    ProductionSalesRatio
FROM {T('ED_IndustryProduction')}

ORDER BY EndDate, ReportPeriod"""


def _sql_macro_key_series():
    """关键宏观指标时序 (C_ED_MacroIndicatorData + C_ED_IndicatorMain)。
    从新版宏观库提取策略所需的核心宏观指标，历史更完整。

    指标列表:
      110002855  CPI(上年同月=100):月             1987~
      110000002  GDP(不变价):累计同比:季           1953~
      110000261  规模以上工业增加值(1-2月填充):当期同比:月  1990~
      110000262  规模以上工业增加值:累计同比:月      1990~
      110000239  规模以上工业增加值:实际累计同比:月    1998~
    """
    return f"""
SELECT
    d.IndicatorCode AS indicator_code,
    m.IndicatorName AS indicator_name,
    d.EndDate       AS end_date,
    d.InfoPublDate  AS pub_date,
    d.DataValue     AS data_value,
    d.PowerNumber   AS power_number
FROM {T('C_ED_MacroIndicatorData')} d
JOIN {T('C_ED_IndicatorMain')} m ON d.IndicatorCode = m.IndicatorCode
WHERE d.IndicatorCode IN (
    110002855,   -- CPI(上年同月=100):月
    110000002,   -- GDP(不变价):累计同比:季
    110000261,   -- 规模以上工业增加值(1-2月累计填充):当期同比:月
    110000262,   -- 规模以上工业增加值:累计同比:月
    110000239    -- 规模以上工业增加值:实际累计同比:月
)
ORDER BY d.IndicatorCode, d.EndDate"""


def _sql_usd_index():
    """美元指数收盘价 (C_ED_MacroIndicatorData + C_ED_IndicatorMain)。
    全球宏观策略所需的美元指数日频数据。

    指标列表:
      190901135  美元指数收盘价:日      1979-12-26~  单位:点
    """
    return f"""
SELECT
    d.IndicatorCode AS indicator_code,
    m.IndicatorName AS indicator_name,
    d.EndDate       AS end_date,
    d.InfoPublDate  AS pub_date,
    d.DataValue     AS data_value,
    d.PowerNumber   AS power_number
FROM {T('C_ED_MacroIndicatorData')} d
JOIN {T('C_ED_IndicatorMain')} m ON d.IndicatorCode = m.IndicatorCode
WHERE d.IndicatorCode IN (
    190901135    -- 美元指数收盘价:日
)
ORDER BY d.EndDate"""


def _sql_macro_social_financing():
    """社会融资规模存量 (C_ED_MacroIndicatorData + C_ED_IndicatorMain)。
    style_rotation_sc 策略所需的社融指标。

    指标列表:
      150006346  社会融资规模存量:月                2002~
      150006690  社会融资规模存量:政府债券:月         2017~
      150006354  社会融资规模存量:同比:月            2003~
    """
    return f"""
SELECT
    d.IndicatorCode AS indicator_code,
    m.IndicatorName AS indicator_name,
    d.EndDate       AS end_date,
    d.InfoPublDate  AS pub_date,
    d.DataValue     AS data_value,
    d.PowerNumber   AS power_number
FROM {T('C_ED_MacroIndicatorData')} d
JOIN {T('C_ED_IndicatorMain')} m ON d.IndicatorCode = m.IndicatorCode
WHERE d.IndicatorCode IN (
    150006346,   -- 社会融资规模存量:月
    150006690,   -- 社会融资规模存量:政府债券:月
    150006354    -- 社会融资规模存量:同比:月
)
ORDER BY d.IndicatorCode, d.EndDate"""


def _sql_bond_index_basic():
    """债券指数概况 (Bond_IndexBasicInfo)。
    全量导出含指数名称、代码、发布机构等，用于查找 InnerCode。
    """
    return f"""
SELECT
    bi.IndexCode AS inner_code,
    bi.SecuCode AS secu_code,
    bi.SecuAbbr AS secu_abbr,
    bi.ChiName AS chi_name,
    bi.IndexType AS index_type,
    bi.SecuMarket AS secu_market,
    bi.PubOrgName AS pub_org,
    bi.CreatIndexOrgName AS create_org,
    bi.PubDate AS pub_date,
    bi.BaseDate AS base_date,
    bi.BasePoint AS base_point,
    bi.ComponentSum AS component_sum,
    bi.EndDate AS end_date
FROM {T('Bond_IndexBasicInfo')} bi
ORDER BY bi.IndexCode"""


def _sql_bond_index_quote():
    """债券指数行情 (Bond_BondIndexQuote, 1960至今, 日更新)。
    按年分区导出。InnerCode 关联 Bond_IndexBasicInfo 获取指数名称。
    """
    return f"""
SELECT
    bi.SecuCode AS secu_code,
    bi.SecuAbbr AS secu_abbr,
    bi.ChiName AS chi_name,
    q.TradingDay AS trading_day,
    q.PrevClosePrice AS prev_close,
    q.OpenPrice AS open_price,
    q.HighPrice AS high_price,
    q.LowPrice AS low_price,
    q.ClosePrice AS close_price,
    q.TurnoverVolume AS turnover_volume,
    q.TurnoverValue AS turnover_value,
    q.ChangePCT AS change_pct
FROM {T('Bond_BondIndexQuote')} q
JOIN {T('Bond_IndexBasicInfo')} bi ON q.InnerCode = bi.IndexCode
WHERE EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, bi.SecuCode"""


def _sql_ccdc_bond_index():
    """中债CCDC债券指数行情 (Bond_ChinaBondIndexQuote)。
    Bond_BondIndexQuote 不含 CCDC 指数，CCDC 数据在此表中。

    覆盖范围 (2026-04-22 multi_asset_allocator 扩展): CBA 全系列
    - CBA001xx 中债-新综合 (各久期: 全期/1年以下/1-3/3-5/5-7/7-10/10年以上)
    - CBA002xx 中债-银行间债券
    - CBA003xx 中债-总指数
    - CBA004xx 中债-固定利率
    - CBA005xx 中债-浮动利率
    - CBA006xx 中债-国债总指数 (含原 4 个: 00601/00602/00621/00661)
    - CBA007xx 中债-中短期 / CBA008xx 中债-长期 / CBA009xx 中债-银行间债券总
    - 其余子系列 CBA01-CBA38 (按久期/信用细分)
    一次到位避免反复搬运; basicinfo 已 HIT 4443 条 CBA, 不再单独拉。
    """
    return f"""
SELECT
    bi.SecuCode AS secu_code,
    bi.ChiName AS chi_name,
    q.TradingDay AS trading_day,
    q.ClosePrice AS close_price,
    q.PrevClosePrice AS prev_close,
    q.ChangePCT AS change_pct,
    q.NetPriceIndex AS net_price_index,
    q.PreNetPriceIndex AS pre_net_price_index,
    q.NetPriceIndexChangePCT AS net_price_change_pct,
    q.DirtyPriceIndex AS dirty_price_index,
    q.IndexClosePrice AS index_close_price,
    q.IndexPrevClosePrice AS index_prev_close,
    q.IndexChangePCT AS index_change_pct,
    q.YTM,
    q.Duration1 AS duration,
    q.TotalMarketValue AS total_mv
FROM {T('Bond_ChinaBondIndexQuote')} q
JOIN {T('Bond_IndexBasicInfo')} bi ON q.InnerCode = bi.IndexCode
  WHERE EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, bi.SecuCode"""


def _sql_stock_quote_1d():
    """个股日行情 (QT_DailyQuote, 1990至今, 日更新)。
    纯 OHLCV + 成交笔数。复权因子由 stock_adj_factor 独立导出,
    导入后通过 merge_adj_factor.py 合并。
    """
    return f"""
SELECT
    sm.SecuCode AS secu_code,
    sm.SecuAbbr AS secu_abbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    q.TradingDay AS trading_day,
    q.PrevClosePrice AS prev_close,
    q.OpenPrice AS open_price,
    q.HighPrice AS high_price,
    q.LowPrice AS low_price,
    q.ClosePrice AS close_price,
    q.TurnoverVolume AS turnover_volume,
    q.TurnoverValue AS turnover_value,
    q.TurnoverDeals AS turnover_deals
FROM {T('QT_DailyQuote')} q
LEFT JOIN {T('SecuMain')} sm ON q.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, sm.SecuCode"""


def _sql_price_limit():
    """股票涨跌停价 (QT_PriceLimit, 1990至今, 日更新)。
    含涨停价(PriceCeiling)和跌停价(PriceFloor)，盘前提供。
    """
    return f"""
SELECT
    sm.SecuCode AS secu_code,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    p.TradingDay AS trading_day,
    p.PrevClosePrice AS prev_close,
    p.PriceCeiling AS up_limit,
    p.PriceFloor AS down_limit
FROM {T('QT_PriceLimit')} p
LEFT JOIN {T('SecuMain')} sm ON p.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM p.TradingDay) = :year
ORDER BY p.TradingDay, sm.SecuCode"""


def _sql_stock_adj_factor():
    """股票复权因子快照 (QT_StockAdjustFactor, 1991至今)。
    每条记录为一次除权除息事件的累积比例复权因子。
    导入后由 merge_adj_factor.py 与日行情合并 (merge_asof forward-fill)。
    """
    return f"""
SELECT
    sm.SecuCode AS secu_code,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.ExDiviDate AS ex_divi_date,
    t.AdjustingFactor AS adj_factor
FROM {T('QT_StockAdjustFactor')} t
LEFT JOIN {T('SecuMain')} sm ON t.InnerCode = sm.InnerCode

ORDER BY sm.SecuCode, t.ExDiviDate"""


def _sql_index_quote():
    """通用指数行情 (QT_IndexQuote, 1990至今, 日更新)。
    含股票指数、债券指数等。按年分区导出。
    """
    return f"""
SELECT
    sm.SecuCode AS secu_code,
    sm.SecuAbbr AS secu_abbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    q.TradingDay AS trading_day,
    q.PrevClosePrice AS prev_close,
    q.OpenPrice AS open_price,
    q.HighPrice AS high_price,
    q.LowPrice AS low_price,
    q.ClosePrice AS close_price,
    q.TurnoverVolume AS turnover_volume,
    q.TurnoverValue AS turnover_value,
    q.ChangePCT AS change_pct
FROM {T('QT_IndexQuote')} q
LEFT JOIN {T('SecuMain')} sm ON q.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, sm.SecuCode"""


def _sql_index_valuation():
    """指数估值指标 (LC_IndexDerivative, 2000至今, 日更新)。
    含 PE/PB/PS/PCF 多口径 + 4 种股息率 + 风险溢价 + PEG。
    IndexCode < 7 位关联 SecuMain (A股/境内指数)。
    """
    return f"""
SELECT
    sm.SecuCode          AS secu_code,
    sm.SecuAbbr          AS secu_abbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    d.TradingDay         AS trading_day,
    d.TotalMV            AS total_mv,
    d.NegotiableMV       AS negotiable_mv,
    d.FreeFloatMV        AS free_float_mv,
    d.PE_TTM             AS pe_ttm,
    d.PE_LYR             AS pe_lyr,
    d.PB_LF              AS pb_lf,
    d.PB_MRQ             AS pb_mrq,
    d.PCF_LYR            AS pcf_lyr,
    d.PCF_TTM            AS pcf_ttm,
    d.PS_LYR             AS ps_lyr,
    d.PS_TTM             AS ps_ttm,
    d.DividendRatio      AS dividend_ratio,
    d.DividendRatioLYR   AS dividend_ratio_lyr,
    d.DividendRatioLYR2  AS dividend_ratio_lyr2,
    d.DividendRatio2     AS dividend_ratio2,
    d.PE_TTM_ExNeg       AS pe_ttm_ex_neg,
    d.PE_LYR_ExNeg       AS pe_lyr_ex_neg,
    d.PB_LF_ExNeg        AS pb_lf_ex_neg,
    d.PB_MRQ_ExNeg       AS pb_mrq_ex_neg,
    d.PCF_LYR_ExNeg      AS pcf_lyr_ex_neg,
    d.PCF_TTM_ExNeg      AS pcf_ttm_ex_neg,
    d.RiskPremium        AS risk_premium,
    d.RiskPremium_DivLYR AS risk_premium_div_lyr,
    d.RiskPremium_Div    AS risk_premium_div,
    d.RiskPremium1       AS risk_premium_ratio,
    d.RiskPremium_DivLYR1 AS risk_premium_div_lyr_ratio,
    d.RiskPremium_Div1   AS risk_premium_div_ratio,
    d.PEG                AS peg,
    d.LossNC             AS loss_nc,
    d.IndexNC            AS index_nc
FROM {T('LC_IndexDerivative')} d
LEFT JOIN {T('SecuMain')} sm ON d.IndexCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM d.TradingDay) = :year
ORDER BY d.TradingDay, sm.SecuCode"""


def _sql_lc_buyback():
    """股份回购方案表 (LC_Buyback, 计划级主键 ID, 1994至今, 含科创板).

    关联键: CompanyCode (非 InnerCode) — 一司多证券 (A/B 股) 时取 A 股代码行,
    ShareType 字段保留回购标的类别 (5-流通A股 6-B股等, LB=1040)。
    结构化字段: BuybackPurpose (LB=2560: 1/2/3/5-激励类 9-业绩补偿 6-市值管理),
    EventProcedure (LB=1059: 1022-实施完成), WriteOffPublDate (注销公告书发布日),
    ChangeRegDate (工商变更登记日)。
    """
    # ★ b.* 全列导出: 落地库 schema 与线上字典有版本差 (实测缺 FundsSourceCode),
    #   显式列清单会 ORA-00904; 全列免疫差异, 事件表量小 (~3万行) 含 clob 可承受。
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    b.*
FROM {T('LC_Buyback')} b
LEFT JOIN {T('SecuMain')} sm ON b.CompanyCode = sm.CompanyCode

ORDER BY b.FirstPublDate, sm.SecuCode"""


def _sql_lc_buyback_attach():
    """股份回购进度明细表 (LC_BuybackAttach, 逐次回购进度, BuybackID 关联主表).

    本次/累计回购数量、资金、价格区间 — 米筐无此能力, 可重建实施进度时间线。
    """
    # ★ a.* 全列导出 (同 lc_buyback: 免疫落地库 schema 版本差)
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    a.*
FROM {T('LC_BuybackAttach')} a
JOIN {T('LC_Buyback')} b ON a.BuybackID = b.ID
LEFT JOIN {T('SecuMain')} sm ON b.CompanyCode = sm.CompanyCode

ORDER BY a.InfoPublDate, sm.SecuCode"""


def _sql_dividend():
    """公司分红（含送股/转增/派现/面值拆分, LC_Dividend, 1990至今）。"""
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    d.EndDate,
    d.EventProcedure, d.IfDividend, d.SchemeType,
    d.LatestInfoPublDate, d.DiviIntentPublDate,
    d.AdvanceDate, d.SMDeciPublDate, d.DividendImplementDate,
    d.BonusShareRatio, d.TranAddShareRaio,
    d.CashDiviRMB, d.ActualCashDiviRMB,
    d.RightRegDate, d.ExDiviDate, d.ExDiviRefPrice,
    d.BonusShareArrivalDate, d.BonusShareListDate,
    d.ToAccountDate, d.FinalTradingDay,
    d.DiviBase, d.DividendBaseDate, d.SharesAfterDivi,
    d.DiviObject, d.DiviObjectNew,
    d.TotalCashDiviComRMB, d.CashDiviAShare,
    d.BonusSHRatioAdjusted, d.TranAddRatioAdjusted, d.CashDiviRMBAdjusted,
    d.IFSchemeChange, d.ChangeType,
    d.Notes, d.SchemeStatement
FROM {T('LC_Dividend')} d
LEFT JOIN {T('SecuMain')} sm ON d.InnerCode = sm.InnerCode

ORDER BY sm.SecuCode, d.EndDate"""


def _sql_cm_fut_variety():
    """商品期货品种规格 (Fut_FuturesContract, 国内五大交易所, snapshot)。

    交易所: SHFE(10) INE(11) DCE(13) CZCE(15) GFEX(17), 商品期货 ContractType=1
    """
    return f"""
SELECT
    fc.ContractInnerCode   AS variety_inner_code,
    fc.ContractName        AS variety_name,
    fc.TradingCode         AS trading_code,
    fc.Exchange            AS exchange_code,
    cst_exc.MS             AS exchange_name,
    fc.ContractType        AS contract_type,
    cst_type.MS            AS contract_type_name,
    p.ProductCode          AS product_code,
    p.ProductName          AS product_name,
    fc.ContractMulti       AS contract_multi,
    fc.PriceUnit           AS price_unit,
    fc.LittlestChangeUnit  AS min_change_unit,
    fc.ChangePCTLim        AS daily_limit,
    fc.ContractMonth       AS contract_month,
    fc.NightTradingTime    AS night_trading_time,
    fc.LastTradingDate     AS last_trading_date_rule,
    fc.DeliveryDate        AS delivery_date_rule,
    fc.MaintainRatio       AS margin_ratio,
    fc.ContractState       AS contract_state
FROM {T('Fut_FuturesContract')} fc
JOIN {T('CT_SystemConst')} cst_exc
    ON fc.Exchange = cst_exc.DM AND cst_exc.LB = 1324
JOIN {T('CT_SystemConst')} cst_type
    ON fc.ContractType = cst_type.DM AND cst_type.LB = 1461
LEFT JOIN {T('CT_Product')} p
    ON fc.ContractOption = p.ProductCode AND p.ProductCategory = 326
ORDER BY fc.Exchange, fc.TradingCode"""


def _sql_cm_fut_contract():
    """商品期货合约基本信息 (Fut_ContractMain, 国内五大交易所, 真实合约, snapshot)。

    IfReal=1: 排除主力/连续虚拟合约，只保留实际上市合约
    """
    return f"""
SELECT
    cm.ContractInnerCode   AS contract_inner_code,
    cm.IfReal              AS if_real,
    cm.ContractCode        AS contract_code,
    cm.ContractAbbr        AS contract_abbr,
    cm.ExchangeCode        AS exchange_code,
    exc.MS                 AS exchange_name,
    cm.OptionCode          AS product_code,
    p.ProductName          AS product_name,
    ffc.TradingCode        AS trading_code,
    cm.ContractType        AS contract_type,
    cst_type.MS            AS contract_type_name,
    cm.DeliveryYear        AS delivery_year,
    cm.DeliveryMonth       AS delivery_month,
    cm.EffectiveDate       AS effective_date,
    cm.LastTradingDate     AS last_trading_date,
    cm.DeliveryDate        AS delivery_date,
    cm.LastDeliveryDate    AS last_delivery_date,
    cm.ContractState       AS contract_state,
    cm.CMValue             AS contract_multiplier,
    cm.ContractMultiplier  AS contract_multiplier_desc,
    cm.PriceUnit           AS price_unit,
    cm.LittlestChangeUnit  AS min_change_unit,
    cm.InitialMarginRatio  AS initial_margin_ratio,
    cm.MinMarginRatio      AS min_margin_ratio
FROM {T('Fut_ContractMain')} cm
JOIN {T('CT_SystemConst')} exc
    ON cm.ExchangeCode = exc.DM AND exc.LB = 1324
JOIN {T('CT_SystemConst')} cst_type
    ON cm.ContractType = cst_type.DM AND cst_type.LB = 1461
LEFT JOIN {T('CT_Product')} p
    ON cm.OptionCode = p.ProductCode AND p.ProductCategory = 326
LEFT JOIN {T('Fut_FuturesContract')} ffc
    ON cm.VarietyInnerCode = ffc.ContractInnerCode
ORDER BY cm.ExchangeCode, cm.ContractCode"""


def _sql_cm_fut_quote_1d():
    """商品期货全合约日行情 (Fut_DailyQuote, 国内五大交易所, 1992至今, by_year)。

    覆盖 SHFE/INE/DCE/CZCE/GFEX 所有商品期货合约，含主力/连续/普通合约。
    MainContractMark=1 表示当日持仓量最大合约（已保留字段供过滤）。

    注意: Fut_DailyQuote.ContractName 存品种名（如"螺纹钢"），实际合约代码
          来自 Fut_ContractMain.ContractCode（如"RB2501"），通过 InnerCode 关联。
    """
    return f"""
SELECT
    q.EndDate              AS trade_date,
    cm.ContractCode        AS contract_code,
    q.ReportPeriod         AS report_period,
    q.AdjustMark           AS adjust_mark,
    q.ContractName         AS variety_name,
    q.InnerCode            AS contract_inner_code,
    q.Exchange             AS exchange_code,
    exc.MS                 AS exchange_name,
    q.OptionCode           AS product_code,
    p.ProductName          AS product_name,
    q.MainContractMark     AS main_contract_mark,
    q.ContinuumMark        AS continuum_mark,
    q.PrevSettlePrice      AS prev_settle,
    q.OpenPrice            AS open,
    q.HighPrice            AS high,
    q.LowPrice             AS low,
    q.ClosePrice           AS close,
    q.SettlePrice          AS settle,
    q.Volume               AS volume,
    q.OpenInterest         AS open_interest,
    q.OpenInterestChange   AS oi_change,
    q.Turnover             AS turnover
FROM {T('Fut_DailyQuote')} q
LEFT JOIN {T('Fut_ContractMain')} cm ON q.InnerCode = cm.ContractInnerCode
LEFT JOIN {T('CT_SystemConst')} exc ON q.Exchange = exc.DM AND exc.LB = 1324
LEFT JOIN {T('CT_Product')} p ON q.OptionCode = p.ProductCode AND p.ProductCategory = 326
  WHERE EXTRACT(YEAR FROM q.EndDate) = :year
ORDER BY q.EndDate, q.Exchange, q.ContractName"""


# ── 港股 ──────────────────────────────────────────────────────────────────────
def _sql_hk_stock_basic():
    """港股基本信息 (HK_SecuMain + HK_StockArchives, 含公司概况)。"""
    return f"""
SELECT sm.InnerCode, sm.SecuCode, sm.SecuAbbr,
    sm.ChiName, sm.EngName,
    sm.SecuCategory,
    cst_cat.MS AS secu_category_name,
    sm.ListedDate, sm.ListedState,
    cst_st.MS AS listed_state_name,
    sm.ListedSector, sm.CompanyCode, sm.ISIN,
    sa.EstablishmentDate,
    sa.CompanyType, sa.CompanyTypeDesc,
    sa.Business, sa.Chairman, sa.CompanySecretary,
    sa.AuditInstitution, sa.RegCapital, sa.RegCapitalCurrency,
    sa.RegisteredOffice, sa.GeneralOffice,
    sa.Tel, sa.Website
FROM {T('HK_SecuMain')} sm
LEFT JOIN {T('HK_StockArchives')} sa ON sm.CompanyCode = sa.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst_cat ON cst_cat.DM = sm.SecuCategory AND cst_cat.LB = 1177
LEFT JOIN {T('CT_SystemConst')} cst_st ON cst_st.DM = sm.ListedState AND cst_st.LB = 1176
ORDER BY sm.SecuCode"""


def _sql_hk_stock_quote_1d():
    """港股日行情 (QT_HKDailyQuote, OHLCV, 1980至今)。"""
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr,
    q.TradingDay, q.PrevClosePrice, q.OpenPrice, q.HighPrice,
    q.LowPrice, q.ClosePrice,
    q.TurnoverVolume, q.TurnoverValue,
    q.Change, q.ChangePCT
FROM {T('QT_HKDailyQuote')} q
LEFT JOIN {T('HK_SecuMain')} sm ON q.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, sm.SecuCode"""


def _sql_hk_adj_factor():
    """港股复权因子 (HK_AdjustingFactor, 1999至今)。"""
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr,
    af.ExDate, af.RatioAdjustingFactor
FROM {T('HK_AdjustingFactor')} af
LEFT JOIN {T('HK_SecuMain')} sm ON af.InnerCode = sm.InnerCode
ORDER BY sm.SecuCode, af.ExDate"""


def _sql_hk_valuation_1d():
    """港股行情指标 (QT_HKDailyQuoteIndex, PE/PB/PS/市值, 2000至今)。"""
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr,
    t.TradingDay, t.ClosePrice,
    t.HKStkShares, t.HKStkMV, t.NegotiableMV,
    t.TurnoverRate,
    t.PERatio, t.FPE, t.PETTM,
    t.PS, t.PSTTM,
    t.PB,
    t.PCF, t.PCFTTM,
    t.DividendRatioFY, t.DividendRatioRW,
    t.Yvolatility
FROM {T('QT_HKDailyQuoteIndex')} t
LEFT JOIN {T('HK_SecuMain')} sm ON t.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM t.TradingDay) = :year
ORDER BY t.TradingDay, sm.SecuCode"""


def _sql_hk_fin_index():
    """港股财务指标 (HK_FinancialIndex, 51字段, 1998至今)。
    仅取未调整版本 (IfAdjusted=2)。
    """
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr, t.*
FROM {T('HK_FinancialIndex')} t
LEFT JOIN {T('HK_SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate"""


def _sql_hk_fininfo_vertical(table_name: str) -> str:
    """港股财务报表竖表 (HK_BalanceSheet / HK_IncomeStatement / HK_CashFlowStatement)。
    每行一个会计科目。仅取合并报表 (IfMerged=1) + 未调整 (IfAdjusted=2)。
    """
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr, t.*
FROM {T(table_name)} t
LEFT JOIN {T('HK_SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.ProjectName"""


def _sql_hk_fininfo_simplified(table_name: str) -> str:
    """港股财务简表 (HK_BalanceSheetGEST / HK_IncomeStatementGEST / HK_CashFlowStatementST)。
    跨会计准则统一、币种转换后的横表。
    """
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr, t.*
FROM {T(table_name)} t
LEFT JOIN {T('HK_SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate"""


def _sql_hk_index_basic():
    """港股指数基本信息 (SecuMain + HK_SecuMain 全量指数, LEFT JOIN LC_IndexBasicInfo, snapshot)。

    - LC_IndexBasicInfo 实测仅含 A 股 sh/sz 指数 (SecuMarket=83/90), 不含港股 (SecuMarket=3 行 0)
    - 港股指数元数据从两个主表 UNION ALL:
        SecuMain (国证港股通系列等, InnerCode<=1000000, SecuCategory=4, SecuMarket=3)
        HK_SecuMain (恒生系列等, InnerCode>1000000, SecuCategory=4)
    - 注意: SecuMain.SecuCode varchar2(30) vs HK_SecuMain.SecuCode varchar2(10), 须 CAST 对齐
            SecuMain.SecuAbbr varchar2(100) vs HK_SecuMain.SecuAbbr varchar2(20), 同样 CAST
    - 两表共有的字段才能放进 UNION ALL: InnerCode/CompanyCode/SecuCode/ChiName/ChiNameAbbr/EngName/EngNameAbbr/
        SecuAbbr/ChiSpelling/SecuMarket/SecuCategory/ListedDate/ListedSector/ListedState/ISIN/XGRQ/JSID
    - LC_IndexBasicInfo.IndexRemark 是 CLOB, 用 SUBSTR / DBMS_LOB.SUBSTR 截断为 VARCHAR 避免序列化报错
    """
    return f"""
SELECT
    sm_all.SecuCode                              AS secu_code,
    sm_all.SecuAbbr                              AS secu_abbr,
    sm_all.SecuMarket                            AS secu_market,
    sm_all.InnerCode                             AS inner_code,
    sm_all.ChiName                               AS chi_name,
    sm_all.EngName                               AS eng_name,
    sm_all.ListedDate                            AS listed_date,
    sm_all.ListedSector                          AS listed_sector,
    sm_all.ListedState                           AS listed_state,
    sm_all.SrcMain                               AS src_main,
    'HK'                                         AS exchange,
    ib.IndexCode                                 AS index_code_in_lib,
    ib.IndexType                                 AS index_type,
    ib.ComponentType                             AS component_type,
    ib.IndustryStandard                          AS industry_standard,
    ib.IndustryType                              AS industry_type,
    ib.PubOrgCode                                AS pub_org_code,
    ib.PubOrgName                                AS pub_org_name,
    ib.CreatIndexOrgCode                         AS creat_index_org_code,
    ib.CreatIndexOrgName                         AS creat_index_org_name,
    ib.PubDate                                   AS pub_date,
    ib.BaseDate                                  AS base_date,
    ib.BasePoint                                 AS base_point,
    ib.WAMethod                                  AS wa_method,
    ib.ComponentSum                              AS component_sum,
    ib.ComponentAdPeriod                         AS component_ad_period,
    DBMS_LOB.SUBSTR(ib.IndexRemark, 2000, 1)     AS index_remark,
    ib.EndDate                                   AS end_date,
    ib.IndexPriceType                            AS index_price_type,
    ib.IndexDesignType                           AS index_design_type,
    ib.RelaMainIndexCode                         AS rela_main_index_code,
    ib.SecuMarket                                AS index_secu_market,
    ib.CurrencyCode                              AS currency_code,
    ib.IndexAbstract                             AS index_abstract,
    ib.RelaMainCode                              AS rela_main_code,
    ib.PubIndexType                              AS pub_index_type,
    ib.IndexSeries                               AS index_series,
    cst1.MS                                      AS index_type_name,
    cst2.MS                                      AS wa_method_name,
    cst3.MS                                      AS component_type_name
FROM (
    SELECT InnerCode,
           CAST(SecuCode AS VARCHAR2(30))  AS SecuCode,
           CAST(SecuAbbr AS VARCHAR2(100)) AS SecuAbbr,
           SecuMarket,
           CAST(ChiName  AS VARCHAR2(200)) AS ChiName,
           CAST(EngName  AS VARCHAR2(200)) AS EngName,
           ListedDate, ListedSector, ListedState,
           'SecuMain' AS SrcMain
    FROM {T('SecuMain')} WHERE SecuCategory = 4 AND SecuMarket = 3
    UNION ALL
    SELECT InnerCode,
           CAST(SecuCode AS VARCHAR2(30))  AS SecuCode,
           CAST(SecuAbbr AS VARCHAR2(100)) AS SecuAbbr,
           SecuMarket,
           CAST(ChiName  AS VARCHAR2(200)) AS ChiName,
           CAST(EngName  AS VARCHAR2(200)) AS EngName,
           ListedDate, ListedSector, ListedState,
           'HK_SecuMain' AS SrcMain
    FROM {T('HK_SecuMain')} WHERE SecuCategory = 4
) sm_all
LEFT JOIN {T('LC_IndexBasicInfo')} ib       ON ib.IndexCode = sm_all.InnerCode
LEFT JOIN {T('CT_SystemConst')} cst1        ON cst1.DM = ib.IndexType     AND cst1.LB = 1266
LEFT JOIN {T('CT_SystemConst')} cst2        ON cst2.DM = ib.WAMethod      AND cst2.LB = 1265
LEFT JOIN {T('CT_SystemConst')} cst3        ON cst3.DM = ib.ComponentType AND cst3.LB = 1008
ORDER BY sm_all.SecuCode"""


def _sql_hk_index_quote_1d():
    """港股+境外指数日行情 (QT_OSIndexQuote, 1896至今, 日更, 按年分区)。

    - QT_OSIndexQuote = "境外指数行情(含香港)" 专表, 不在 QT_IndexQuote
    - 含恒生系列 / 国证港股通系列 / S&P / MSCI / 海外交易所等指数行情
    - IndexCode 关联: <=7位数 → SecuMain (国证港股通系列等); >7位数 → HK_SecuMain (恒生系列)
      用 COALESCE 合并两个主表, 输出统一 secu_code
    - 全量保留 (含非港股的境外指数行情) — 后续在使用时按 secu_market 字段筛选, 不在 SQL 强限
    - 与 cn_eq_index_quote 行情字段对齐, 多 RevealIndices/RevealInstiCode/TransCurrency 三个境外特有字段
    """
    return f"""
SELECT
    COALESCE(hk.SecuCode, sm.SecuCode)           AS secu_code,
    COALESCE(hk.SecuAbbr, sm.SecuAbbr)           AS secu_abbr,
    COALESCE(hk.SecuMarket, sm.SecuMarket)       AS secu_market,
    CASE COALESCE(hk.SecuMarket, sm.SecuMarket)
        WHEN 3 THEN 'HK' ELSE 'OS' END           AS exchange,
    q.TradingDay                                 AS trading_day,
    q.PrevClosePrice                             AS prev_close,
    q.OpenPrice                                  AS open_price,
    q.HighPrice                                  AS high_price,
    q.LowPrice                                   AS low_price,
    q.ClosePrice                                 AS close_price,
    q.TurnoverVolume                             AS turnover_volume,
    q.TurnoverValue                              AS turnover_value,
    q.ChangeOF                                   AS change_of,
    q.ChangePCT                                  AS change_pct,
    q.RevealIndices                              AS reveal_indices,
    q.RevealInstiCode                            AS reveal_insti_code,
    q.TransCurrency                              AS trans_currency
FROM {T('QT_OSIndexQuote')} q
LEFT JOIN {T('SecuMain')}    sm ON q.IndexCode = sm.InnerCode AND sm.SecuCategory = 4
LEFT JOIN {T('HK_SecuMain')} hk ON q.IndexCode = hk.InnerCode AND hk.SecuCategory = 4
WHERE COALESCE(hk.InnerCode, sm.InnerCode) IS NOT NULL
  AND EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, COALESCE(hk.SecuCode, sm.SecuCode)"""


def _sql_hk_stock_dividend():
    """港股分红方案明细 (HK_Dividend, 1999至今, 日更, snapshot)。

    - 仅取 Process=3131 (方案实施) 且 IfDividend=1 (确实分红); 排除预案/未实施/取消
    - **关键字段**: CashDividendPSHKD (普通现金, 港币/股) + SpecialDividendPSHKD (特别股息, 港币/股)
      → 用于识别 "伪高股息" (特别股息一次性派发拉高 LTM 股息率)
    - 时点字段: InitialInfoPublDate (首次公告日, PIT) + ExDate (除净日)
    - 分配类型 AssReportType: 1=中期 / 2=年度 / 3-6=季度 / 7=第二次中期 / 8=特别 (后者对应一次性派发)
    - 主键: (InnerCode, EndDate, AssReportType, DividendPeriod) — 同一财年可能有多次分配
    """
    return f"""
SELECT
    sm.SecuCode                      AS SecuCode,
    sm.SecuAbbr                      AS SecuAbbr,
    sm.CompanyCode                   AS CompanyCode,
    d.InnerCode                      AS InnerCode,
    d.InitialInfoPublDate            AS InitialInfoPublDate,
    d.Process                        AS Process,
    d.EndDate                        AS EndDate,
    d.AssReportType                  AS AssReportType,
    d.DividendPeriod                 AS DividendPeriod,
    d.FiscalYear                     AS FiscalYear,
    d.IfDividend                     AS IfDividend,
    d.DividendType                   AS DividendType,
    d.DividendUnit                   AS DividendUnit,
    d.CashDividendPS                 AS CashDividendPS,
    d.SpecialDividendPS              AS SpecialDividendPS,
    d.CashDividendPSHKD              AS CashDividendPSHKD,
    d.SpecialDividendPSHKD           AS SpecialDividendPSHKD,
    d.TotalCashDividend              AS TotalCashDividend,
    d.TotCashDivUnit                 AS TotCashDivUnit,
    d.DividendBaseShares             AS DividendBaseShares,
    d.LastTradeDay                   AS LastTradeDay,
    d.ExDate                         AS ExDate,
    d.RecordDate                     AS RecordDate,
    d.DividendPayableDate            AS DividendPayableDate,
    d.ShareDividendRateX             AS ShareDividendRateX,
    d.ShareDividendRateY             AS ShareDividendRateY,
    d.TransferRatX                   AS TransferRatX,
    d.TransferRatY                   AS TransferRatY,
    d.ScripDividendIssuePrice        AS ScripDividendIssuePrice,
    d.PhysicalRefInnerCode           AS PhysicalRefInnerCode,
    DBMS_LOB.SUBSTR(d.Statement, 2000, 1) AS Statement,
    d.InsertTime                     AS InsertTime
FROM {T('HK_Dividend')} d
LEFT JOIN {T('HK_SecuMain')} sm ON d.InnerCode = sm.InnerCode
ORDER BY sm.SecuCode, d.EndDate, d.AssReportType, d.DividendPeriod"""


def _sql_hk_industry():
    """港股行业分类 (HK_ExgIndustry, Standard=100 恒生分类)。

    - 用 HK_ExgIndustry 取个股的行业历史归属 (含 ExcuteDate / CancelDate 时点字段)
    - JOIN HK_IndustryCategory 解码 IndustryNum → 中文行业名 + 父类行业 + 行业级别
    - JOIN HK_SecuMain 解 CompanyCode → SecuCode (与其它港股表对齐)
    - 仅保留 Standard=100 (恒生行业分类)
    - 时间过滤: CancelDate IS NULL OR CancelDate >= 2016-01-01 (覆盖回测期)
    - 同公司同 IndustryNum 的多次 ExcuteDate 都保留, 下游用 merge_asof 时点对齐
    - 同时输出一级和细分级别的行业, 主线策略需要时按 Classification=1 (一级) 过滤
    """
    return f"""
SELECT
    sm.SecuCode                              AS SecuCode,
    sm.SecuAbbr                              AS SecuAbbr,
    ei.CompanyCode                           AS CompanyCode,
    ei.Standard                              AS Standard,
    ei.IndustryNum                           AS IndustryNum,
    ic.IndustryName                          AS IndustryName,
    ic.IndustryNameAbbr                      AS IndustryNameAbbr,
    ic.IndustryCode                          AS IndustryCode,
    ic.FatherIndustryCode                    AS FatherIndustryCode,
    ic.Classification                        AS Classification,
    ei.ExcuteDate                            AS ExcuteDate,
    ei.CancelDate                            AS CancelDate,
    ei.IfExecuted                            AS IfExecuted,
    ei.XGRQ                                  AS UpdateTime
FROM {T('HK_ExgIndustry')} ei
LEFT JOIN {T('HK_SecuMain')} sm
    ON ei.CompanyCode = sm.CompanyCode
LEFT JOIN {T('HK_IndustryCategory')} ic
    ON ei.Standard = ic.Standard AND ei.IndustryNum = ic.IndustryNum
ORDER BY sm.SecuCode, ei.ExcuteDate, ic.Classification, ei.IndustryNum"""


def _sql_hk_index_members():
    """港股指数成分进出 (HK_IndexComponent, 1964-07-31至今)。

    - IndexInnerCode 可能落在 SecuMain 或 HK_SecuMain, 用 LEFT JOIN + COALESCE 合并
    - SecuInnerCode 按值域关联主表: <=1000000 → SecuMain (A股), >1000000且<=2000000 → HK_SecuMain (港股)
      绝大多数港股指数成分为港股, 少量跨市场成分 (如恒生综指纳入中概/A股通) 通过 SecuMain 分支覆盖
    - 产出格式与 cn_eq_index_members 对齐: IndexCode/StockCode/InDate/OutDate/Flag
    """
    return f"""
SELECT
    COALESCE(idx_hk.SecuCode, idx_cn.SecuCode)    AS IndexCode,
    COALESCE(idx_hk.SecuAbbr, idx_cn.SecuAbbr)    AS IndexAbbr,
    COALESCE(stk_hk.SecuCode, stk_cn.SecuCode)    AS StockCode,
    COALESCE(stk_hk.SecuAbbr, stk_cn.SecuAbbr)    AS StockAbbr,
    CASE
        WHEN stk_hk.InnerCode IS NOT NULL THEN 'HK'
        WHEN stk_cn.SecuMarket = 83 THEN 'SH'
        WHEN stk_cn.SecuMarket = 90 THEN 'SZ'
        ELSE 'OTHER'
    END                                           AS StockExchange,
    ic.InDate, ic.OutDate, ic.Flag
FROM {T('HK_IndexComponent')} ic
LEFT JOIN {T('HK_SecuMain')} idx_hk ON ic.IndexInnerCode = idx_hk.InnerCode
LEFT JOIN {T('SecuMain')}    idx_cn ON ic.IndexInnerCode = idx_cn.InnerCode
LEFT JOIN {T('HK_SecuMain')} stk_hk ON ic.SecuInnerCode = stk_hk.InnerCode
LEFT JOIN {T('SecuMain')}    stk_cn ON ic.SecuInnerCode = stk_cn.InnerCode
WHERE COALESCE(idx_hk.InnerCode, idx_cn.InnerCode) IS NOT NULL
  AND COALESCE(stk_hk.InnerCode, stk_cn.InnerCode) IS NOT NULL
ORDER BY IndexCode, ic.InDate, StockCode"""


def _sql_bond_convert_basic():
    """可转债基本信息 (Bond_ConBDBasicInfo + Bond_Code, 全量快照, 1991至今)。

    - Bond_ConBDBasicInfo.InnerCode 关联 Bond_Code.InnerCode 获取债券交易代码/简称
    - Bond_Code 筛选 SecuMarket IN (83, 90): 交易所市场 (上交所/深交所) 可转债
    - Bond_ConBDBasicInfo 中的 SecuCode/SecuAbbr 是**对应基础股票**的代码，非转债本身
    - 核心字段: bond_code + bond_abbr (可转债) + stock_code + stock_abbr (正股)
      + start_date (起息日) + end_date (到期日) + early_maturity_date (实际到期日)
      + conv_term_start_date + conv_term_end_date (转股期) + latest_conv_price
    - LatestStatus: 1=发行中, 2=存续中, 3=已到期, 4=发行失败
    - MaturityMode: 1=转股, 2=赎回, 3=到期, 4=回售
    - 数据范围: 1991-08-11 至今 (含历史已到期转债)
    """
    return f"""
SELECT
    bc.SecuCode                  AS bond_code,
    bc.SecuAbbr                  AS bond_abbr,
    bc.SecuMarket                AS secu_market,
    CASE bc.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(bc.SecuMarket) END AS exchange,
    bc.SecuMarket AS secu_market,
    bc.SecuCategory AS secu_category,
    bc.ListedDate                AS bond_listed_date,
    bc.DelistDate                AS bond_delist_date,
    cb.InnerCode                 AS inner_code,
    cb.StockInnerCode            AS stock_inner_code,
    cb.SecuCode                  AS stock_code,
    cb.SecuAbbr                  AS stock_abbr,
    cb.CompanyCode               AS company_code,
    cb.Issuer                    AS issuer,
    cb.LatestStatus              AS latest_status,
    cb.BondForm                  AS bond_form,
    cb.InitialInfoPublDate       AS initial_info_publ_date,
    cb.StartDate                 AS start_date,
    cb.EndDate                   AS end_date,
    cb.EarlyMaturityDate         AS early_maturity_date,
    cb.Maturity                  AS maturity_years,
    cb.ActualIssueSize           AS actual_issue_size,
    cb.ParValue                  AS par_value,
    cb.IssueVolume               AS issue_volume,
    cb.CouponRate                AS coupon_rate,
    cb.LatestCouponRate          AS latest_coupon_rate,
    cb.InitialConvPrice          AS initial_conv_price,
    cb.LatestConvPrice           AS latest_conv_price,
    cb.ConvTermStartDate         AS conv_term_start_date,
    cb.ConvTermEndDate           AS conv_term_end_date,
    cb.LastConvDate              AS last_conv_date,
    cb.StopConvDate              AS stop_conv_date,
    cb.ListedDate                AS listed_date,
    cb.TradeEndDate              AS trade_end_date,
    cb.LastTradingDate           AS last_trading_date,
    cb.DelistDate                AS delist_date,
    cb.MaturityMode              AS maturity_mode,
    cb.CreditRating              AS credit_rating,
    cb.CallPriceEnd              AS call_price_end,
    cb.CallProtection            AS call_protection_years,
    cb.InsertTime                AS insert_time,
    cb.UpdateTime                AS update_time
FROM {T('Bond_ConBDBasicInfo')} cb
LEFT JOIN {T('Bond_Code')} bc
    ON cb.InnerCode = bc.InnerCode
ORDER BY bc.SecuCode"""


def _sql_bond_exchange_quote_1d():
    """交易所债券日度行情 (Bond_ExchangeQuote, tid=781, 全市场全历史, 1996至今)。

    覆盖范围:
      - 所有在上交所/深交所上市的债券 (国债/金融债/企业债/公司债/地方政府债/政金债等)
      - **不含可转债和回购** (可转债在 Bond_ConBDExchangeQuote 独立表)
      - SecuMarket=83 上交所, 90 深交所
      - 数据范围: 1996年至今, 日更新

    JOIN 说明:
      - Bond_ExchangeQuote.InnerCode → Bond_Code.InnerCode 获取债券交易代码/简称
      - Bond_Code.SecuMarket 用于区分交易所归属

    关键字段:
      - bond_code/bond_abbr: 债券交易代码和简称 (如"019790"/"22国债10")
      - exchange: SH/SZ
      - trading_day: 交易日
      - close_net_price: 净价收盘价 (元, 面值100)
      - close_dirty_price: 全价收盘价 (元)
      - accrued_interest: 应计利息
      - ytm_cl: 收盘价到期收益率 (%)
      - turnover_volume: 成交量 (百元面值)
      - turnover_value: 成交金额 (元)

    注意:
      - 2002-03-25 前国债全价报价, 之后净价报价; 企业债 2008-10-13 后净价报价
      - ytm_cl 等旧版废弃字段仍有数据, 保留向后兼容

    数据量估算: ~400K债券品种(含历史到期) × 30年 × 246交易日 → 存续均值约1K只
      实际约 800-1500万行 / 1-2GB zstd
    """
    return f"""
SELECT
    bc.SecuCode                  AS bond_code,
    bc.SecuAbbr                  AS bond_abbr,
    bc.SecuMarket                AS secu_market,
    CASE bc.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(bc.SecuMarket) END AS exchange,
    bc.SecuMarket AS secu_market,
    bc.SecuCategory AS secu_category,
    q.TradingDay                 AS trading_day,
    q.AccruedInterest            AS accrued_interest,
    q.CloseNetPrice              AS close_net_price,
    q.PrevCloseNetPrice          AS prev_close_net_price,
    q.OpenNetPrice               AS open_net_price,
    q.HighNetPrice               AS high_net_price,
    q.LowNetPrice                AS low_net_price,
    q.AvgNetPrice                AS avg_net_price,
    q.ChangePCT                  AS change_pct,
    q.CloseDirtyPrice            AS close_dirty_price,
    q.PrevCloseDirtyPrice        AS prev_close_dirty_price,
    q.OpenDirtyPrice             AS open_dirty_price,
    q.HighDirtyPrice             AS high_dirty_price,
    q.LowDirtyPrice              AS low_dirty_price,
    q.TurnoverRate               AS turnover_rate,
    q.TurnoverVolume             AS turnover_volume,
    q.TurnoverValue              AS turnover_value,
    q.TurnoverDeals              AS turnover_deals,
    q.YTM_CL                     AS ytm_cl
FROM {T('Bond_ExchangeQuote')} q
LEFT JOIN {T('Bond_Code')} bc
    ON q.InnerCode = bc.InnerCode
WHERE EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, bc.SecuCode"""


def _sql_bond_convert_quote_1d():
    """可转债日度行情 (Bond_ConBDExchangeQuote, tid=762, 全市场全历史, 1993至今)。

    覆盖范围:
      - 沪深交易所全部可转债 (含可交债、三板退债)
      - SecuMarket=83 上交所, 90 深交所
      - 数据范围: 1993-02-10 至今, 日更新

    JOIN 说明:
      - Bond_ConBDExchangeQuote.InnerCode → Bond_Code.InnerCode 获取转债交易代码/简称

    关键字段:
      - bond_code/bond_abbr: 转债交易代码和简称 (如"113050"/"南航转债")
      - exchange: SH/SZ
      - trading_day: 交易日
      - close_price: 收盘价 (全价, 元, 面值100)
      - change_pct: 涨跌幅 (%)
      - turnover_volume: 成交量 (张; 1手=10张)
      - new_conv_price: 最新转股价 (元)
      - stock_price: 正股最新价格
      - cb_convert_value: 转债转换价值 = 正股价 × (100/转股价)
      - convert_premium_rate: 转股溢价率 (%)

    BondNature: 1=常规债券, 2=分离交易可转债, 3=本息分离交易债券, 4=可交换公司债

    数据量估算: ~6K只 (历史发行总量) × 2-5年存续期 × 246交易日
      实际约 200-400万行 / 200-400MB zstd
    """
    return f"""
SELECT
    bc.SecuCode                  AS bond_code,
    bc.SecuAbbr                  AS bond_abbr,
    bc.SecuMarket                AS secu_market,
    CASE bc.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(bc.SecuMarket) END AS exchange,
    bc.SecuMarket AS secu_market,
    bc.SecuCategory AS secu_category,
    q.TradingDay                 AS trading_day,
    q.BondNature                 AS bond_nature,
    q.PrevClosePrice             AS prev_close_price,
    q.OpenPrice                  AS open_price,
    q.HighPrice                  AS high_price,
    q.LowPrice                   AS low_price,
    q.ClosePrice                 AS close_price,
    q.ChangePCT                  AS change_pct,
    q.TurnoverRate               AS turnover_rate,
    q.TurnoverVolume             AS turnover_volume,
    q.TurnoverValue              AS turnover_value,
    q.TurnoverDeals              AS turnover_deals,
    q.NewConvetPrice             AS new_conv_price,
    q.StockPrice                 AS stock_price,
    q.CBConvertValue             AS cb_convert_value,
    q.ConvertPremiumRate         AS convert_premium_rate,
    q.AccruedInterest            AS accrued_interest,
    q.YrMat                      AS yr_mat
FROM {T('Bond_ConBDExchangeQuote')} q
LEFT JOIN {T('Bond_Code')} bc
    ON q.InnerCode = bc.InnerCode
WHERE EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, bc.SecuCode"""


def _sql_bond_ib_deriv_1d():
    """银行间债券日度衍生行情 (Bond_Deriv, tid=2436, 银行间市场, 1990至今)。

    覆盖范围:
      - 银行间债券市场 (SecuMarket=89): 国债/政金债(国开/农发/进出口)/地方债/
        信用债(短融/超短融/MTN/PPN)/同业存单等
      - 不含可转债和 ABS (按 Bond_Deriv 原始描述)
      - 数据范围: 1990年至今, 日更新

    JOIN 说明:
      - Bond_Deriv.InnerCode → Bond_Code.InnerCode (SecuMarket=89 过滤银行间)
      - Bond_Code.SecuCode 为银行间交易代码 (6~9 位数字, 如 "240215"/"101564021")
      - Bond_Code.SecuAbbr 为债券简称 (如 "24国开15"/"15华能集MTN002")

    关键字段:
      - bond_code/bond_abbr: 银行间交易代码和简称
      - trading_day: 交易日
      - close_dirty_price: 全价收盘价 (元, 面值100), 银行间以全价成交
      - ytm_cl: 收盘价到期收益率 (%)
      - modified_duration_cl: 收盘价修正久期
      - convexity_cl: 收盘价凸性
      - accrued_interest: 每百元应计利息 (元)
      - years_to_maturity: 待偿期 (年)
      - weighted_dirty_price: 全价加权价 (元, 成交量加权)
      - ytm_wap: 加权价到期收益率 (%)

    注意:
      - 银行间无净价行情字段 (全价交易), 净价 = close_dirty_price - accrued_interest
      - 部分品种 (同业存单等) 流动性差, ytm_cl 可能为 NULL
      - 违约债计算至实际违约前一天

    数据量估算: 银行间存续债券约 5-10K只 × 30年 × 246交易日
      实际约 3000-6000万行 / 3-8GB zstd (分年度拉取, chunksize=500000)
    """
    return f"""
SELECT
    bc.SecuCode                  AS bond_code,
    bc.SecuAbbr                  AS bond_abbr,
    bc.SecuMarket                AS secu_market,
    d.TradingDay                 AS trading_day,
    d.AccruedInterest            AS accrued_interest,
    d.YearsToMaturity            AS years_to_maturity,
    d.CloseDirtyPrice            AS close_dirty_price,
    d.YTM_CL                     AS ytm_cl,
    d.Duration_CL                AS duration_cl,
    d.ModifiedDuration_CL        AS modified_duration_cl,
    d.Convexity_CL               AS convexity_cl,
    d.IRDuration_CL              AS ir_duration_cl,
    d.SpreadDuration_CL          AS spread_duration_cl,
    d.BasisPointValue_CL         AS basis_point_value_cl,
    d.WeightedDirtyPrice         AS weighted_dirty_price,
    d.YTM_WAP                    AS ytm_wap,
    d.ModifiedDuration_WAP       AS modified_duration_wap
FROM {T('Bond_Deriv')} d
LEFT JOIN {T('Bond_Code')} bc
    ON d.InnerCode = bc.InnerCode
WHERE EXTRACT(YEAR FROM d.TradingDay) = :year
ORDER BY d.TradingDay, bc.SecuCode"""


# =============================================================================
# 科创板 (STIB / LC_STIB*) SQL — 与同名主板数据集并拉后合并
# 覆盖所有 Type A 物理分表数据集；Type B 跨市场表直接修改主表 WHERE 放宽。
# =============================================================================

def _sql_stib_stock_quote_1d():
    """科创板个股日行情 (LC_STIBDailyQuote, 2019-07-22至今)。字段与 QT_DailyQuote 一致。"""
    return f"""
SELECT
    sm.SecuCode AS secu_code,
    sm.SecuAbbr AS secu_abbr,
    'SH' AS exchange,
    q.TradingDay AS trading_day,
    q.PrevClosePrice AS prev_close,
    q.OpenPrice AS open_price,
    q.HighPrice AS high_price,
    q.LowPrice AS low_price,
    q.ClosePrice AS close_price,
    q.TurnoverVolume AS turnover_volume,
    q.TurnoverValue AS turnover_value,
    q.TurnoverDeals AS turnover_deals
FROM {T('LC_STIBDailyQuote')} q
LEFT JOIN {T('SecuMain')} sm ON q.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, sm.SecuCode"""


def _sql_stib_price_limit():
    """科创板涨跌停价 (LC_STIBPriceLimit, 2019-07-22至今)。"""
    return f"""
SELECT
    sm.SecuCode AS secu_code,
    'SH' AS exchange,
    p.TradingDay AS trading_day,
    p.PrevClosePrice AS prev_close,
    p.PriceCeiling AS up_limit,
    p.PriceFloor AS down_limit
FROM {T('LC_STIBPriceLimit')} p
LEFT JOIN {T('SecuMain')} sm ON p.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM p.TradingDay) = :year
ORDER BY p.TradingDay, sm.SecuCode"""


def _sql_stib_stock_adj_factor():
    """科创板复权因子 (LC_STIBAdjustingFactor, 2019至今)。
    ⚠ 关键: STIB 表的 AdjustingFactor 是"精确复权因子" (单期常数),
    主板 QT_StockAdjustFactor 的 AdjustingFactor 是"比例复权因子" (累计) — 同名异义.
    为保证下游 close_price * adj_factor = 复权价 的口径与主板一致,
    STIB 必须取 RatioAdjustingFactor (比例复权), 否则前后复权值会错乱."""
    return f"""
SELECT
    sm.SecuCode AS secu_code,
    'SH' AS exchange,
    t.ExDiviDate AS ex_divi_date,
    t.RatioAdjustingFactor AS adj_factor
FROM {T('LC_STIBAdjustingFactor')} t
LEFT JOIN {T('SecuMain')} sm ON t.InnerCode = sm.InnerCode
ORDER BY sm.SecuCode, t.ExDiviDate"""


def _sql_stib_valuation_1d():
    """科创板每日估值指标 (LC_STIBDIndiForValue, 2019至今)。
    字段差异: PE→PETTM, DividendRatioLYR→DividendRatioTTM (别名对齐主板列名)。
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.TradingDay,
    t.TotalMV, t.TotalMV2, t.TotalASMV, t.NegotiableMV,
    t.PELYR,
    t.PETTM AS PE,
    t.PETTMCut,
    t.ForwardPEQA, t.ForwardPEHR, t.PEG,
    t.PB, t.PBLF,
    t.PS, t.PSTTM,
    t.PCF, t.PCFTTM,
    t.PCFS, t.PCFSTTM,
    t.DividendRatioTTM AS DividendRatioLYR,
    t.DividendRatio,
    t.EnterpriseValueW, t.EnterpriseValueN,
    t.EVToEBITDA, t.EVToOR
FROM {T('LC_STIBDIndiForValue')} t
LEFT JOIN {T('SecuMain')} sm ON t.InnerCode = sm.InnerCode
WHERE EXTRACT(YEAR FROM t.TradingDay) = :year
ORDER BY sm.SecuCode, t.TradingDay"""


# NOTE: _sql_stib_fininfo / _sql_stib_fin_derived 已删除 (2026-05-18 重构):
#   - fininfo (BS/IS/CF) 切换至 PIT_BalanceSheet/PIT_IncomeState/PIT_CashFlowState, 已含科创板
#   - fin_derived → derived_pit, LC_FSDerivedData 为 Type B 跨市场表已含科创板
# 详见 _sql_pit_fininfo / _sql_pit_q / _sql_pit_ttm / _sql_derived_pit / _sql_derived_ttm


def _sql_stib_top10_shareholders():
    """科创板前十大股东 (LC_STIBMainSHList)。
    字段差异: SHNo→SHSN, SHList→SHName, PCTOfFloatShares→PCTOfAFloatShares (别名对齐)。
    LC_STIBMainSHList DDL 缺主表的 SHTypeCode/SHType (2025 实测), concat 时主表对应行有值, STIB 行为 NaN。
    缺 t.SHSerial (主表 t.SHSerial 在 STIB 表也不存在, 实测 DDL 无此列)。
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.EndDate, t.InfoPublDate,
    t.InfoTypeCode,
    t.SHSN AS SHNo,
    t.SHName AS SHList,
    t.SHAttribute,
    t.SHID AS SHKindCode,
    t.SHKind,
    t.HoldSum,
    t.RestrainedTShare, t.UnstintedTShare,
    t.HoldChangeType, t.HoldSumChange, t.HoldSumChangeRate,
    t.PCTOfTotalShares,
    t.PCTOfAFloatShares AS PCTOfFloatShares,
    t.PCTOfNRShares,
    t.HoldAShareSum,
    t.PledgeInvolvedSum, t.FreezeInvolvedSum,
    t.ConnectionRelation
FROM {T('LC_STIBMainSHList')} t
JOIN (
    SELECT CompanyCode, SecuCode, SecuMarket
    FROM (
        SELECT CompanyCode, SecuCode, SecuMarket,
               ROW_NUMBER() OVER (
                   PARTITION BY CompanyCode
                   ORDER BY CASE WHEN SecuCategory = 1 THEN 0 ELSE 1 END,
                            CASE WHEN REGEXP_LIKE(SecuCode,
                                 '^(00|30|60|68|92|83|87|43)\\d{{4}}$') THEN 0 ELSE 1 END,
                            CASE WHEN SecuMarket IN (83, 90, 81) THEN 0 ELSE 1 END,
                            NVL(ListedDate, DATE '9999-12-31') ASC, SecuCode ASC
               ) rn
        FROM {T('SecuMain')}
    ) WHERE rn = 1
) sm ON t.CompanyCode = sm.CompanyCode
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.InfoTypeCode, t.SHSN"""


def _sql_stib_holder_num():
    """科创板股东户数 (LC_STIBSHNumber, 2019至今)。
    LC_STIBSHNumber DDL 仅含基础户数字段, 主表 LC_SHNumber 的 AF*/HoldProportion*/GRQuarter/GRHalfAYear 等扩展列 STIB 表均不存在。
    concat 时 STIB 行这些列为 NaN, 主表行保留原值。
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.EndDate, t.InfoPublDate,
    t.SHNum, t.AverageHoldSum,
    t.ASHNum, t.AAverageHoldSum,
    t.StaffSHNum
FROM {T('LC_STIBSHNumber')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate"""


def _sql_stib_express():
    """科创板业绩快报 (LC_STIBPerformLetters, 2019至今)。"""
    return f"""
SELECT sm.SecuCode, sm.SecuMarket, t.*
FROM {T('LC_STIBPerformLetters')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.InfoPublDate"""


def _sql_stib_forecast():
    """科创板业绩预告 (LC_STIBPerformForecast, 2019至今)。"""
    return f"""
SELECT sm.SecuCode, sm.SecuMarket, t.*
FROM {T('LC_STIBPerformForecast')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.InfoPublDate"""


def _sql_stib_dividend():
    """科创板分红 (LC_STIBDividend, 2019至今)。"""
    return f"""
SELECT sm.SecuCode, sm.SecuAbbr,
    'SH' AS exchange,
    d.*
FROM {T('LC_STIBDividend')} d
LEFT JOIN {T('SecuMain')} sm ON d.InnerCode = sm.InnerCode
ORDER BY sm.SecuCode, d.EndDate"""


def _sql_main_oper_income():
    """公司主营业务构成 (LC_MainOperIncome, table_id=361, 1998至今)。

    覆盖: 主板/创业板/中小板 A 股 (不含科创板 — 聚源字典明确注明, 无 STIB 对应表)
    内容: 公司按行业/产品/地区三种口径披露的主营业务收入、成本、利润及毛利率
    频率: 季报/半年报/年报
    PIT: InfoPublDate 信息发布日期 (必须存在才能做 PIT 使用)

    分类方式 Classification (CT_SystemConst LB=1046):
      10 = 按行业
      20 = 按产品
      30 = 按地区  ← global_pricing_power_v2 策略主要关注字段

    口径筛选:
      IfMerged = 1 (合并报表) — 与三张报表保持一致
      IfAdjusted = 2 (未调整)  — 与三张报表保持一致

    关键字段:
      Classification   分类方式 (10/20/30)
      Project          经营项目名称 (地区/产品名称原文, 如"境内""中国境外""海外"等)
      RegionAndBusiness 地区与业务性质 — 字典注明"暂不维护", 实际可能全 NULL, 保留备查
      SN               序号 (同一 EndDate + Classification 下的行序)
      Level            所属层级 (0=合计 1=一级明细 2=二级明细 99=其中项, 不参与求和)
      MainOperIncome   主营业务收入(元)
      MainOperCost     主营业务成本(元)
      GrossProfit      毛利率

    注意:
      - InfoPublDate 可能为 NULL (无 PIT 信息), 需要在下游做 fallback 或过滤
      - RegionAndBusiness 字段"暂不维护", 策略端应通过 Project 文本判断境内/境外
      - Level=99 为"其中项", 不参与合计运算, 下游需特殊处理
      - 数据量预估: ~200K 行 (1998-2026), 按年分区导出
    """
    return f"""
SELECT
    sm.SecuCode,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' WHEN 89 THEN 'IB' WHEN 18 THEN 'NQ' ELSE 'M' || TO_CHAR(sm.SecuMarket) END AS exchange,
    sm.SecuMarket AS secu_market,
    sm.SecuCategory AS secu_category,
    t.InfoPublDate,
    t.EndDate,
    t.DateType,
    t.IfMerged,
    t.IfAdjusted,
    t.Classification,
    cst_cls.MS AS classification_name,
    t.CurrencyUnit,
    t.SN,
    t.Project,
    t."Level",
    t.ParentName,
    t.RegionAndBusiness,
    t.MainOperIncome,
    t.MainOperCost,
    t.MainOperProfit,
    t.GrossProfit,
    t.MainOperIncomeFormerYear,
    t.MainOperCostFormerYear,
    t.MainOperProfitFormerYear,
    t.GrossProfitFormerYear,
    t.MainIncomeGrowRateYOY,
    t.MainICostGrowRateYOY,
    t.MainProfitGrowRateYOY,
    t.GrossProfitYOY,
    t.GrossProfitIncrease
FROM {T('LC_MainOperIncome')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst_cls
    ON cst_cls.DM = t.Classification AND cst_cls.LB = 1046
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.Classification, t.SN"""


def _sql_stib_main_oper_income():
    """科创板主营业务构成 (LC_STIBMainOperIncome)。

    与主板 LC_MainOperIncome 平行表，字段对齐差异:
      - SN → SERIALNUMBER
      - MAINOPERINCOMEFORMERYEAR → MAINOPERINCOFORMERYEAR (截断)
      - MAINOPERPROFITFORMERYEAR → MAINOPERPROFFORMERYEAR (截断)
      - 无 IFADJUSTED / INDUSTRY / REGIONANDBUSINESS / INFOSOURCE / XGRQ
    """
    return f"""
SELECT
    sm.SecuCode,
    'SH' AS exchange,
    t.InfoPublDate,
    t.EndDate,
    t.DateType,
    t.IfMerged,
    t.IfAdjusted,
    t.Classification,
    cst_cls.MS AS classification_name,
    t.CurrencyUnit,
    t.SerialNumber AS SN,
    t.Project,
    t."Level",
    t.ParentName,
    NULL AS RegionAndBusiness,
    t.MainOperIncome,
    t.MainOperCost,
    t.MainOperProfit,
    t.GrossProfit,
    t.MainOperIncoFormerYear AS MainOperIncomeFormerYear,
    t.MainOperCostFormerYear,
    t.MainOperProfFormerYear AS MainOperProfitFormerYear,
    t.GrossProfitFormerYear,
    t.MainIncomeGrowRateYOY,
    t.MainICostGrowRateYOY,
    t.MainProfitGrowRateYOY,
    t.GrossProfitYOY,
    t.GrossProfitIncrease
FROM {T('LC_STIBMainOperIncome')} t
LEFT JOIN {T('SecuMain')} sm ON t.CompanyCode = sm.CompanyCode
LEFT JOIN {T('CT_SystemConst')} cst_cls
    ON cst_cls.DM = t.Classification AND cst_cls.LB = 1046
  WHERE EXTRACT(YEAR FROM t.EndDate) = :year
ORDER BY sm.SecuCode, t.EndDate, t.Classification, t.SerialNumber"""


# =============================================================================
# 数据集注册表
# =============================================================================
DATASETS = {
    "stock_basic": {
        "desc": "A股基本信息 (SecuMain + LC_StockArchives ∪ LC_STIBStockArchives, 主+科创板单一 parquet)",
        "type": "snapshot",
        "chunksize": 50000,
        "sql_fn": _sql_stock_basic,
        "path": "cn_eq_stock_basicinfo/all",
        "basicinfo": True,
        "since_col": "b.xgrq",  # UNION 后 xgrq 列名 (主表 XGRQ + STIB UpdateTime 已对齐到 b.xgrq)
    },
    "fund_basic": {
        "desc": "公募基金基本信息 (MF_FundArchives, 全量字段)",
        "type": "snapshot",
        "chunksize": 50000,
        "sql_fn": _sql_fund_basic,
        "path": "cn_fund_basicinfo/all",
        "basicinfo": True,
    },
    "index_basic": {
        "desc": "指数基本信息 (LC_IndexBasicInfo, 全量字段)",
        "type": "snapshot",
        "chunksize": 50000,
        "sql_fn": _sql_index_basic,
        "path": "cn_eq_index_basicinfo/all",
        "basicinfo": True,
    },
    # ===== 财务报表 (PIT 量化版, 已含科创板, 替换 LC_*All 系列) =====
    "bs": {
        "desc": "资产负债表 PIT 量化版 (PIT_BalanceSheet, 224 列, 含科创板)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": lambda: _sql_pit_fininfo("PIT_BalanceSheet"),
        "path": "cn_eq_stock_fininfo/bs/pit/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "is": {
        "desc": "利润表 PIT 量化版 (PIT_IncomeState, 123 列, 含科创板)",
        "type": "by_year",
        "chunksize": 80000,
        "sql_fn": lambda: _sql_pit_fininfo("PIT_IncomeState"),
        "path": "cn_eq_stock_fininfo/is/pit/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "cf": {
        "desc": "现金流量表 PIT 量化版 (PIT_CashFlowState, 178 列, 含科创板)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": lambda: _sql_pit_fininfo("PIT_CashFlowState"),
        "path": "cn_eq_stock_fininfo/cf/pit/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "is_q": {
        "desc": "利润表 单季度 PIT 版 (PIT_QIncomeState, 120 列, 官方计算替代自算)",
        "type": "by_year",
        "chunksize": 80000,
        "sql_fn": lambda: _sql_pit_q("PIT_QIncomeState"),
        "path": "cn_eq_stock_fininfo/is/q/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "cf_q": {
        "desc": "现金流量表 单季度 PIT 版 (PIT_QCashFlowState, 124 列, 官方计算)",
        "type": "by_year",
        "chunksize": 80000,
        "sql_fn": lambda: _sql_pit_q("PIT_QCashFlowState"),
        "path": "cn_eq_stock_fininfo/cf/q/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "is_ttm": {
        "desc": "利润表 TTM PIT 版 (PIT_IncomeStateTTM, 108 列, 官方计算)",
        "type": "by_year",
        "chunksize": 80000,
        "sql_fn": lambda: _sql_pit_ttm("PIT_IncomeStateTTM"),
        "path": "cn_eq_stock_fininfo/is/ttm/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "cf_ttm": {
        "desc": "现金流量表 TTM PIT 版 (PIT_CashFlowStateTTM, 119 列, 官方计算)",
        "type": "by_year",
        "chunksize": 80000,
        "sql_fn": lambda: _sql_pit_ttm("PIT_CashFlowStateTTM"),
        "path": "cn_eq_stock_fininfo/cf/ttm/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "derived_pit": {
        "desc": "财务衍生指标 PIT 版 (LC_FSDerivedData, FCFF/FCFE/EBIT/EBITDA, Type B 跨市场已含科创板)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_derived_pit,
        "path": "cn_eq_stock_fininfo/derived/pit/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "derived_ttm": {
        "desc": "财务 TTM 衍生指标 (FIN_TTMDerivative, 含科创板, 新接入)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_derived_ttm,
        "path": "cn_eq_stock_fininfo/derived/ttm/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    # ===== 财务报表附注 (8 表, 主+STIB 合并到本地单目录) =====
    "notes_bs": {
        "desc": "资产负债表附注 (LC_BalanceSheetPSCN + LC_STIBBalanceSheetPS)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_notes_bs,
        "path": "cn_eq_stock_fininfo/notes_bs/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "notes_is": {
        "desc": "利润表附注 (LC_IncomeStatementPSCN + LC_STIBIncomeStatePS)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_notes_is,
        "path": "cn_eq_stock_fininfo/notes_is/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "notes_fixed_assets": {
        "desc": "固定资产折旧附注 (LC_FixedAssetsDepreciation + LC_STIBFixedIntAssets, 后者是固定+无形并表)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_notes_fixed_assets,
        "path": "cn_eq_stock_fininfo/notes_fixed_assets/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "notes_intangible_assets": {
        "desc": "无形资产附注 (LC_IntangibleAsset, STIB 已合并到 notes_fixed_assets)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_notes_intangible_assets,
        "path": "cn_eq_stock_fininfo/notes_intangible_assets/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "notes_intangible_assets_new": {
        "desc": "无形资产明细 新版 (LC_IntangibleAssetNew)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_notes_intangible_assets_new,
        "path": "cn_eq_stock_fininfo/notes_intangible_assets_new/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "notes_int_assets_detail": {
        "desc": "无形资产细项 (LC_IntAssetsDetail)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_notes_int_assets_detail,
        "path": "cn_eq_stock_fininfo/notes_int_assets_detail/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "notes_other_assets": {
        "desc": "其他资产附注 (LC_OtherAssets)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_notes_other_assets,
        "path": "cn_eq_stock_fininfo/notes_other_assets/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "notes_financial_expense": {
        "desc": "财务费用附注 (LC_FinancialExpense)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_notes_financial_expense,
        "path": "cn_eq_stock_fininfo/notes_financial_expense/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "fund_portfolio": {
        "desc": "基金重仓股 (MF_KeyStockPortfolio, 季报前10, 含 InfoPublDate PIT + ChangeOfSharesHolding)",
        "type": "by_year",
        "chunksize": 300000,
        "sql_fn": _sql_fund_portfolio,
        "path": "cn_fund_portfolio/{year}",
        "incr_pub_col": "ksp.InfoPublDate",
        "partition_col": "reportdate",
        "pit_col": "infopubldate",
        "watermark_col": "infopubldate",
        "merge_key": ["fundcode", "reportdate", "serialnumber", "investtype", "stockcode", "infopubldate"],
    },
    "fund_portfolio_detail": {
        "desc": "基金股票组合明细 (MF_StockPortfolioDetail, 半年报/年报全持仓, 含 InfoPublDate PIT)",
        "type": "by_year",
        "chunksize": 300000,
        "sql_fn": _sql_fund_portfolio_detail,
        "path": "cn_fund_portfolio_detail/{year}",
    },
    "fund_bond_portfolio_detail": {
        "desc": "基金债券组合明细 (MF_BondPortifolioDetail, 半年报/年报, 2000年12月起, 含 InfoPublDate PIT)",
        "type": "by_year",
        "chunksize": 300000,
        "sql_fn": _sql_fund_bond_portfolio_detail,
        "path": "cn_fund_bond_portfolio_detail/{year}",
        "incr_pub_col": "bpd.InfoPublDate",  # 增量按披露日, 防错过跨年披露
    },
    "fund_futures_detail": {
        "desc": "基金期货投资明细 (MF_FundFuturesDetail, 季报, 2012-06-30起, 含多/空方向)",
        "type": "by_year",
        "chunksize": 300000,
        "sql_fn": _sql_fund_futures_detail,
        "path": "cn_fund_future_portfolio_detail/{year}",
        "incr_pub_col": "ffd.InfoPublDate",
    },
    "fund_asset_alloc": {
        "desc": "基金资产配置 (MF_AssetAllocation, 季度, 股票/债券/现金占比)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_fund_asset_allocation,
        "path": "cn_fund_asset_allocation/all",
    },
    "index_members": {
        "desc": "指数成分进出 (LC_IndexComponent)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_index_members,
        "probe_fn": _probe_index_members,
        "path": "cn_eq_index_members/all",
    },
    "index_weight": {
        "desc": "指数成分权重 (LC_IndexComponentsWeight)",
        "type": "by_year",
        "chunksize": 300000,
        "sql_fn": _sql_index_weight,
        "path": "cn_eq_index_weight/{year}",
    },
    "cpi": {
        "desc": "CPI 居民消费价格指数",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_cpi,
        "path": "cn_macro_price/cpi",
    },
    "ppi": {
        "desc": "PPI 工业品出厂价格指数",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_ppi,
        "path": "cn_macro_price/ppi",
    },
    "yield_curve": {
        "desc": "中债登国债+政金债收益率曲线 (Bond_CBYieldCurve, CurveCode 10/12, 到期+即期, 2002~)",
        "type": "by_year",
        "sql_fn": _sql_yield_curve,
        "path": "cn_fi_rate/{year}",
        "chunksize": 200000,  # CurveCode=10 单年 ~75K 行 + 政金 ~75K, 合并约 200K, 留余量
    },
    "st_history": {
        "desc": "ST/退市历史 (LC_SpecialTrade, 1998至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_special_trade,
        "path": "cn_eq_stock_st/all",
    },
    "consensus": {
        "desc": "个股一致预期 (C_EX_DataStock, 116列, 2005至今)",
        "type": "by_year",
        "sql_fn": _sql_consensus_forecast,
        "path": "cn_eq_stock_consensus/{year}",
        "chunksize": 200000,  # 流式读写，防止 OOM
    },
    "profit_forecast": {
        "desc": "单篇研报盈利预测 (C_RR_ProfitForecast, 48列)",
        "type": "by_year",
        "sql_fn": _sql_profit_forecast,
        "path": "cn_eq_stock_profit_forecast/{year}",
        "chunksize": 500000,  # 流式读写，防止 OOM
    },
    "macro_indicator_meta": {
        "desc": "宏观指标主表 (C_ED_IndicatorMain, 元数据)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_macro_indicator_meta,
        "path": "cn_macro_indicators/meta",
    },
    "macro_indicator_tree": {
        "desc": "宏观指标分类树 (C_ED_IndicatorTree)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_macro_indicator_tree,
        "path": "cn_macro_indicators/tree",
    },
    "suspension": {
        "desc": "停牌复牌历史 (LC_SuspendResumption, 2006至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_suspension,
        "path": "cn_eq_stock_suspension/all",
    },
    "industry_class": {
        "desc": "公司行业划分 (LC_ExgIndustry, 中信/申万/证监会/GICS等多标准)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_industry_class,
        "path": "cn_eq_stock_industry/classification",
    },
    "industry_change": {
        "desc": "公司行业变更追溯 (LC_ExgIndChange, 申万2021版等历史追溯)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_industry_change,
        "path": "cn_eq_stock_industry/change",
    },
    "express": {
        "desc": "业绩快报 (LC_FSPerformedLetters + LC_STIBPerformLetters, 107列, 2003至今)",
        "type": "by_year",
        "chunksize": 80000,
        "sql_fn": _sql_express_report,
        "stib_sql_fn": _sql_stib_express,
        "path": "cn_eq_stock_express/{year}",
        "fininfo": True,
        "incr_pub_col": "t.InfoPublDate",
    },
    "forecast": {
        "desc": "业绩预告 (LC_PerformanceForecast + LC_STIBPerformForecast, 30列, 1998至今)",
        "type": "by_year",
        "chunksize": 150000,
        "sql_fn": _sql_performance_forecast,
        "stib_sql_fn": _sql_stib_forecast,
        "path": "cn_eq_stock_forecast/{year}",
        "incr_pub_col": "t.InfoPublDate",
    },
    "share_stru": {
        "desc": "股本结构变动 (LC_ShareStru, 1990至今)",
        "type": "snapshot",
        "chunksize": 150000,
        "sql_fn": _sql_share_stru,
        "path": "cn_eq_stock_sharestru/all",
        "since_col": "t.XGRQ",  # LC_ShareStru 行更新时间
    },
    "free_float": {
        "desc": "自由流通股本 (LC_FreeFloat, 2005至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_free_float,
        "path": "cn_eq_stock_freefloat/all",
    },
    "valuation_1d": {
        "desc": "每日估值指标 (LC_DIndicesForValuation + LC_STIBDIndiForValue, 1990至今)",
        "type": "by_year",
        "sql_fn": _sql_valuation_1d,
        "stib_sql_fn": _sql_stib_valuation_1d,
        "path": "cn_eq_stock_valuation_1d/{year}",
        "chunksize": 500000,
    },
    "fut_wr_stat": {
        "desc": "期货仓单统计_按品种 (Fut_WRStatByOption, 2005至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_fut_wr_stat,
        "path": "cn_fut_wr_stat/all",
    },
    "exec_holdings": {
        "desc": "管理层持股及报酬 (LC_ExecutivesHoldings, 1989至今)",
        "type": "by_year",
        "chunksize": 300000,
        "sql_fn": _sql_exec_holdings,
        "path": "cn_eq_stock_exec_holdings/{year}",
        "incr_pub_col": "t.InfoPublDate",
    },
    "reward_stat": {
        "desc": "管理层报酬统计 (LC_RewardStat, 2001至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_reward_stat,
        "path": "cn_eq_stock_reward_stat/all",
    },
    "leader_position": {
        "desc": "领导人任职情况 (LC_LeaderPosition, 全历史)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_leader_position,
        "path": "cn_eq_stock_leader_position/all",
        # LC_LeaderPosition DDL 无 XGRQ, 用 UPDATETIME (NOT NULL)
        "since_col": "t.UpdateTime",
    },
    "top10_shareholders": {
        "desc": "前十大股东名单 (LC_MainSHListNew + LC_STIBMainSHList, 1992至今)",
        "type": "by_year",
        "chunksize": 150000,
        "sql_fn": _sql_top10_shareholders,
        "stib_sql_fn": _sql_stib_top10_shareholders,
        "path": "cn_eq_stock_top10holders/{year}",
        "incr_pub_col": "t.InfoPublDate",
    },
    "holder_num": {
        "desc": "股东户数 (LC_SHNumber + LC_STIBSHNumber, 1991至今)",
        "type": "by_year",
        "chunksize": 150000,
        "sql_fn": _sql_holder_num,
        "stib_sql_fn": _sql_stib_holder_num,
        "path": "cn_eq_stock_holdnum/{year}",
        "incr_pub_col": "t.InfoPublDate",
    },
    "stock_holding_stat": {
        "desc": "股东持股统计全表 (LC_StockHoldingSt, 1991至今；含基金/QFII/社保/保险等机构字段；远端无LC_STIBStockHoldingSt)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_stock_holding_stat,
        "path": "cn_eq_stock_holding_stat/{year}",
        "incr_pub_col": "t.UpdateTime",
        "partition_col": "end_date",
        "biz_date_col": "end_date",
        "ann_date_col": "ann_date",
        "pit_col": "ann_date",
        "watermark_col": "update_time",
        "merge_key": ["secu_code", "end_date", "ann_date", "source_table", "source_jsid"],
    },
    "analyst_rating": {
        "desc": "个股评级统计 (C_EX_Stock, 90d 窗口, 2005至今，含 StandardScore/RatingAdd/RatingReduce)",
        "type": "by_year",
        "sql_fn": _sql_analyst_rating,
        "path": "cn_eq_stock_analyst_rating/{year}",
        "chunksize": 200000,
    },
    "analyst_target_price": {
        "desc": "个股一致目标价 (C_EX_TargetPrice, 90d 窗口, 2006至今，含 TargetPriceAvg/ExTarPriAvg)",
        "type": "by_year",
        "sql_fn": _sql_analyst_target_price,
        "path": "cn_eq_stock_analyst_target_price/{year}",
        "chunksize": 200000,
    },
    "supp_cust": {
        "desc": "公司供应商与客户 (LC_SuppCustDetail, 2015至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_supp_cust,
        "path": "cn_eq_stock_suppcust/all",
        # LC_SuppCustDetail DDL: 无 XGRQ, 用 UPDATETIME (NOT NULL)
        # 行更新时间; InfoPublDate 可能 NULL, 用 UpdateTime 更稳
        "since_col": "t.UpdateTime",
    },
    "fund_nav": {
        "desc": "基金净值+复权因子 (MF_NetValue LEFT JOIN MF_AdjustingFactor, 1998至今)",
        "type": "by_year",
        "sql_fn": _sql_fund_nav,
        "path": "cn_fund_nav/{year}",
        "chunksize": 500000,
    },
    "fund_share": {
        "desc": "基金份额变动 (MF_SharesChange, 1998至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_fund_share,
        "path": "cn_fund_share/all",
    },
    "fund_manager": {
        "desc": "基金经理变更 (MF_FundManagerNew, 1998至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_fund_manager,
        "path": "cn_fund_manager/all",
    },
    "fund_dividend": {
        "desc": "基金分红明细 (MF_Dividend, 1998至今) — 仅实际分红行(IfDistributed=1)，含除息日+每份派现金额",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_fund_dividend,
        "path": "cn_fund_dividend/all",
        "since_col": "div.XGRQ",  # MF_Dividend 行更新时间
    },
    # ── 宏观经济 ──
    "gdp": {
        "desc": "国内生产总值 (ED_GrossDomesticProduct, 季/年, 含同比增速)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_gdp,
        "path": "cn_macro_gdp/all",
    },
    "industrial_prod": {
        "desc": "工业生产 (ED_IndustryProduction, 月度, 含增加值增速)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_industrial_prod,
        "path": "cn_macro_industry/all",
    },
    "macro_key_series": {
        "desc": "关键宏观指标时序 (C_ED_MacroIndicatorData, CPI/GDP/工业增加值, 1987~)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_macro_key_series,
        "path": "cn_macro_key_series/all",
    },
    "macro_social_financing": {
        "desc": "社会融资规模存量 (C_ED_MacroIndicatorData, 社融存量/政府债券/同比, 2002~)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_macro_social_financing,
        "path": "cn_macro_data/social_financing",
    },
    "usd_index": {
        "desc": "美元指数收盘价:日 (C_ED_MacroIndicatorData, 指标190901135, 2019~)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_usd_index,
        "path": "cn_macro_data/usd_index",
    },
    # ── 债券指数 ──
    "bond_index_basic": {
        "desc": "债券指数概况 (Bond_IndexBasicInfo, 含指数名称/代码/发布机构)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_bond_index_basic,
        "path": "cn_fi_index_basicinfo/all",
    },
    "bond_index_quote": {
        "desc": "债券指数行情 (Bond_BondIndexQuote, 含中债/上证/中证债券指数日频)",
        "type": "by_year",
        "sql_fn": _sql_bond_index_quote,
        "path": "cn_fi_index_quote/{year}",
        "chunksize": 500000,
    },
    "ccdc_bond_index": {
        "desc": "中债CCDC债券指数 (Bond_ChinaBondIndexQuote, CBA 全系列 ~4400 个指数, 流式)",
        "type": "by_year",
        "sql_fn": _sql_ccdc_bond_index,
        "path": "cn_fi_ccdc_index/{year}",
        "chunksize": 500000,  # CBA 全系列扩展, 防 OOM
    },
    # ── 通用指数行情 ──
    "index_quote": {
        "desc": "通用指数行情 (QT_IndexQuote, 含万得全A等, 日频)",
        "type": "by_year",
        "sql_fn": _sql_index_quote,
        "path": "cn_eq_index_quote/{year}",
        "chunksize": 500000,
    },
    "index_valuation": {
        "desc": "指数估值指标 (LC_IndexDerivative, PE/PB/股息率/风险溢价, 2000至今)",
        "type": "by_year",
        "chunksize": 150000,
        "sql_fn": _sql_index_valuation,
        "path": "cn_eq_index_valuation/{year}",
    },
    "stock_quote_1d": {
        "desc": "个股日行情 (QT_DailyQuote + LC_STIBDailyQuote, A股OHLCV含科创板, 1990至今)",
        "type": "by_year",
        "sql_fn": _sql_stock_quote_1d,
        "stib_sql_fn": _sql_stib_stock_quote_1d,
        "path": "cn_eq_stock_quote_1d/{year}",
        "chunksize": 500000,
    },
    "price_limit": {
        "desc": "股票涨跌停价 (QT_PriceLimit + LC_STIBPriceLimit, 含科创板, 1990至今)",
        "type": "by_year",
        "sql_fn": _sql_price_limit,
        "stib_sql_fn": _sql_stib_price_limit,
        "path": "cn_eq_stock_price_limit/{year}",
        "chunksize": 500000,
    },
    "stock_adj_factor": {
        "desc": "股票复权因子快照 (QT_StockAdjustFactor + LC_STIBAdjustingFactor, 含科创板, 1991至今)",
        "type": "snapshot",
        "sql_fn": _sql_stock_adj_factor,
        "stib_sql_fn": _sql_stib_stock_adj_factor,
        "path": "cn_eq_stock_adj_factor/all",
    },
    # ── 分红送转 ──
    "dividend": {
        "desc": "公司分红 (LC_Dividend + LC_STIBDividend, 含科创板, 1990至今)",
        "type": "snapshot",
        "sql_fn": _sql_dividend,
        "stib_sql_fn": _sql_stib_dividend,
        "path": "cn_eq_stock_dividinfo/all",
        "since_col": "d.XGRQ",  # LC_Dividend 行更新时间
    },
    # ── 股份回购 (2026-06-11, 交叉验证米筐 cn_cs_buy_back; LC_Buyback 自身含科创板, Type B 无需 STIB 分表) ──
    "lc_buyback": {
        "desc": "股份回购方案 (LC_Buyback, 计划级 ID + 结构化目的/进程代码 + 注销公告/工商登记双时点, 1994至今含科创板)",
        "type": "snapshot",
        "chunksize": 50000,
        "sql_fn": _sql_lc_buyback,
        "path": "cn_eq_stock_buyback/all",
        "since_col": "b.XGRQ",
    },
    "lc_buyback_attach": {
        "desc": "股份回购进度明细 (LC_BuybackAttach, 逐次回购进度, BuybackID 关联主表)",
        "type": "snapshot",
        "chunksize": 50000,
        "sql_fn": _sql_lc_buyback_attach,
        "path": "cn_eq_stock_buyback_attach/all",
        "since_col": "a.UpdateTime",
    },
    # ── 美股 (聚源美股库: 基本资料157 / 行情交易159 / 融资分红160 / 公司行为4065) ──
    # 全类别口径, 主键统一 innercode (secucode 会被退市公司复用)。
    # snapshot 表均声明 since_col=UpdateTime, 支持 `-i N` 增量。
    #
    # -- 基本资料 (group 157, 7 表全覆盖) --
    "us_stock_basic": {
        "desc": "美股证券主表 (US_SecuMain, 全证券类别, 1899至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_us_stock_basic,
        "path": "us_eq_stock_basicinfo/all",
        "since_col": "sm.UpdateTime",
        "merge_key": ["innercode"],
    },
    "us_company_info": {
        "desc": "美股公司概况 (US_CompanyInfo, 地址/成立日/业务简介, 中文 clob 截3000字)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_us_company_info,
        "path": "us_eq_company_info/all",
        "since_col": "ci.UpdateTime",
        "merge_key": ["companycode"],
    },
    "us_stock_marking": {
        "desc": "美股证券标识 (US_SecuMarking, 交易币种/最新ADR比例/是否双重上市)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_us_stock_marking,
        "path": "us_eq_stock_marking/all",
        "since_col": "mk.UpdateTime",
        "merge_key": ["innercode"],
    },
    "us_stock_adr_ratio": {
        "desc": "美股ADR比例变更 (US_ADRRatioChange, 2019-12-19至今, 复权相关)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_us_stock_adr_ratio,
        "path": "us_eq_stock_adr_ratio/all",
        "since_col": "ar.UpdateTime",
        "merge_key": ["innercode", "infopubldate", "effectivedate"],
    },
    "us_stock_secu_changes": {
        "desc": "美股证券事项变更 (US_SecuChanges, 代码/上市状态/ADR比例变更, 1921至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_us_stock_secu_changes,
        "path": "us_eq_stock_secu_changes/all",
        "since_col": "sc.UpdateTime",
        "merge_key": ["innercode", "eventtype", "effectivedate"],
    },
    "us_company_changes": {
        "desc": "美股公司事项变更 (US_CompanyChanges, 名称/地址变更; 中概股全历史+其余2017起)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_us_company_changes,
        "path": "us_eq_company_changes/all",
        "since_col": "cc.UpdateTime",
        "merge_key": ["companycode", "eventtype", "effectivedate"],
    },
    "us_stock_code_rel": {
        "desc": "美股代码关联 (US_CodeRelationship, 跨市场/板块迁移前后 innercode 对应, 2008至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_us_stock_code_rel,
        "path": "us_eq_stock_code_rel/all",
        "since_col": "cr.UpdateTime",
        "merge_key": ["innercode", "relatedinnercode", "effectivedate"],
    },
    # -- 行情交易 (group 159, 1 表) --
    "us_stock_quote_1d": {
        "desc": "美股日行情 (US_DailyQuote, 全证券类别, 库内全历史, 含均价/EPSTTM/总股本)",
        "type": "by_year",
        "sql_fn": _sql_us_stock_quote_1d,
        "probe_fn": _probe_us_stock_quote_1d,
        "path": "us_eq_stock_quote_1d/{year}",
        "chunksize": 500000,
        "merge_key": ["innercode", "tradingday"],
    },
    "us_stock_adj_quote_1d": {
        "desc": "美股复权日行情 (US_AdjustedDailyQuote, 复权OHLC x 复权类型; 字典未收录, DDL 用户提供)",
        "type": "by_year",
        "sql_fn": _sql_us_stock_adj_quote_1d,
        "probe_fn": _probe_us_stock_adj_quote_1d,
        "path": "us_eq_stock_adj_quote_1d/{year}",
        "chunksize": 500000,
        # 源表 UNIQUE INDEX (INNERCODE, TRADINGDAY, REHABILITYPE) 即主键, 无需实测。
        # 列名就是 REHABILITYPE (源表少写一个 T), 落盘 rehabilitype。
        "merge_key": ["innercode", "tradingday", "rehabilitype"],
        # 复权价回溯重算 (一次拆股改写该票全部历史), 增量必须按 UpdateTime 抓修订,
        # 按 TradingDay 只能抓到新交易日, 会漏掉旧年份被重算的行。
        "incr_pub_col": "aq.UpdateTime",
    },
    # -- 财务数据 (group 158, FactSet 源, 字典称近 5 年; 7 表全对接) --
    # 竖表 (ItemCode + DataValue) x 4: BS / IS / CF / MainData, 结构同构走同一 SQL 模板。
    "us_fin_bs": {
        "desc": "美股资产负债表 (FS_USBalanceSheet, 竖表 ItemCode+DataValue, FactSet, 近5年)",
        "type": "by_year",
        "sql_fn": lambda: _sql_us_fininfo_vertical("FS_USBalanceSheet"),
        "probe_fn": _probe_us_fininfo,
        "path": "us_eq_stock_fininfo/bs/{year}",
        "chunksize": 300000,
        # DDL: UNIQUE INDEX (INNERCODE, ENDDATE, REPORTTYPE, ITEMCODE) —— 源表权威主键,
        # mark / infopubldate 不在键内 (且 infopubldate 可空, 不可入键)
        "merge_key": ["innercode", "enddate", "reporttype", "itemcode"],
        "incr_pub_col": "t.InfoPublDate",
    },
    "us_fin_is": {
        "desc": "美股利润分配表 (FS_USIncomeState, 竖表, FactSet, 近5年)",
        "type": "by_year",
        "sql_fn": lambda: _sql_us_fininfo_vertical("FS_USIncomeState"),
        "path": "us_eq_stock_fininfo/is/{year}",
        "chunksize": 300000,
        # DDL: UNIQUE INDEX (INNERCODE, ENDDATE, REPORTTYPE, ITEMCODE) —— 源表权威主键,
        # mark / infopubldate 不在键内 (且 infopubldate 可空, 不可入键)
        "merge_key": ["innercode", "enddate", "reporttype", "itemcode"],
        "incr_pub_col": "t.InfoPublDate",
    },
    "us_fin_cf": {
        "desc": "美股现金流量表 (FS_USCashFlowState, 竖表, FactSet, 近5年)",
        "type": "by_year",
        "sql_fn": lambda: _sql_us_fininfo_vertical("FS_USCashFlowState"),
        "path": "us_eq_stock_fininfo/cf/{year}",
        "chunksize": 300000,
        # DDL: UNIQUE INDEX (INNERCODE, ENDDATE, REPORTTYPE, ITEMCODE) —— 源表权威主键,
        # mark / infopubldate 不在键内 (且 infopubldate 可空, 不可入键)
        "merge_key": ["innercode", "enddate", "reporttype", "itemcode"],
        "incr_pub_col": "t.InfoPublDate",
    },
    "us_fin_main": {
        "desc": "美股报告期主要会计数据 (FS_USMainData, 竖表, 近5年; ⚠️存在性待 probe 确认)",
        "type": "by_year",
        "sql_fn": lambda: _sql_us_fininfo_vertical("FS_USMainData"),
        "path": "us_eq_stock_fininfo/main/{year}",
        "chunksize": 300000,
        # DDL: UNIQUE INDEX (INNERCODE, ENDDATE, REPORTTYPE, ITEMCODE) —— 源表权威主键,
        # mark / infopubldate 不在键内 (且 infopubldate 可空, 不可入键)
        "merge_key": ["innercode", "enddate", "reporttype", "itemcode"],
        "incr_pub_col": "t.InfoPublDate",
    },
    "us_fin_derived": {
        "desc": "美股衍生报表数据 (FS_USDerivedData, 竖表 + ServiceTypeCode 业务口径, 近5年)",
        "type": "by_year",
        "sql_fn": _sql_us_fin_derived,
        "path": "us_eq_stock_fininfo/derived/{year}",
        "chunksize": 300000,
        # DDL: UNIQUE INDEX (INNERCODE, ENDDATE, REPORTTYPE, SERVICETYPECODE, ITEMCODE)
        "merge_key": ["innercode", "enddate", "reporttype", "servicetypecode", "itemcode"],
    },
    "us_valuation_1d": {
        "desc": "美股估值分析日指标 (FS_USDIndiForValue, 竖表 PE/PB/PS, 日频, 字典称2020起)",
        "type": "by_year",
        "sql_fn": _sql_us_valuation_1d,
        "path": "us_eq_stock_valuation_1d/{year}",
        "chunksize": 300000,
        "merge_key": ["innercode", "tradingday", "itemcode"],
    },
    "us_section_info": {
        "desc": "美股主营业务构成 (FS_USSectionInfo, 按地区/按业务, 近5年年报; ⚠️存在性待 probe 确认)",
        "type": "by_year",
        "sql_fn": _sql_us_section_info,
        "path": "us_eq_stock_section_info/{year}",
        "chunksize": 300000,
        "merge_key": ["innercode", "enddate", "classification", "serialnumber"],
    },
    "us_item_code": {
        "desc": "美股财务科目中文对照表 (US_ItemCode, 竖表科目字典; ⚠️字典标注未授权, 可能导出失败)",
        "type": "snapshot",
        "sql_fn": _sql_us_item_code,
        "path": "us_eq_item_code/all",
        "chunksize": 300000,
    },
    # -- 盈利预测 / 一致预期 (group 557, 3 表全对接; 日更新, 近2年历史+未来3年预测) --
    "us_forecast_stat": {
        "desc": "美股盈利预测统计 (US_EX_DataStock; ❌本聚源实例暂无此表, 2026-09-05 确认, 代码保留待回灌)",
        "type": "by_year",
        "sql_fn": _sql_us_forecast_stat,
        "path": "us_eq_stock_forecast_stat/{year}",
        "chunksize": 300000,
        # 预测口径四维 (指标类型 x 报告期类型 x 预测报告期 x 时间跨度) 全部入键
        "merge_key": ["innercode", "enddate", "indicatortype", "forecastyeartype",
                      "forecastyear", "timespan", "statperiod"],
        "since_col": "t.UpdateTime",
    },
    "us_analyst_rating": {
        "desc": "美股分析师评级统计 (US_EX_Stock; ❌本聚源实例暂无此表, 2026-09-05 确认, 代码保留待回灌)",
        "type": "by_year",
        "sql_fn": _sql_us_analyst_rating,
        "path": "us_eq_stock_analyst_rating/{year}",
        "chunksize": 300000,
        "merge_key": ["innercode", "enddate", "statperiod"],
        "since_col": "t.UpdateTime",
    },
    "us_target_price": {
        "desc": "美股目标价统计 (US_EX_TargetPrice; ❌本聚源实例暂无此表, 2026-09-05 确认, 代码保留待回灌)",
        "type": "by_year",
        "sql_fn": _sql_us_target_price,
        "path": "us_eq_stock_analyst_target_price/{year}",
        "chunksize": 300000,
        "merge_key": ["innercode", "enddate", "statperiod", "currencycode"],
        "since_col": "t.UpdateTime",
    },
    # -- 行业板块 (group 555, 2 表) --
    "us_stock_concept": {
        "desc": "美股概念板块划分 (US_ConceptComponent; 中概股/明星股 + **标普500/纳指100/道指/罗素1000 历史成分**)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_us_stock_concept,
        "probe_fn": _probe_us_stock_concept,
        "path": "us_eq_stock_concept/all",
        "since_col": "cc.UpdateTime",
        # 同一证券可多次进出同一板块, InDate 入键; 待 probe 核验
        "merge_key": ["innercode", "conceptcode", "indate"],
    },
    "us_stock_industry": {
        "desc": "美股公司行业划分 (US_ExgIndustry, FactSet 35 / SIC 36 两级行业, 公司维度)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_us_stock_industry,
        "probe_fn": _probe_us_stock_industry,
        "path": "us_eq_stock_industry/all",
        "since_col": "ei.UpdateTime",
        # 公司维度 (无 innercode); 同一标准下按发布日多版本, 待 probe 核验
        "merge_key": ["companycode", "standard", "infopubldate", "industry"],
    },
    "us_share_stru": {
        "desc": "美股股本结构变动 (US_ShareStru; 公司总股本/内部人持股/**自由流通股本** + 证券总股本, 字典 2011-05-13 起)",
        "type": "by_year",
        "sql_fn": _sql_us_share_stru,
        "probe_fn": _probe_us_share_stru,
        "path": "us_eq_stock_share_stru/{year}",
        "chunksize": 500000,
        # 主键 = DDL UNIQUE INDEX IX_US_SHARESTRU (INNERCODE, ENDDATE) (用户 2026-09-06 提供建表语句), 无需实测
        "merge_key": ["innercode", "enddate"],
        # 股本结构会被追溯修订, 增量按 UpdateTime 抓修订 (同 us_stock_adj_quote_1d 的理由)
        "incr_pub_col": "ss.UpdateTime",
    },
    # -- 融资分红 (group 160, 2 表) --
    "us_stock_dividend": {
        "desc": "美股分红 (US_Dividend, 除息日/派息日/每股股息, 2015-03-26至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_us_stock_dividend,
        "path": "us_eq_stock_dividend/all",
        "since_col": "dv.UpdateTime",
        # 同一除息日可有多笔派息 (常规+特别股息 / 分期派发), 窄键会误合并 —— 实测 6 列组合 0 重复
        "merge_key": ["innercode", "bonustype", "exrightdate", "dirdecipubldate", "dividendps", "dividendpayabledate"],
    },
    "us_stock_ipo": {
        "desc": "美股IPO发行与上市 (US_IPOIssue, 发行价/发行量/募资, 2006-07-11至今)",
        "type": "snapshot",
        "chunksize": 150000,
        "sql_fn": _sql_us_stock_ipo,
        "path": "us_eq_stock_ipo/all",
        "since_col": "ip.UpdateTime",
        "merge_key": ["innercode"],
    },
    # -- 公司行为 (group 4065, 1 表; 复权刚需, 与 US_Dividend 配套) --
    "us_stock_cap_events": {
        "desc": "美股资本事件 (US_CapEvents, 拆并股/送红股+调整因子, 2016-10-27至今)",
        "type": "snapshot",
        "chunksize": 150000,
        "sql_fn": _sql_us_stock_cap_events,
        "path": "us_eq_stock_cap_events/all",
        "since_col": "ce.UpdateTime",
        # 同一事件可有多次公告修订 (pubdate 不同, 除权日/调整因子相同) —— 实测 5 列组合 0 重复
        "merge_key": ["innercode", "eventcode", "exdividate", "pubdate", "eventtype"],
    },
    "cm_fut_variety": {
        "desc": "商品期货品种规格 (Fut_FuturesContract, 国内五大交易所)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_cm_fut_variety,
        "path": "cn_cm_fut_variety/all",
    },
    "cm_fut_contract": {
        "desc": "商品期货合约基本信息 (Fut_ContractMain, 国内五大交易所, 真实合约)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_cm_fut_contract,
        "path": "cn_cm_fut_contract/all",
    },
    "cm_fut_quote_1d": {
        "desc": "商品期货全合约日行情 (Fut_DailyQuote, 国内五大交易所, 1992至今)",
        "type": "by_year",
        "chunksize": 300000,
        "sql_fn": _sql_cm_fut_quote_1d,
        "path": "cn_cm_fut_quote_1d/{year}",
    },
    # ── 港股 ──
    "hk_stock_basic": {
        "desc": "港股基本信息 (HK_SecuMain + HK_StockArchives, 含公司概况)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_hk_stock_basic,
        "path": "hk_eq_stock_basicinfo/all",
    },
    "hk_stock_quote_1d": {
        "desc": "港股日行情 (QT_HKDailyQuote, OHLCV, 1980至今)",
        "type": "by_year",
        "sql_fn": _sql_hk_stock_quote_1d,
        "path": "hk_eq_stock_quote_1d/{year}",
        "chunksize": 500000,
    },
    "hk_adj_factor": {
        "desc": "港股复权因子 (HK_AdjustingFactor, 1999至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_hk_adj_factor,
        "path": "hk_eq_stock_adj_factor/all",
    },
    "hk_valuation_1d": {
        "desc": "港股行情指标 (QT_HKDailyQuoteIndex, PE/PB/PS/市值, 2000至今)",
        "type": "by_year",
        "sql_fn": _sql_hk_valuation_1d,
        "path": "hk_eq_stock_valuation_1d/{year}",
        "chunksize": 500000,
    },
    "hk_fin_index": {
        "desc": "港股财务指标 (HK_FinancialIndex, 51字段, 1998至今)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": _sql_hk_fin_index,
        "path": "hk_eq_stock_fininfo/fin_index/{year}",
    },
    "hk_bs": {
        "desc": "港股资产负债表-竖表 (HK_BalanceSheet, 1998至今)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": lambda: _sql_hk_fininfo_vertical("HK_BalanceSheet"),
        "path": "hk_eq_stock_fininfo/bs/{year}",
    },
    "hk_is": {
        "desc": "港股利润分配表-竖表 (HK_IncomeStatement, 1998至今)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": lambda: _sql_hk_fininfo_vertical("HK_IncomeStatement"),
        "path": "hk_eq_stock_fininfo/is/{year}",
    },
    "hk_cf": {
        "desc": "港股现金流量表-竖表 (HK_CashFlowStatement, 1998至今)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": lambda: _sql_hk_fininfo_vertical("HK_CashFlowStatement"),
        "path": "hk_eq_stock_fininfo/cf/{year}",
    },
    "hk_bs_gest": {
        "desc": "港股资产负债表-简表 (HK_BalanceSheetGEST, 跨准则统一, 1997至今)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": lambda: _sql_hk_fininfo_simplified("HK_BalanceSheetGEST"),
        "path": "hk_eq_stock_fininfo/bs_gest/{year}",
    },
    "hk_is_gest": {
        "desc": "港股利润分配表-简表 (HK_IncomeStatementGEST, 跨准则统一, 1997至今)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": lambda: _sql_hk_fininfo_simplified("HK_IncomeStatementGEST"),
        "path": "hk_eq_stock_fininfo/is_gest/{year}",
    },
    "hk_cf_st": {
        "desc": "港股现金流量表-简表 (HK_CashFlowStatementST, 跨准则统一, 1996至今)",
        "type": "by_year",
        "chunksize": 50000,
        "sql_fn": lambda: _sql_hk_fininfo_simplified("HK_CashFlowStatementST"),
        "path": "hk_eq_stock_fininfo/cf_st/{year}",
    },
    "hk_index_basic": {
        "desc": "港股指数基本信息 (SecuMain + HK_SecuMain SecuCategory=4, LEFT JOIN LC_IndexBasicInfo; LC_IndexBasicInfo 不含港股, 主信息源是证券主表)",
        "type": "snapshot",
        "chunksize": 150000,
        "sql_fn": _sql_hk_index_basic,
        "path": "hk_eq_index_basicinfo/all",
        "basicinfo": True,
    },
    "hk_index_quote_1d": {
        "desc": "港股+境外指数日行情 (QT_OSIndexQuote 境外指数专表, 含恒生/国证港股通/标普/MSCI 等; IndexCode 关联 SecuMain<7位 / HK_SecuMain>7位)",
        "type": "by_year",
        "sql_fn": _sql_hk_index_quote_1d,
        "path": "hk_eq_index_quote_1d/{year}",
        "chunksize": 500000,
    },
    "hk_index_members": {
        "desc": "港股指数成分进出 (HK_IndexComponent, 1964-07-31至今, 进出记录格式)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_hk_index_members,
        "path": "hk_eq_index_members/all",
    },
    "hk_industry": {
        "desc": "港股行业分类 (HK_ExgIndustry + HK_IndustryCategory, Standard=100 恒生分类, 含时点 ExcuteDate/CancelDate, 1980至今)",
        "type": "snapshot",
        "chunksize": 300000,
        "sql_fn": _sql_hk_industry,
        "path": "hk_eq_stock_industry/all",
    },
    "hk_stock_dividend": {
        "desc": "港股分红方案明细 (HK_Dividend, 1999至今, 含 CashDividendPSHKD 普通现金/SpecialDividendPSHKD 特别股息分别字段, 用于识别一次性伪高股息陷阱)",
        "type": "snapshot",
        "chunksize": 150000,
        "sql_fn": _sql_hk_stock_dividend,
        "path": "hk_eq_stock_dividend/all",
    },
    "cm_opt_iv": {
        "desc": "商品期权隐含波动率 (Opt_DailyQuote + Opt_OptionContract, 全品种, 2017至今)",
        "type": "by_year",
        "chunksize": 300000,
        "sql_fn": _sql_cm_opt_iv,
        "path": "cn_cm_opt_iv/{year}",
    },
    # ── 龙虎榜 + 大宗交易 + 指数资金流 (multidim_timing 策略 批2) ──
    "stock_capflow_1d": {
        "desc": (
            "个股交易资金流向 (QT_TradingCapitalFlow, A股全市场沪深京, "
            "四档分单展宽, 日频, 2008-09-25至今)"
        ),
        "type": "by_year",
        "sql_fn": _sql_stock_capflow_1d,
        "path": "cn_eq_stock_capflow_1d/{year}",
        "chunksize": 500000,
    },
    "idx_capflow": {
        "desc": "指数资金流动 (Index_CapitalFlow, 沪深300/500/1000/全指, 日频, 2010至今)",
        "type": "by_year",
        "chunksize": 300000,
        "sql_fn": _sql_idx_capflow,
        "path": "cn_eq_index_capflow_1d/{year}",
    },
    "margin_stat_1d": {
        "desc": "融资融券市场日度汇总 (MT_TradingStat, 全市场日度, 2010-03-31至今)",
        "type": "by_year",
        "chunksize": 300000,
        "sql_fn": _sql_margin_stat_1d,
        "path": "cn_eq_stock_margin_stat_1d/{year}",
    },
    "toplist_1d": {
        "desc": "龙虎榜营业部明细 (LC_7PercentChange, A股全市场, 日频, 1997至今)",
        "type": "by_year",
        "sql_fn": _sql_toplist_1d,
        "path": "cn_eq_stock_toplist_1d/{year}",
        "chunksize": 500000,
    },
    # stib_toplist_1d: 已合入 toplist_1d (LEFT JOIN LC_STIBOpTradInfo 增量字段)
    "blocktrade_1d": {
        "desc": "大宗交易成交明细 (LC_BlockTrading, A股全市场, 日频, 2002至今)",
        "type": "by_year",
        "chunksize": 300000,
        "sql_fn": _sql_blocktrade_1d,
        "path": "cn_eq_stock_blocktrade_1d/{year}",
    },
    # NOTE: toplist_attach (CS_StockFluctuAttach) PENDING — 表名未在 gild 字典 API 中定位
    # 需在聚源 Oracle 环境执行 ALL_TAB_COMMENTS 查询后补充
    # 详见: data_pipeline/sources/gild/cn_eq_stock_toplist_attach/README.md
    # (命名规范化: cn_eq_toplist_attach → cn_eq_stock_toplist_attach 于 2026-04-24 align 修复)

    # ── 股指衍生品 (multidim_timing 策略) ──
    "eq_opt_quote_1d": {
        "desc": "ETF/股指期权日行情+合约信息 (Opt_DailyQuote JOIN Opt_OptionContract, 2015至今)",
        "type": "by_year",
        "sql_fn": _sql_eq_opt_quote_1d,
        "path": "cn_eq_opt_quote_1d/{year}",
        "chunksize": 500000,
    },
    "eq_opt_greeks_1d": {
        "desc": "ETF/股指期权每日希腊字母 (Opt_DailyGreeks JOIN Opt_OptionContract, Delta/Gamma/Vega/Theta/Rho, 2015至今)",
        "type": "by_year",
        "sql_fn": _sql_eq_opt_greeks_1d,
        "path": "cn_eq_opt_greeks_1d/{year}",
        "chunksize": 500000,
    },
    "eq_fut_quote_1d": {
        "desc": "股指期货日行情 (Fut_TradingQuote + Fut_ContractMain, CFFEX IF/IH/IC/IM, 2010至今)",
        "type": "by_year",
        "sql_fn": _sql_eq_fut_quote_1d,
        "path": "cn_eq_fut_quote_1d/{year}",
        "chunksize": 200000,
    },
    "eq_fut_member_rank": {
        "desc": "股指期货席位持仓排名前20 (Fut_MemberRankByContract, CFFEX, 多头+空头, 2010至今)",
        "type": "by_year",
        "sql_fn": _sql_eq_fut_member_rank,
        "path": "cn_eq_fut_member_rank/{year}",
        "chunksize": 200000,
    },
    # ── 可转债 (SpecialTradingLayer ConvBondPreConvHandler 数据源) ──
    "bond_convert_basic": {
        "desc": (
            "可转债基本信息 (Bond_ConBDBasicInfo + Bond_Code, 交易所市场, "
            "含到期日/转股期/最新转股价, 全量快照, 1991至今)"
        ),
        "type": "snapshot",
        "chunksize": 150000,
        "sql_fn": _sql_bond_convert_basic,
        "path": "cn_bond_convert/all",
    },
    # ── 债券日度行情 (UnifiedBacktestEngine 个券 mark-to-market) ──────────────
    "bond_exchange_quote_1d": {
        "desc": (
            "交易所债券日度行情 (Bond_ExchangeQuote tid=781, 全市场全历史, "
            "国债/金融债/企业债/地方债等, 不含可转债和回购, 1996至今). "
            "含净价/全价/应计利息/YTM/成交量. 估算 800-1500万行 / 1-2GB"
        ),
        "type": "by_year",
        "sql_fn": _sql_bond_exchange_quote_1d,
        "path": "cn_bond_quote_1d/{year}",
        "chunksize": 500000,
    },
    "bond_convert_quote_1d": {
        "desc": (
            "可转债日度行情 (Bond_ConBDExchangeQuote tid=762, 全市场全历史, "
            "沪深交易所全部可转债含可交债, 1993至今). "
            "含收盘价/转股溢价率/转换价值/正股价. 估算 200-400万行 / 200-400MB"
        ),
        "type": "by_year",
        "sql_fn": _sql_bond_convert_quote_1d,
        "path": "cn_bond_convert_quote_1d/{year}",
        "chunksize": 300000,
    },
    "bond_ib_deriv_1d": {
        "desc": (
            "银行间债券日度衍生行情 (Bond_Deriv tid=2436, SecuMarket=89, 全市场全历史, "
            "国债/政金债/信用债/同业存单等, 1990至今). "
            "含全价收盘价/全价加权价/YTM/修正久期/凸性/基点价值. "
            "估算 3000-6000万行 / 3-8GB zstd (分年度, chunksize=500000)"
        ),
        "type": "by_year",
        "sql_fn": _sql_bond_ib_deriv_1d,
        "path": "cn_bond_ib_deriv_1d/{year}",
        "chunksize": 500000,
    },
    # ── 主营业务构成 (global_pricing_power_v2 策略 — 按地区海外收入) ───────────
    "main_oper_income": {
        "desc": (
            "公司主营业务构成 (LC_MainOperIncome + LC_STIBMainOperIncome, "
            "含按行业/产品/地区三口径收入/成本/毛利率. "
            "Classification=30 为按地区, Project 存地区名称. 1998至今)"
        ),
        "type": "by_year",
        "sql_fn": _sql_main_oper_income,
        "stib_sql_fn": _sql_stib_main_oper_income,
        "path": "cn_eq_stock_main_oper_income/{year}",
        "chunksize": 200000,
        "incr_pub_col": "t.InfoPublDate",
    },
}

# 财务报表/附注内部字段 — 导出时剔除
FININFO_DROP_COLS = {
    "ID", "COMPANYCODE", "XGRQ", "JSID",
    "INFOSOURCE", "INFOSOURCECODE", "BULLETINTYPE",
    "IFCOMPLETE", "ACCOUNTINGSTANDARDS", "IFADJUSTED",
    "Id", "CompanyCode", "XGRQ", "JSID",
    "InfoSource", "InfoSourceCode", "BulletinType",
    "IfComplete", "AccountingStandards", "IfAdjusted",
}

# 基本信息表 SELECT * 后需剔除的内部字段
BASIC_DROP_COLS = {
    "ID", "Id",
    "COMPANYCODE", "CompanyCode",
    "INNERCODE", "InnerCode",
    "INDEXCODE", "IndexCode",
    "XGRQ", "JSID",
    "UPDATETIME", "UpdateTime",
    "INSERTTIME", "InsertTime",
}

# 所有表通用清理 — ID/JSID 等内部管理字段
COMMON_DROP_COLS = {"ID", "Id", "JSID", "XGRQ"}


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


def _post_process(df: pd.DataFrame, dataset: dict) -> pd.DataFrame:
    if dataset.get("fininfo"):
        drop = [c for c in df.columns if c in FININFO_DROP_COLS]
        df = df.drop(columns=drop, errors="ignore")
        if "SecuMarket" in df.columns:
            df["exchange"] = df["SecuMarket"].map({83: "SH", 90: "SZ"})
            df = df.drop(columns=["SecuMarket"])
        elif "SECUMARKET" in df.columns:
            df["exchange"] = df["SECUMARKET"].map({83: "SH", 90: "SZ"})
            df = df.drop(columns=["SECUMARKET"])
    if dataset.get("basicinfo"):
        drop = [c for c in df.columns if c in BASIC_DROP_COLS]
        df = df.drop(columns=drop, errors="ignore")
    else:
        # 所有表通用清理 ID/JSID/XGRQ
        drop = [c for c in df.columns if c in COMMON_DROP_COLS]
        if drop:
            df = df.drop(columns=drop, errors="ignore")
    df.columns = [to_snake_case(c) for c in df.columns]
    # sm.X + fa/sa/ib.* 展开后可能产生重名列，保留第一个（即显式选择的 sm 列）
    if df.columns.duplicated().any():
        df = df.loc[:, ~df.columns.duplicated()]
    return df


def _fetch_stib_df(engine, stib_sql_fn, params: dict, dataset: dict) -> "pd.DataFrame | None":
    """执行 STIB SQL，post_process 后返回 DataFrame；失败返回 None。params 可为 {} 或 {"year": N}。"""
    stib_sql = stib_sql_fn()
    try:
        stib_df = pd.read_sql(stib_sql, engine, params=params if params else None)
    except Exception as e:
        print(f" [STIB] 查询失败: {e}", end="")
        return None
    if len(stib_df) == 0:
        return None
    return _post_process(stib_df, dataset)


def export_snapshot(engine, name, dataset, staging, dry_run=False):
    sql = dataset["sql_fn"]()
    rel_path = dataset["path"] + ".parquet"
    out_path = staging / rel_path

    if dry_run:
        print(f"  [DRY-RUN] SQL:\n{sql[:500]}...")
        return [(rel_path, 0)]

    print(f"  查询中...", end="", flush=True)
    t0 = time.time()
    chunksize = dataset.get("chunksize")

    # 大表流式读写: 内存占用 ≈ 1 chunk, 且对 Oracle 侧分批取数, 不会一次性拉满带宽。
    # 无 stib 合并需求时才走此路 (STIB 需 read-back concat, 见下方非流式分支)。
    if chunksize and not dataset.get("stib_sql_fn"):
        try:
            rows = _save_parquet_chunked(engine, sql, None, dataset, out_path, chunksize)
        except Exception as e:
            print(f" 失败: {e}")
            return []
        print(f" {rows:,} 行 ({time.time()-t0:.1f}s)")
        if rows == 0:
            print(f"  WARNING: 无数据，跳过")
            out_path.unlink(missing_ok=True)
            return []
        size_mb = out_path.stat().st_size / 1024 / 1024
        print(f"  → {rel_path} ({size_mb:.1f} MB)")
        return [(rel_path, rows)]

    try:
        df = pd.read_sql(sql, engine)
    except Exception as e:
        print(f" 失败: {e}")
        return []

    df = _post_process(df, dataset)
    rows = len(df)
    print(f" {rows:,} 行 ({time.time()-t0:.1f}s)")
    if rows == 0:
        print(f"  WARNING: 无数据，跳过")
        return []

    if dataset.get("stib_sql_fn"):
        stib_df = _fetch_stib_df(engine, dataset["stib_sql_fn"], {}, dataset)
        if stib_df is not None and len(stib_df) > 0:
            df = pd.concat([df, stib_df], ignore_index=True)
            rows = len(df)
            print(f"  +{len(stib_df):,} STIB行 → 合计 {rows:,}")

    _save_parquet(df, out_path)
    size_mb = out_path.stat().st_size / 1024 / 1024
    print(f"  → {rel_path} ({size_mb:.1f} MB)")
    return [(rel_path, rows)]


def export_snapshot_incremental(engine, name, dataset, staging, lookback_days, dry_run=False):
    """增量导出 snapshot 数据集: 仅拉 since_col >= SYSDATE-N 的新/改行。

    输出到 <path>/incr.parquet（而非 all.parquet），由本地 gild_merge_incr.py 合并。
    """
    since_col = dataset["since_col"]
    sql = _sql_add_since_filter(dataset["sql_fn"](), since_col, lookback_days)

    base_path = dataset["path"].rsplit("/", 1)[0]  # cn_eq_stock_basicinfo/all → cn_eq_stock_basicinfo
    rel_path = f"{base_path}/incr.parquet"
    out_path = staging / rel_path

    _INCR_META[name] = {
        "schema_version": "raw_incremental_v2",
        "snapshot_incr": True,
        "preserve_pit_versions": bool(dataset.get("pit_col") or dataset.get("ann_date_col")),
        "since_col": since_col,
        "watermark_col": to_snake_case(since_col),
        "pit_col": to_snake_case(dataset.get("pit_col") or dataset.get("ann_date_col")),
        "merge_key": dataset.get("merge_key") or dataset.get("dedup_keys") or [],
        "all_path": dataset["path"] + ".parquet",
    }

    if dry_run:
        print(f"  [DRY-RUN] SQL (snapshot 增量 {lookback_days}天):\n{sql[:600]}...")
        return [(rel_path, 0)]

    print(f"  snapshot 增量查询 (最近 {lookback_days} 天, {since_col})...", end="", flush=True)
    t0 = time.time()
    try:
        df = pd.read_sql(sql, engine)
    except Exception as e:
        print(f" 失败: {e}")
        return []

    df = _post_process(df, dataset)
    rows = len(df)
    print(f" {rows:,} 行 ({time.time()-t0:.1f}s)")
    if rows == 0:
        print(f"  INFO: 无更新记录，跳过")
        return []

    _save_parquet(df, out_path)
    size_mb = out_path.stat().st_size / 1024 / 1024
    print(f"  → {rel_path} ({size_mb:.1f} MB)")
    return [(rel_path, rows)]


def _save_parquet_chunked(engine, sql, params, dataset, out_path, chunksize):
    """流式读取 + 流式写入 parquet，内存占用 ≈ 1 chunk。"""
    import pyarrow as pa
    import pyarrow.parquet as pq

    out_path.parent.mkdir(parents=True, exist_ok=True)
    writer = None
    schema = None
    total_rows = 0
    try:
        for chunk in pd.read_sql(sql, engine, params=params, chunksize=chunksize):
            chunk = _post_process(chunk, dataset)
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
                writer = pq.ParquetWriter(str(out_path), schema, compression="zstd")
            else:
                # 后续 chunk: cast 到固定 schema（处理 null↔double 漂移）
                table = table.cast(schema)
            writer.write_table(table)
            total_rows += len(chunk)
            print(f".", end="", flush=True)
    finally:
        if writer is not None:
            writer.close()
    return total_rows


def _probe_min_year(engine, sql_template):
    """查主表日期列的真实最小年份 —— year_start 不靠猜, 去库里问。

    从 SQL 的 `EXTRACT(YEAR FROM <alias>.<col>) = :year` 反解出别名与列, 再从
    FROM/JOIN 子句找该别名对应的表, 跑一次 `SELECT MIN(col) FROM table`。
    失败 (表不存在 / 解析不出 / 无权限) 一律返回 None 由调用方回退到声明值, 不阻断导出。
    """
    m = re.search(r"EXTRACT\(YEAR FROM ([\w.]+)\)\s*=\s*:year", sql_template)
    if not m or "." not in m.group(1):
        return None
    alias, col = m.group(1).split(".", 1)
    tm = re.search(rf"(?:FROM|JOIN)\s+([\w.]+)\s+{re.escape(alias)}\b", sql_template)
    if not tm:
        return None
    table = tm.group(1)
    try:
        with engine.connect() as conn:
            v = conn.execute(text(f"SELECT MIN({col}) FROM {table}")).scalar()
        return v.year if v is not None else None
    except Exception:
        return None


def export_by_year(engine, name, dataset, staging, year_end, dry_run=False):
    sql_template = dataset["sql_fn"]()
    chunksize = dataset.get("chunksize")
    results = []

    if dry_run:
        print(f"  年份范围: [库实测起点 - {year_end}]")
        print(f"  [DRY-RUN] SQL (per year):\n{sql_template[:500]}...")
        return [(dataset["path"].format(year="YYYY") + ".parquet", 0)]

    # ★ 起点唯一合法来源 = 去库里实测。没有 year_start 配置项, 不猜、不用默认值 ——
    #   任何猜测都会造成静默截断 (2026-09-06 用户裁定)。探测不出来就跳过该数据集。
    year_start = _probe_min_year(engine, sql_template)
    if year_start is None:
        print(f"  ✗ 跳过: 无法从库中探测数据起点 (表不存在 / SQL 解析不出年份列 / 无权限)。"
              f"不猜起点以免静默截断 —— 请检查该数据集的表可用性。")
        return []
    print(f"  年份范围: [{year_start}-{year_end}]  (起点由库实测)")
    empty_streak = 0
    for year in range(year_start, year_end + 1):
        rel_path = dataset["path"].format(year=year) + ".parquet"
        out_path = staging / rel_path

        print(f"  [{year}] ", end="", flush=True)
        t0 = time.time()

        if chunksize:
            # 大表流式读写：内存占用 ≈ chunksize 行
            try:
                rows = _save_parquet_chunked(
                    engine, sql_template, {"year": year}, dataset, out_path, chunksize
                )
            except Exception as e:
                print(f"失败: {e}")
                continue
            if rows == 0:
                print("无数据")
                empty_streak += 1
                if empty_streak > 5 and year > 2000:
                    print(f"  (连续 {empty_streak} 年无数据)")
                continue
            empty_streak = 0
            # chunked 主表写完后，追加 STIB 数据（STIB 体量小，非流式）
            if dataset.get("stib_sql_fn") and year >= 2019:
                stib_df = _fetch_stib_df(engine, dataset["stib_sql_fn"], {"year": year}, dataset)
                if stib_df is not None and len(stib_df) > 0:
                    main_df = pd.read_parquet(out_path)
                    combined = pd.concat([main_df, stib_df], ignore_index=True)
                    _save_parquet(combined, out_path)
                    rows += len(stib_df)
                    print(f"+{len(stib_df):,}STIB", end="", flush=True)
            size_mb = out_path.stat().st_size / 1024 / 1024
            print(f" {rows:,} 行, {size_mb:.1f} MB ({time.time()-t0:.1f}s)")
            results.append((rel_path, rows))
            continue

        try:
            df = pd.read_sql(sql_template, engine, params={"year": year})
        except Exception as e:
            print(f"失败: {e}")
            continue

        if len(df) == 0:
            print("无数据")
            empty_streak += 1
            if empty_streak > 5 and year > 2000:
                print(f"  (连续 {empty_streak} 年无数据)")
            continue
        empty_streak = 0

        df = _post_process(df, dataset)
        # 追加 STIB 数据（科创板 2019-07-22 开板）
        if dataset.get("stib_sql_fn") and year >= 2019:
            stib_df = _fetch_stib_df(engine, dataset["stib_sql_fn"], {"year": year}, dataset)
            if stib_df is not None and len(stib_df) > 0:
                df = pd.concat([df, stib_df], ignore_index=True)
        rows = len(df)
        _save_parquet(df, out_path)
        size_mb = out_path.stat().st_size / 1024 / 1024
        print(f"{rows:,} 行, {size_mb:.1f} MB ({time.time()-t0:.1f}s)")
        results.append((rel_path, rows))
    return results


# 增量导出元数据收集
_INCR_META: dict[str, dict] = {}


def export_incremental(engine, name, dataset, staging, lookback_days, dry_run=False):
    """增量导出 by_year 数据集: 仅取最近 lookback_days 天。

    财报类数据集声明 incr_pub_col (披露日, 如 't.InfoPublDate') 时,
    增量按披露日过滤而非默认的报告期, 避免错过跨年披露的财报。
    """
    sql_template = dataset["sql_fn"]()
    incr_pub_col = dataset.get("incr_pub_col")  # 财报类专用
    result = _sql_to_incremental(sql_template, lookback_days, override_date_expr=incr_pub_col)
    if result is None:
        print(f"  WARNING: 无年份过滤，回退到全量")
        return export_snapshot(engine, name, dataset, staging, dry_run)

    sql, date_col = result
    chunksize = dataset.get("chunksize")
    base_path = dataset["path"].split("{year}")[0].rstrip("/")
    rel_path = f"{base_path}/incr.parquet"
    out_path = staging / rel_path

    watermark_col = to_snake_case(incr_pub_col) if incr_pub_col else date_col
    _INCR_META[name] = {
        "schema_version": "raw_incremental_v2",
        "date_col": date_col,  # legacy: v1 merge 脚本兼容
        "partition_col": dataset.get("partition_col") or dataset.get("biz_date_col") or date_col,
        "biz_date_col": dataset.get("biz_date_col") or dataset.get("partition_col") or date_col,
        "pit_col": dataset.get("pit_col") or dataset.get("ann_date_col") or watermark_col,
        "watermark_col": dataset.get("watermark_col") or watermark_col,
        "merge_key": dataset.get("merge_key") or dataset.get("dedup_keys") or [],
        "path_tmpl": dataset["path"] + ".parquet",
    }

    if dry_run:
        print(f"  [DRY-RUN] SQL (增量 {lookback_days}天):\n{sql[:600]}...")
        return [(rel_path, 0)]

    print(f"  增量查询 (最近 {lookback_days} 天)...", end="", flush=True)
    t0 = time.time()

    if chunksize:
        try:
            rows = _save_parquet_chunked(engine, sql, {}, dataset, out_path, chunksize)
        except Exception as e:
            print(f" 失败: {e}")
            return []
        if rows == 0:
            print(" 无数据")
            return []
        # chunked 主表写完后追加 STIB 增量
        if dataset.get("stib_sql_fn"):
            stib_sql_tmpl = dataset["stib_sql_fn"]()
            stib_result = _sql_to_incremental(stib_sql_tmpl, lookback_days, override_date_expr=incr_pub_col)
            if stib_result:
                stib_sql_incr, _ = stib_result
                stib_df = _fetch_stib_df(engine, lambda: stib_sql_incr, {}, dataset)
                if stib_df is not None and len(stib_df) > 0:
                    main_df = pd.read_parquet(out_path)
                    combined = pd.concat([main_df, stib_df], ignore_index=True)
                    _save_parquet(combined, out_path)
                    rows += len(stib_df)
                    print(f"+{len(stib_df):,}STIB", end="", flush=True)
    else:
        try:
            df = pd.read_sql(sql, engine)
        except Exception as e:
            print(f" 失败: {e}")
            return []
        df = _post_process(df, dataset)
        rows = len(df)
        if rows == 0:
            print(" 无数据")
            return []
        # 非 chunked: 并拉 STIB 增量后一起写
        if dataset.get("stib_sql_fn"):
            stib_sql_tmpl = dataset["stib_sql_fn"]()
            stib_result = _sql_to_incremental(stib_sql_tmpl, lookback_days, override_date_expr=incr_pub_col)
            if stib_result:
                stib_sql_incr, _ = stib_result
                stib_df = _fetch_stib_df(engine, lambda: stib_sql_incr, {}, dataset)
                if stib_df is not None and len(stib_df) > 0:
                    df = pd.concat([df, stib_df], ignore_index=True)
                    rows = len(df)
        _save_parquet(df, out_path)

    size_mb = out_path.stat().st_size / 1024 / 1024
    print(f" {rows:,} 行 ({time.time()-t0:.1f}s)")
    print(f"  → {rel_path} ({size_mb:.1f} MB)")
    return [(rel_path, rows)]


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
    tar_gz_path = output / "gild_export.tar.gz"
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
            part_path = output / f"gild_export.part{i:03d}.bin"
            with open(part_path, "wb") as pf:
                pf.write(chunk)
            print(f"  {part_path.name}: {len(chunk) / 1024 / 1024:.1f} MB")
            parts.append(part_path)
    tar_gz_path.unlink()
    return parts


# =============================================================================
# 口径探测 (--probe)
# =============================================================================
def run_probe(engine, targets, dry_run=False):
    """执行数据集声明的 probe_fn 探测 SQL, 结果直接打印 stdout —— 不落 parquet, 不分片。

    用途: 数据字典未收录 / 口径不明的新表, 在正式全量导出前把取值域、时间覆盖、
    行数量级摸清。结果是几十行文本, 用户直接从终端复制回 AQH, 省掉一整轮邮件搬运。
    """
    probed = 0
    for key in targets:
        ds = DATASETS[key]
        probe_fn = ds.get("probe_fn")
        if not probe_fn:
            continue
        probed += 1
        for title, sql in probe_fn():
            print(f"\n{'=' * 70}")
            print(f"[{key}] {title}")
            print("=" * 70)
            if dry_run:
                print(sql.strip())
                continue
            t0 = time.time()
            try:
                df = pd.read_sql(text(sql), engine)
            except Exception as e:
                print(f"  FAILED: {type(e).__name__}: {e}")
                continue
            print(df.to_string(max_rows=300, index=False))
            print(f"  ({len(df)} 行, {time.time() - t0:.1f}s)")
    if probed == 0:
        print("\n无可探测数据集 (目标数据集均未声明 probe_fn)")
        print("可探测: " + ", ".join(k for k, d in DATASETS.items() if d.get("probe_fn")))


# =============================================================================
# 主流程
# =============================================================================
def main():
    parser = argparse.ArgumentParser(description="聚源数据库一键导出")
    parser.add_argument("--list", action="store_true", help="列出可用数据集")
    parser.add_argument("--only", nargs="+", help="仅导出指定数据集")
    parser.add_argument("--exclude", nargs="+", help="排除指定数据集")
    parser.add_argument("--max-mb", type=int, default=MAX_MB)
    parser.add_argument("--year-end", type=int, default=YEAR_END)
    parser.add_argument("--dry-run", action="store_true", help="仅打印 SQL")
    parser.add_argument("--probe", action="store_true",
                        help="口径探测: 跑数据集的 probe_fn 并把结果打印到终端 (不落盘/不分片), "
                             "用于字典未收录的新表在全量导出前摸清取值域与体积")
    parser.add_argument("--incremental", "-i", type=int, nargs="?", const=10,
                        default=None, metavar="DAYS",
                        help="增量模式: 仅导出最近 N 天 (默认 10)")
    parser.add_argument("--conn-str", default=None,
                        help="Oracle 连接串 (最高优先级; 否则读配置文件/环境变量)")
    parser.add_argument("--config", default=None, metavar="PATH",
                        help=f"凭据配置文件路径 (默认找脚本同目录/当前目录的 {CONFIG_FILE_NAME})")
    args = parser.parse_args()

    if args.list:
        print("\n可用数据集:\n")
        for key, ds in DATASETS.items():
            print(f"  {key:20s} {ds['desc']}")
        return

    targets = list(DATASETS.keys())
    if args.only:
        targets = [k for k in args.only if k in DATASETS]
        invalid = [k for k in args.only if k not in DATASETS]
        if invalid:
            print(f"WARNING: 未知数据集 {invalid}")
    if args.exclude:
        targets = [k for k in targets if k not in args.exclude]

    if args.probe:
        probe_engine = None
        if not args.dry_run:
            probe_engine = create_engine(
                resolve_conn_str(args.conn_str, args.config), pool_size=1)
            with probe_engine.connect() as conn:
                conn.execute(text("SELECT 1 FROM DUAL"))
            print("[Oracle] 已连接 (探测模式: 只读查询, 不写 staging)")
        run_probe(probe_engine, targets, dry_run=args.dry_run)
        return

    max_bytes = args.max_mb * 1024 * 1024

    is_incr = args.incremental is not None
    print("=" * 60)
    print(f"聚源数据库导出")
    print(f"  数据集: {', '.join(targets)}")
    if is_incr:
        print(f"  模式: 增量 (最近 {args.incremental} 天)")
    else:
        print(f"  年份: 起点由库实测 (无 year_start 配置) - {args.year_end}")
    print(f"  分片: {args.max_mb} MB")
    print("=" * 60)

    # 先解析凭据再清 staging: 凭据缺失时直接退出, 不破坏上一轮 staging 产物
    conn_str = None if args.dry_run else resolve_conn_str(args.conn_str, args.config)

    if STAGING_DIR.exists():
        shutil.rmtree(STAGING_DIR)
    STAGING_DIR.mkdir(parents=True)

    if not args.dry_run:
        engine = create_engine(conn_str, pool_size=1)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM DUAL"))
        print(f"[Oracle] 已连接")
    else:
        engine = None
        print("[DRY-RUN 模式]")

    all_results = []
    failed = []
    for key in targets:
        ds = DATASETS[key]
        print(f"\n{'─'*50}")
        print(f"[{key}] {ds['desc']}")
        try:
            if is_incr and ds["type"] == "by_year":
                results = export_incremental(engine, key, ds, STAGING_DIR,
                                             args.incremental, args.dry_run)
            elif is_incr and ds["type"] == "snapshot" and ds.get("since_col"):
                results = export_snapshot_incremental(engine, key, ds, STAGING_DIR,
                                                      args.incremental, args.dry_run)
            elif ds["type"] == "snapshot":
                results = export_snapshot(engine, key, ds, STAGING_DIR, args.dry_run)
            elif ds["type"] == "by_year":
                results = export_by_year(engine, key, ds, STAGING_DIR,
                                         args.year_end, args.dry_run)
            else:
                continue
            all_results.extend(results)
        except Exception as e:
            print(f"  ERROR: {e}")
            traceback.print_exc()
            failed.append(key)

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

    parts = package_and_split(STAGING_DIR, OUTPUT_DIR, max_bytes)

    print(f"\n{'='*60}")
    print(f"导出完成!")
    total_pkg = sum(p.stat().st_size for p in parts)
    print(f"  压缩包: {len(parts)} 个, 共 {total_pkg / 1024 / 1024:.1f} MB")
    print(f"\n输出: {OUTPUT_DIR}/")
    for p in parts:
        print(f"  {p.name} ({p.stat().st_size / 1024 / 1024:.1f} MB)")
    if failed:
        print(f"\n⚠ 失败: {failed}")
    print(f"\n请将上述文件逐个邮件发送。")

    shutil.rmtree(STAGING_DIR)


if __name__ == "__main__":
    main()
