#!/usr/bin/env python3
"""朝阳永续 (GoGoal) 数据库一键导出脚本（自包含，单文件部署）。

> AQH 内置 (2026-05-12 从 AlchemistAutoQuant 物理迁移)
> 配套位置: agent/plugins/common/auto-data/skills/gogoal/scripts/gogoal_export.py
> 本机导入侧: agent/plugins/common/auto-data/skills/gogoal/scripts/{gogoal_import,gogoal_merge_incr,validate_import}.py
> 远端导出 → 邮件搬运 tar.gz → AQH 本地 gogoal_import → .data/raw/gogoal/

将此文件复制到 GoGoal Oracle RAC (10.70.13.27-29) 可达的环境中执行 (非 AQH 本机)。
Oracle → parquet (zstd) → tar.gz → ≤48MB 分片 → 邮件搬运。

依赖 (仅在远端 Oracle 服务器侧): pip install oracledb sqlalchemy pandas pyarrow

用法:
    python3 gogoal_export.py --list
    python3 gogoal_export.py --only consensus consensus_roll report
    python3 gogoal_export.py --only consensus --year-start 2015
    python3 gogoal_export.py --dry-run --only consensus
    python3 gogoal_export.py --max-mb 40

    # 增量模式 — 仅导出最近 N 天:
    python3 gogoal_export.py -i 30 --only consensus_roll
    python3 gogoal_export.py --incremental 15
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tarfile
import time
import traceback
from datetime import datetime
from pathlib import Path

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
ORACLE_CLIENT_DIR = None
if _HAS_ORACLE:
    oracledb.init_oracle_client(config_dir=ORACLE_CLIENT_DIR)

CONN_STR = (
    "oracle+oracledb://GOGOAL2:Gogoal2_12345$@"
    "(DESCRIPTION=(ADDRESS_LIST="
    "(ADDRESS=(PROTOCOL=TCP)(HOST=10.70.13.30)(PORT=1521)))"
    "(CONNECT_DATA=(SERVICE_NAME=hqdbadg)))"
)

YEAR_START = 2005
YEAR_END = datetime.now().year + 1

OUTPUT_DIR = Path("./gogoal_packages")
STAGING_DIR = Path("./gogoal_staging")
MAX_MB = 48
_INCR_META: dict[str, dict] = {}

# 所有表共有的系统列。
#
# GoGoal 的 entrytime/updatetime/tmstamp 是 PIT 可见性与增量合并的关键元数据。
# 历史版本曾默认丢弃这些列，导致报告/调整类因子无法复原旧 SQL 的
# ENTRYTIME 过滤。新版默认保留系统列；如个别静态表确认无用，可在
# 数据导入或 matrix 构建阶段显式裁剪。
SYSTEM_COLS = {"id", "entrytime", "updatetime", "tmstamp"}

# =============================================================================
# 工具函数
# =============================================================================

def _md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sizeof_fmt(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num) < 1024:
            return f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} TB"


def _build_year_sql(table: str, date_col: str, year: int) -> str:
    return f"SELECT * FROM {table} WHERE EXTRACT(YEAR FROM {date_col}) = :year ORDER BY {date_col}"


def _build_snapshot_sql(table: str) -> str:
    return f"SELECT * FROM {table}"


def _build_incremental_sql(table: str, date_col: str, days: int) -> str:
    return f"SELECT * FROM {table} WHERE {date_col} >= TRUNC(SYSDATE) - {days} ORDER BY {date_col}"


# =============================================================================
# DATASETS 注册
# =============================================================================
DATASETS: dict[str, dict] = {
    # ─── 一致预期 (核心) ─────────────────────────────────────────────
    "consensus": {
        "desc": "个股一致预期数据 (con_forecast_stk, 按年度+预测年拆分)",
        "type": "by_year",
        "table": "con_forecast_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
        "year_start": 2005,
    },
    "consensus_roll": {
        "desc": "个股一致预期滚动TTM (con_forecast_roll_stk, = MKT forecast源)",
        "type": "by_year",
        "table": "con_forecast_roll_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date"],
        "year_start": 2005,
    },
    "consensus_rating": {
        "desc": "个股一致预期评级 (con_rating_stk)",
        "type": "by_year",
        "table": "con_rating_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
        "year_start": 2005,
    },
    "consensus_target_price": {
        "desc": "个股一致预期目标价 (con_target_price_stk)",
        "type": "by_year",
        "table": "con_target_price_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
        "year_start": 2010,
    },
    "consensus_idx": {
        "desc": "指数一致预期数据 (con_forecast_idx)",
        "type": "by_year",
        "table": "con_forecast_idx",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
        "year_start": 2005,
    },
    "consensus_roll_idx": {
        "desc": "指数一致预期滚动 (con_forecast_roll_idx)",
        "type": "by_year",
        "table": "con_forecast_roll_idx",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date"],
        "year_start": 2005,
    },
    # ─── 卖方预测 ─────────────────────────────────────────────────────
    "report": {
        "desc": "卖方预测数据 (rpt_forecast_stk, 含EPS/PE/评级/目标价)",
        "type": "by_year",
        "table": "rpt_forecast_stk",
        "date_col": "create_date",
        "path": "{year}",
        "dedup_keys": ["report_id", "report_year", "report_quarter"],
        "preserve_system_cols": ["id", "entrytime", "updatetime", "tmstamp"],
        "year_start": 2003,
    },
    "rating_adjust": {
        "desc": "报告评级调整 (rpt_rating_adjust)",
        "type": "by_year",
        "table": "rpt_rating_adjust",
        "date_col": "current_create_date",
        "path": "{year}",
        "dedup_keys": ["report_id"],
        "year_start": 2003,
    },
    "earnings_adjust": {
        "desc": "报告盈利预测调整 (rpt_earnings_adjust)",
        "type": "by_year",
        "table": "rpt_earnings_adjust",
        "date_col": "current_create_date",
        "path": "{year}",
        "dedup_keys": ["report_id", "report_year", "previous_create_date"],
        "preserve_system_cols": ["id", "entrytime", "updatetime", "tmstamp"],
        "year_start": 2003,
    },
    "target_price_adjust": {
        "desc": "报告目标价调整 (rpt_target_price_adjust)",
        "type": "by_year",
        "table": "rpt_target_price_adjust",
        "date_col": "current_create_date",
        "path": "{year}",
        "dedup_keys": ["report_id"],
        "year_start": 2003,
    },
    "report_author": {
        "desc": "研报与研究员对应 (rpt_report_author)",
        "type": "snapshot",
        "table": "rpt_report_author",
        "path": "all",
    },
    "report_capital": {
        "desc": "报告股本 (rpt_report_capital)",
        "type": "by_year",
        "table": "rpt_report_capital",
        "date_col": "create_date",
        "path": "{year}",
        "dedup_keys": ["report_id"],
        "year_start": 2003,
    },
    "report_event": {
        "desc": "报告事件提示 (rpt_report_event)",
        "type": "by_year",
        "table": "rpt_report_event",
        "date_col": "create_date",
        "path": "{year}",
        "dedup_keys": ["report_id"],
        "year_start": 2003,
    },
    "rating_compare": {
        "desc": "卖方评级对照表 (rpt_rating_compare)",
        "type": "snapshot",
        "table": "rpt_rating_compare",
        "path": "all",
    },
    "gogoal_rating": {
        "desc": "Go-Goal评级表 (rpt_gogoal_rating)",
        "type": "snapshot",
        "table": "rpt_gogoal_rating",
        "path": "all",
    },
    "report_type": {
        "desc": "报告分类表 (rpt_report_type)",
        "type": "snapshot",
        "table": "rpt_report_type",
        "path": "all",
    },
    "report_reliability": {
        "desc": "非个股报告可信度 (rpt_report_reliability)",
        "type": "snapshot",
        "table": "rpt_report_reliability",
        "path": "all",
    },
    "new_fortune_author": {
        "desc": "新财富研究员 (der_new_fortune_author)",
        "type": "snapshot",
        "table": "der_new_fortune_author",
        "path": "all",
    },
    "crystalball_author": {
        "desc": "水晶球奖研究员 (der_crystalball_author)",
        "type": "snapshot",
        "table": "der_crystalball_author",
        "path": "all",
    },
    # ─── 基础数据 (快照) ──────────────────────────────────────────────
    "stk_info": {
        "desc": "股票基础信息 (bas_stk_information)",
        "type": "snapshot",
        "table": "bas_stk_information",
        "path": "all",
    },
    "organ_info": {
        "desc": "机构信息 (rpt_organ_information)",
        "type": "snapshot",
        "table": "rpt_organ_information",
        "path": "all",
    },
    "author_info": {
        "desc": "研究员信息 (rpt_author_information)",
        "type": "snapshot",
        "table": "rpt_author_information",
        "path": "all",
    },
    "trade_date": {
        "desc": "交易日期表 (qt_trade_date)",
        "type": "snapshot",
        "table": "qt_trade_date",
        "path": "all",
    },
    # ─── 基础数据 (时序) ────────────────────────────────────────────────
    "stk_daily": {
        "desc": "股票历史行情日频 (qt_stk_daily)",
        "type": "by_year",
        "table": "qt_stk_daily",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
        "year_start": 1990,
    },
    "perf_forecast": {
        "desc": "业绩预告 (fin_performance_forecast)",
        "type": "by_year",
        "table": "fin_performance_forecast",
        "date_col": "declare_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "declare_date"],
        "year_start": 2003,
    },
    "perf_express": {
        "desc": "业绩快报 (fin_performance_express)",
        "type": "by_year",
        "table": "fin_performance_express",
        "date_col": "declare_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "declare_date"],
        "year_start": 2003,
    },
    "fin_main": {
        "desc": "主要财务数据 (fin_main_indicators)",
        "type": "by_year",
        "table": "fin_main_indicators",
        "date_col": "declare_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "declare_date"],
        "year_start": 2003,
    },
    "idx_constituents": {
        "desc": "指数成分股 (qt_idx_constituents)",
        "type": "by_year",
        "table": "qt_idx_constituents",
        "date_col": "into_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "into_date"],
        "year_start": 2000,
    },
    "indus_categories": {
        "desc": "行业分类标准 (qt_indus_categories)",
        "type": "snapshot",
        "table": "qt_indus_categories",
        "path": "all",
    },
    "indus_constituents": {
        "desc": "行业成分股 (qt_indus_constituents)",
        "type": "by_year",
        "table": "qt_indus_constituents",
        "date_col": "into_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "into_date"],
        "year_start": 2000,
    },
    "cap_structure": {
        "desc": "公司股本结构 (bas_comp_capstructure)",
        "type": "by_year",
        "table": "bas_comp_capstructure",
        "date_col": "declare_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "declare_date"],
        "year_start": 1990,
    },
    "distribution": {
        "desc": "股票分配历史 (bas_stk_hisdistribution)",
        "type": "by_year",
        "table": "bas_stk_hisdistribution",
        "date_col": "declare_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "declare_date"],
        "year_start": 1990,
    },
    "risk_perf": {
        "desc": "业绩风险标签 (fin_stk_risk_perf)",
        "type": "by_year",
        "table": "fin_stk_risk_perf",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
        "year_start": 2010,
    },
    "risk_mgmt": {
        "desc": "经营风险标签 (fin_stk_risk_mgmt)",
        "type": "by_year",
        "table": "fin_stk_risk_mgmt",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
        "year_start": 2010,
    },
    "risk_ann": {
        "desc": "公告风险标签 (fin_stk_risk_ann)",
        "type": "by_year",
        "table": "fin_stk_risk_ann",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
        "year_start": 2010,
    },
    "risk_dflt": {
        "desc": "违约风险标签 (fin_stk_risk_dflt)",
        "type": "by_year",
        "table": "fin_stk_risk_dflt",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
        "year_start": 2010,
    },
    "risk_delisting": {
        "desc": "退市风险标签 (fin_stk_risk_delisting)",
        "type": "by_year",
        "table": "fin_stk_risk_delisting",
        "date_col": "trade_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "trade_date"],
        "year_start": 2010,
    },
    # ─── 衍生库: 情绪-个股 ──────────────────────────────────────────
    "sentiment_conf": {"desc": "个股市场信心 (der_conf_stk)", "type": "by_year", "table": "der_conf_stk", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_focus": {"desc": "个股市场关注度 (der_focus_stk)", "type": "by_year", "table": "der_focus_stk", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_diver": {"desc": "个股市场分歧度 (der_diver_stk)", "type": "by_year", "table": "der_diver_stk", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev": {"desc": "个股一致预期标准差和偏离度 (der_con_dev_stk)", "type": "by_year", "table": "der_con_dev_stk", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev_roll": {"desc": "个股一致预期标准差和偏离度-滚动 (der_con_dev_roll_stk)", "type": "by_year", "table": "der_con_dev_roll_stk", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    # ─── 衍生库: 情绪-指数 ──────────────────────────────────────────
    "sentiment_conf_idx": {"desc": "指数市场信心 (der_conf_idx)", "type": "by_year", "table": "der_conf_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_focus_idx": {"desc": "指数市场关注度 (der_focus_idx)", "type": "by_year", "table": "der_focus_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_organ_focus_idx": {"desc": "指数分机构关注度 (der_organ_focus_idx)", "type": "by_year", "table": "der_organ_focus_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_diver_idx": {"desc": "指数市场分歧度 (der_diver_idx)", "type": "by_year", "table": "der_diver_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev_idx": {"desc": "指数一致预期标准差和偏离度 (der_con_dev_idx)", "type": "by_year", "table": "der_con_dev_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev_roll_idx": {"desc": "指数一致预期标准差和偏离度-滚动 (der_con_dev_roll_idx)", "type": "by_year", "table": "der_con_dev_roll_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_adjust_speed_idx": {"desc": "指数调整速度和广度 (der_adjust_speed_idx)", "type": "by_year", "table": "der_adjust_speed_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_rating_strength_idx": {"desc": "指数一致预期评级强度 (der_rating_strength_idx)", "type": "by_year", "table": "der_rating_strength_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_const_adjust_idx": {"desc": "指数成分股盈利预测调整 (der_const_adjust_idx)", "type": "by_year", "table": "der_const_adjust_idx", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    # ─── 衍生库: 情绪-行业 (4分类×9指标=36表) ─────────────────────────
    "sentiment_conf_sw": {"desc": "申万行业市场信心 (der_conf_sw)", "type": "by_year", "table": "der_conf_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_conf_gics": {"desc": "GICS行业市场信心 (der_conf_gics)", "type": "by_year", "table": "der_conf_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_conf_cicc": {"desc": "中金行业市场信心 (der_conf_cicc)", "type": "by_year", "table": "der_conf_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_conf_citic": {"desc": "中信行业市场信心 (der_conf_citic)", "type": "by_year", "table": "der_conf_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_focus_sw": {"desc": "申万行业市场关注度 (der_focus_sw)", "type": "by_year", "table": "der_focus_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_focus_gics": {"desc": "GICS行业市场关注度 (der_focus_gics)", "type": "by_year", "table": "der_focus_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_focus_cicc": {"desc": "中金行业市场关注度 (der_focus_cicc)", "type": "by_year", "table": "der_focus_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_focus_citic": {"desc": "中信行业市场关注度 (der_focus_citic)", "type": "by_year", "table": "der_focus_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_organ_focus_sw": {"desc": "申万行业分机构关注度 (der_organ_focus_sw)", "type": "by_year", "table": "der_organ_focus_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_organ_focus_gics": {"desc": "GICS行业分机构关注度 (der_organ_focus_gics)", "type": "by_year", "table": "der_organ_focus_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_organ_focus_cicc": {"desc": "中金行业分机构关注度 (der_organ_focus_cicc)", "type": "by_year", "table": "der_organ_focus_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_organ_focus_citic": {"desc": "中信行业分机构关注度 (der_organ_focus_citic)", "type": "by_year", "table": "der_organ_focus_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_diver_sw": {"desc": "申万行业市场分歧度 (der_diver_sw)", "type": "by_year", "table": "der_diver_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_diver_gics": {"desc": "GICS行业市场分歧度 (der_diver_gics)", "type": "by_year", "table": "der_diver_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_diver_cicc": {"desc": "中金行业市场分歧度 (der_diver_cicc)", "type": "by_year", "table": "der_diver_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_diver_citic": {"desc": "中信行业市场分歧度 (der_diver_citic)", "type": "by_year", "table": "der_diver_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev_sw": {"desc": "申万行业标准差和偏离度 (der_con_dev_sw)", "type": "by_year", "table": "der_con_dev_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev_gics": {"desc": "GICS行业标准差和偏离度 (der_con_dev_gics)", "type": "by_year", "table": "der_con_dev_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev_cicc": {"desc": "中金行业标准差和偏离度 (der_con_dev_cicc)", "type": "by_year", "table": "der_con_dev_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev_citic": {"desc": "中信行业标准差和偏离度 (der_con_dev_citic)", "type": "by_year", "table": "der_con_dev_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev_roll_sw": {"desc": "申万行业标准差和偏离度-滚动 (der_con_dev_roll_sw)", "type": "by_year", "table": "der_con_dev_roll_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev_roll_gics": {"desc": "GICS行业标准差和偏离度-滚动 (der_con_dev_roll_gics)", "type": "by_year", "table": "der_con_dev_roll_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev_roll_cicc": {"desc": "中金行业标准差和偏离度-滚动 (der_con_dev_roll_cicc)", "type": "by_year", "table": "der_con_dev_roll_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_con_dev_roll_citic": {"desc": "中信行业标准差和偏离度-滚动 (der_con_dev_roll_citic)", "type": "by_year", "table": "der_con_dev_roll_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_adjust_speed_sw": {"desc": "申万行业调整速度和广度 (der_adjust_speed_sw)", "type": "by_year", "table": "der_adjust_speed_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_adjust_speed_gics": {"desc": "GICS行业调整速度和广度 (der_adjust_speed_gics)", "type": "by_year", "table": "der_adjust_speed_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_adjust_speed_cicc": {"desc": "中金行业调整速度和广度 (der_adjust_speed_cicc)", "type": "by_year", "table": "der_adjust_speed_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_adjust_speed_citic": {"desc": "中信行业调整速度和广度 (der_adjust_speed_citic)", "type": "by_year", "table": "der_adjust_speed_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_rating_strength_sw": {"desc": "申万行业一致预期评级强度 (der_rating_strength_sw)", "type": "by_year", "table": "der_rating_strength_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_rating_strength_gics": {"desc": "GICS行业一致预期评级强度 (der_rating_strength_gics)", "type": "by_year", "table": "der_rating_strength_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_rating_strength_cicc": {"desc": "中金行业一致预期评级强度 (der_rating_strength_cicc)", "type": "by_year", "table": "der_rating_strength_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_rating_strength_citic": {"desc": "中信行业一致预期评级强度 (der_rating_strength_citic)", "type": "by_year", "table": "der_rating_strength_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_const_adjust_sw": {"desc": "申万行业成分股盈利预测调整 (der_const_adjust_sw)", "type": "by_year", "table": "der_const_adjust_sw", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_const_adjust_gics": {"desc": "GICS行业成分股盈利预测调整 (der_const_adjust_gics)", "type": "by_year", "table": "der_const_adjust_gics", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_const_adjust_cicc": {"desc": "中金行业成分股盈利预测调整 (der_const_adjust_cicc)", "type": "by_year", "table": "der_const_adjust_cicc", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "sentiment_const_adjust_citic": {"desc": "中信行业成分股盈利预测调整 (der_const_adjust_citic)", "type": "by_year", "table": "der_const_adjust_citic", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    # ─── 衍生库: 统计类 ──────────────────────────────────────────────
    "stat_forecast_rank": {"desc": "个股一致预期数据同业位序 (der_forecast_rank)", "type": "by_year", "table": "der_forecast_rank", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "stat_rating_strength_rank": {"desc": "个股一致预期评级强度同业位序 (der_rating_strength_rank)", "type": "by_year", "table": "der_rating_strength_rank", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "stat_forecast_roll_rank": {"desc": "个股一致预期数据同业位序-滚动 (der_forecast_roll_rank)", "type": "by_year", "table": "der_forecast_roll_rank", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "stat_forecast_adjust_num": {"desc": "个股一致预期数据调整报告数 (der_forecast_adjust_num)", "type": "by_year", "table": "der_forecast_adjust_num", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "stat_rating_adjust_num": {"desc": "个股一致预期评级调整报告数 (der_rating_adjust_num)", "type": "by_year", "table": "der_rating_adjust_num", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "stat_report_extre": {"desc": "个股报告预测数据极值 (der_report_extre)", "type": "by_year", "table": "der_report_extre", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "stat_report_num": {"desc": "个股报告数量统计 (der_report_num)", "type": "by_year", "table": "der_report_num", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    # ─── 衍生库: 超预期 ──────────────────────────────────────────────
    "prob_excess": {"desc": "可能超预期信息提示 (der_prob_excess_stock)", "type": "by_year", "table": "der_prob_excess_stock", "date_col": "declare_date", "path": "{year}", "dedup_keys": ["stock_code", "declare_date"], "year_start": 2005},
    "prob_below": {"desc": "可能低预期信息提示 (der_prob_below_stock)", "type": "by_year", "table": "der_prob_below_stock", "date_col": "declare_date", "path": "{year}", "dedup_keys": ["stock_code", "declare_date"], "year_start": 2005},
    # ─── 衍生库: 核心机构+研究员 ──────────────────────────────────────
    "organ_forecast": {"desc": "核心机构指数/行业预期 (der_organ_forecast)", "type": "by_year", "table": "der_organ_forecast", "date_col": "con_date", "path": "{year}", "dedup_keys": ["stock_code", "con_date"], "year_start": 2005},
    "author_acc_eval": {"desc": "研究员准确度评价 (der_author_acc_eval)", "type": "snapshot", "table": "der_author_acc_eval", "path": "all"},
    "author_rating_eval": {"desc": "研究员评级回报评价 (der_author_rating_eval)", "type": "snapshot", "table": "der_author_rating_eval", "path": "all"},
    "author_honor": {"desc": "研究员荣誉明细 (der_author_honor)", "type": "snapshot", "table": "der_author_honor", "path": "all"},
    "core_author": {"desc": "核心研究员 (der_core_author)", "type": "snapshot", "table": "der_core_author", "path": "all"},
    # ─── 因子库 ───────────────────────────────────────────────────────
    "factor_profit": {
        "desc": "盈利因子 (t_factor_profit_stk)",
        "type": "by_year",
        "table": "t_factor_profit_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
        "year_start": 2005,
    },
    "factor_growth": {
        "desc": "成长因子 (t_factor_growth_stk)",
        "type": "by_year",
        "table": "t_factor_growth_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
        "year_start": 2005,
    },
    "factor_value": {
        "desc": "估值因子 (t_factor_value_stk)",
        "type": "by_year",
        "table": "t_factor_value_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
        "year_start": 2005,
    },
    "factor_emotion": {
        "desc": "情绪因子 (t_factor_emotion_stk)",
        "type": "by_year",
        "table": "t_factor_emotion_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
        "year_start": 2005,
    },
    "factor_scale": {
        "desc": "规模因子 (t_factor_scale_stk)",
        "type": "by_year",
        "table": "t_factor_scale_stk",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date", "con_year"],
        "year_start": 2005,
    },
    "factor_score": {
        "desc": "确定性因子/个股评分 (T_Api_Stock_Score)",
        "type": "by_year",
        "table": "T_Api_Stock_Score",
        "date_col": "con_date",
        "path": "{year}",
        "dedup_keys": ["stock_code", "con_date"],
        "year_start": 2015,
    },
    # ─── 超预期/统计 ──────────────────────────────────────────────────
    "excess": {
        "desc": "业绩超预期统计 (der_excess_stock, PIT: appraisal_date)",
        "type": "by_year",
        "table": "der_excess_stock",
        "date_col": "appraisal_date",  # 评估生效日 (含实际+预测), 用作 PIT 切片
                                       # 该表 DDL 字段: declare_date(申报日, NULL when IS_PREDICTION=1)
                                       #             / appraisal_date(评估日, 一直有值)
                                       #             / entrytime/updatetime(系统时间, 不用)
        "path": "{year}",
        "dedup_keys": ["id"],  # 表主键 ID (NUMBER), 天然唯一
        "year_start": 2005,
    },
}


def _set_dedup_keys(names: list[str], keys: list[str]) -> None:
    """Patch DATASETS merge keys for DQ and incremental merge manifests."""
    for name in names:
        if name in DATASETS:
            DATASETS[name]["dedup_keys"] = list(keys)


# GoGoal derived tables are often multi-dimensional. The historical default
# stock_code/con_date key is too narrow and can collapse valid rows during
# incremental merge; DQ also reports those valid dimensions as duplicates.
_set_dedup_keys(["consensus_rating", "consensus_target_price"], ["stock_code", "con_date"])
_set_dedup_keys(["rating_adjust", "target_price_adjust"], ["report_id", "previous_create_date"])
_set_dedup_keys(["report_capital"], ["report_id", "report_year"])
_set_dedup_keys(["cap_structure"], ["stock_code", "declare_date", "chg_startdate", "chg_type"])
_set_dedup_keys(
    ["distribution"],
    ["stock_code", "declare_date", "distri_year", "distridate_type", "distri_type", "object_type", "scheme_type", "spedistri_number"],
)
_set_dedup_keys(["fin_main"], ["stock_code", "report_year", "report_quarter", "report_type", "declare_date"])
_set_dedup_keys(
    ["idx_constituents"],
    ["index_code", "stock_code", "into_date", "out_date", "first_entrydate", "is_valid", "use_status"],
)
_set_dedup_keys(
    ["indus_constituents"],
    ["stock_code", "industry_code", "standard_code", "into_date", "out_date", "use_status"],
)
_set_dedup_keys(["perf_express"], ["stock_code", "declare_date", "report_year", "report_period"])
_set_dedup_keys(["perf_forecast"], ["stock_code", "declare_date", "report_year", "report_period", "announce_type"])
_set_dedup_keys(
    ["prob_below", "prob_excess"],
    ["stock_code", "declare_date", "report_year", "report_quarter", "information_code", "information_description"],
)
_set_dedup_keys(
    ["risk_ann"],
    ["stock_code", "trade_date", "report_date", "label_code", "title", "ann_type", "event_type"],
)
_set_dedup_keys(
    ["risk_delisting"],
    ["stock_code", "trade_date", "report_date", "label_code", "change_reason", "notice_type", "audit_opinions"],
)
_set_dedup_keys(["risk_dflt", "risk_mgmt", "risk_perf"], ["stock_code", "trade_date", "report_date", "label_code"])

_set_dedup_keys(
    ["sentiment_conf", "sentiment_diver", "sentiment_con_dev",
     "stat_forecast_adjust_num", "stat_forecast_rank", "stat_report_extre"],
    ["stock_code", "con_date", "con_year"],
)
_set_dedup_keys(
    ["sentiment_focus", "sentiment_con_dev_roll",
     "stat_forecast_roll_rank", "stat_rating_adjust_num", "stat_rating_strength_rank", "stat_report_num"],
    ["stock_code", "con_date"],
)
_set_dedup_keys(
    ["sentiment_adjust_speed_idx", "sentiment_con_dev_idx", "sentiment_conf_idx",
     "sentiment_const_adjust_idx", "sentiment_diver_idx"],
    ["index_code", "con_date", "con_year"],
)
_set_dedup_keys(
    ["sentiment_focus_idx", "sentiment_rating_strength_idx", "sentiment_con_dev_roll_idx"],
    ["index_code", "con_date"],
)
_set_dedup_keys(["sentiment_organ_focus_idx"], ["index_code", "organ_id", "con_date"])

_set_dedup_keys(
    ["sentiment_con_dev_citic", "sentiment_con_dev_gics", "sentiment_con_dev_cicc", "sentiment_con_dev_sw",
     "sentiment_conf_citic", "sentiment_conf_gics", "sentiment_conf_cicc", "sentiment_conf_sw",
     "sentiment_const_adjust_citic", "sentiment_const_adjust_gics", "sentiment_const_adjust_cicc", "sentiment_const_adjust_sw"],
    ["industry_code", "industry_level", "index_code", "con_date", "con_year"],
)
_set_dedup_keys(
    ["sentiment_con_dev_roll_citic", "sentiment_con_dev_roll_gics",
     "sentiment_con_dev_roll_cicc", "sentiment_con_dev_roll_sw"],
    ["industry_code", "industry_level", "index_code", "con_date"],
)
_set_dedup_keys(
    ["sentiment_adjust_speed_citic", "sentiment_adjust_speed_gics", "sentiment_adjust_speed_cicc", "sentiment_adjust_speed_sw",
     "sentiment_diver_citic", "sentiment_diver_gics", "sentiment_diver_cicc", "sentiment_diver_sw"],
    ["industry_code", "industry_level", "con_date", "con_year"],
)
_set_dedup_keys(
    ["sentiment_focus_citic", "sentiment_focus_gics", "sentiment_focus_cicc", "sentiment_focus_sw",
     "sentiment_rating_strength_citic", "sentiment_rating_strength_gics",
     "sentiment_rating_strength_cicc", "sentiment_rating_strength_sw"],
    ["industry_code", "industry_level", "con_date"],
)
_set_dedup_keys(
    ["sentiment_organ_focus_citic", "sentiment_organ_focus_gics",
     "sentiment_organ_focus_cicc", "sentiment_organ_focus_sw"],
    ["industry_code", "industry_level", "organ_id", "con_date"],
)
_set_dedup_keys(["organ_forecast"], ["group_code", "group_type", "organ_id", "con_date", "con_year"])

_set_dedup_keys(["author_acc_eval", "author_rating_eval"], ["author_id", "organ_id", "stock_code", "stock_type", "report_year"])
_set_dedup_keys(["author_honor"], ["author_id", "organ_id", "stock_code", "stock_type", "honor_type", "begin_date", "end_date"])
_set_dedup_keys(["author_info"], ["author_id", "organ_id", "y1", "m1"])
_set_dedup_keys(["core_author"], ["author_id", "organ_id", "stock_code", "report_year", "character_type"])
_set_dedup_keys(
    ["crystalball_author"],
    ["author_id", "organ_id", "report_year", "list_type", "industry_code", "prize_awarded", "is_in_team"],
)
_set_dedup_keys(
    ["new_fortune_author"],
    ["author_id", "organ_id", "report_year", "industry_code", "prize_awarded", "is_in_team"],
)
_set_dedup_keys(["stk_info"], ["id"])
_set_dedup_keys(["organ_info"], ["organ_id"])
_set_dedup_keys(["gogoal_rating"], ["gg_rating_code"])
_set_dedup_keys(["indus_categories"], ["standard_code", "industry_code", "industry_level"])
_set_dedup_keys(["rating_compare"], ["organ_id", "organ_rating_code", "gg_rating_code"])
_set_dedup_keys(["report_author"], ["report_id", "author_id"])
_set_dedup_keys(["report_reliability"], ["report_id"])
_set_dedup_keys(["report_type"], ["report_type"])
_set_dedup_keys(["trade_date"], ["exchange", "trade_date"])


# =============================================================================
# 导出引擎
# =============================================================================

def _get_engine():
    return create_engine(CONN_STR, pool_size=1, pool_pre_ping=True)


def _postprocess(df: pd.DataFrame, cfg: dict = None) -> pd.DataFrame:
    """统一后处理: 列名转小写, 可按数据集显式丢弃系统列。"""
    drop_system_cols = bool((cfg or {}).get("drop_system_cols", False))
    cols_to_drop = [
        c for c in df.columns
        if drop_system_cols and c.lower() in SYSTEM_COLS
    ]
    if cols_to_drop:
        df = df.drop(columns=cols_to_drop)
    df.columns = [c.lower() for c in df.columns]
    return df


def _export_by_year(engine, key: str, cfg: dict, years: list[int],
                    dry_run: bool = False, incremental_days: int | None = None):
    """按年导出时序数据集。"""
    table = cfg["table"]
    date_col = cfg["date_col"]
    path_tmpl = cfg["path"]

    staging = STAGING_DIR / key
    staging.mkdir(parents=True, exist_ok=True)

    if incremental_days:
        sql = _build_incremental_sql(table, date_col, incremental_days)
        _INCR_META[key] = {
            "schema_version": "raw_incremental_v2",
            "date_col": date_col,  # legacy
            "partition_col": cfg.get("partition_col") or cfg.get("biz_date_col") or date_col,
            "biz_date_col": cfg.get("biz_date_col") or cfg.get("partition_col") or date_col,
            "pit_col": cfg.get("pit_col") or cfg.get("ann_date_col") or cfg.get("watermark_col") or date_col,
            "watermark_col": cfg.get("watermark_col") or cfg.get("pit_col") or date_col,
            "merge_key": cfg.get("merge_key") or cfg.get("dedup_keys") or [],
            "path_tmpl": f"{key}/{path_tmpl}.parquet",
        }
        if dry_run:
            print(f"  [DRY-RUN] SQL:\n    {sql}\n")
            return
        print(f"  增量模式: 最近 {incremental_days} 天")
        df = pd.read_sql(text(sql), engine)
        df = _postprocess(df, cfg)
        if df.empty:
            print(f"  无增量数据")
            return
        out_path = staging / "incr.parquet"
        df.to_parquet(out_path, compression="zstd", index=False)
        print(f"  → incr.parquet ({len(df)} rows, {_sizeof_fmt(out_path.stat().st_size)})")
        return

    total_rows = 0
    for year in years:
        sql = _build_year_sql(table, date_col, year)
        if dry_run:
            if year == years[0]:
                print(f"  [DRY-RUN] SQL:\n    {sql.replace(':year', str(year))}\n")
            continue

        try:
            df = pd.read_sql(text(sql), engine, params={"year": year})
        except Exception as e:
            print(f"  ✗ {year}: {e}")
            continue

        df = _postprocess(df, cfg)
        if df.empty:
            continue

        rel = path_tmpl.format(year=year) + ".parquet"
        out_path = staging / rel

        out_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(out_path, compression="zstd", index=False)
        total_rows += len(df)
        print(f"  ✓ {year}: {len(df)} rows ({_sizeof_fmt(out_path.stat().st_size)})")

    if not dry_run:
        print(f"  合计: {total_rows} rows")


def _export_snapshot(engine, key: str, cfg: dict, dry_run: bool = False):
    """导出快照数据集。"""
    table = cfg["table"]
    sql = _build_snapshot_sql(table)

    staging = STAGING_DIR / key
    staging.mkdir(parents=True, exist_ok=True)

    if dry_run:
        print(f"  [DRY-RUN] SQL:\n    {sql}\n")
        return

    df = pd.read_sql(text(sql), engine)
    df = _postprocess(df, cfg)
    out_path = staging / "all.parquet"
    df.to_parquet(out_path, compression="zstd", index=False)
    print(f"  ✓ all.parquet: {len(df)} rows ({_sizeof_fmt(out_path.stat().st_size)})")


# =============================================================================
# 打包 & 分片
# =============================================================================

def _package(max_mb: int = MAX_MB, incremental: bool = False, lookback_days: int | None = None):
    """将 staging 打包为 tar.gz，按 max_mb 分片。"""
    if not STAGING_DIR.exists():
        print("无 staging 目录，跳过打包。")
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    tar_path = OUTPUT_DIR / f"gogoal_export_{ts}.tar.gz"

    # 生成 manifest
    manifest = {
        "export_time": datetime.now().isoformat(),
        "source": "GoGoal Oracle RAC (10.70.13.27-29:1521/hqdb_cs)",
        "schema": "GOGOAL2",
        "incremental": incremental,
        "lookback_days": lookback_days if incremental else None,
        "incr_meta": dict(_INCR_META) if incremental else {},
        "datasets": {},
        "files": [],
        "total_rows": 0,
        "total_size": 0,
    }

    with tarfile.open(tar_path, "w:gz") as tar:
        for parquet_file in sorted(STAGING_DIR.rglob("*.parquet")):
            arcname = f"gogoal/{parquet_file.relative_to(STAGING_DIR)}"
            tar.add(parquet_file, arcname=arcname)
            rel_key = str(parquet_file.relative_to(STAGING_DIR))
            size = parquet_file.stat().st_size
            rows = len(pd.read_parquet(parquet_file, columns=[]))
            md5 = _md5(parquet_file)
            manifest["datasets"][rel_key] = {
                "size": size,
                "md5": md5,
                "rows": rows,
            }
            manifest["files"].append({"path": rel_key, "size": size, "rows": rows, "md5": md5})
            manifest["total_rows"] += rows
            manifest["total_size"] += size

        # 写入 manifest
        manifest_path = STAGING_DIR / "manifest.json"
        with open(manifest_path, "w") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        tar.add(manifest_path, arcname="gogoal/manifest.json")

    tar_size = tar_path.stat().st_size
    print(f"\n📦 打包完成: {tar_path.name} ({_sizeof_fmt(tar_size)})")

    # 分片
    max_bytes = max_mb * 1024 * 1024
    if tar_size > max_bytes:
        print(f"   文件超过 {max_mb}MB，自动分片...")
        _split_file(tar_path, max_bytes)
        tar_path.unlink()
    else:
        print(f"   无需分片 (< {max_mb}MB)")

    # 清理 staging
    shutil.rmtree(STAGING_DIR, ignore_errors=True)
    print(f"\n✅ 产出目录: {OUTPUT_DIR}")


def _split_file(path: Path, chunk_size: int):
    """将大文件分片为 .part01.bin, .part02.bin, ..."""
    stem = path.stem
    part_num = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            part_num += 1
            part_path = path.parent / f"{stem}.part{part_num:02d}.bin"
            with open(part_path, "wb") as pf:
                pf.write(chunk)
    print(f"   → {part_num} 个分片 (.part01.bin ~ .part{part_num:02d}.bin)")


# =============================================================================
# CLI
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description="朝阳永续 GoGoal 一键导出")
    parser.add_argument("--list", action="store_true", help="列出所有可导出数据集")
    parser.add_argument("--only", nargs="+", help="仅导出指定数据集")
    parser.add_argument("--year-start", type=int, default=None, help="起始年份")
    parser.add_argument("--year-end", type=int, default=None, help="结束年份")
    parser.add_argument("-i", "--incremental", nargs="?", const=10, type=int,
                        metavar="DAYS", help="增量模式 (默认最近10天)")
    parser.add_argument("--dry-run", action="store_true", help="仅打印SQL不执行")
    parser.add_argument("--max-mb", type=int, default=MAX_MB, help="分片上限MB")
    parser.add_argument("--no-package", action="store_true", help="不打包(仅导出到staging)")
    args = parser.parse_args()

    max_mb = args.max_mb

    if args.list:
        print(f"\n可导出数据集 ({len(DATASETS)} 个):\n")
        print(f"  {'Key':<25s} {'类型':<10s} {'表名':<30s} {'说明'}")
        print(f"  {'─'*25} {'─'*10} {'─'*30} {'─'*30}")
        for key, cfg in DATASETS.items():
            print(f"  {key:<25s} {cfg['type']:<10s} {cfg['table']:<30s} {cfg['desc']}")
        return

    # 确定要导出的数据集
    keys = args.only if args.only else list(DATASETS.keys())
    invalid = [k for k in keys if k not in DATASETS]
    if invalid:
        print(f"错误: 未知数据集 {invalid}")
        print(f"可用: {list(DATASETS.keys())}")
        sys.exit(1)

    # 清理旧 staging
    if STAGING_DIR.exists():
        shutil.rmtree(STAGING_DIR)

    year_start = args.year_start or YEAR_START
    year_end = args.year_end or YEAR_END
    years = list(range(year_start, year_end + 1))

    print(f"\n{'='*60}")
    print(f"  GoGoal Export — {len(keys)} 数据集")
    print(f"  年份: {year_start} ~ {year_end}")
    if args.incremental:
        print(f"  模式: 增量 (最近 {args.incremental} 天)")
    if args.dry_run:
        print(f"  模式: DRY-RUN (仅打印SQL)")
    print(f"{'='*60}\n")

    engine = None
    if not args.dry_run:
        print("连接 GoGoal Oracle RAC...")
        try:
            engine = _get_engine()
            with engine.connect() as conn:
                conn.execute(text("SELECT 1 FROM DUAL"))
            print("  ✓ 连接成功\n")
        except Exception as e:
            print(f"  ✗ 连接失败: {e}")
            sys.exit(1)

    for key in keys:
        cfg = DATASETS[key]
        ds_year_start = cfg.get("year_start", year_start)
        ds_years = [y for y in years if y >= ds_year_start]

        print(f"─── {key} ({cfg['desc']}) ───")

        try:
            if cfg["type"] == "by_year":
                _export_by_year(engine, key, cfg, ds_years,
                                dry_run=args.dry_run,
                                incremental_days=args.incremental)
            elif cfg["type"] == "snapshot":
                _export_snapshot(engine, key, cfg, dry_run=args.dry_run)
        except Exception as e:
            print(f"  ✗ 导出失败: {e}")
            traceback.print_exc()
        print()

    if not args.dry_run and not args.no_package:
        _package(max_mb=max_mb, incremental=bool(args.incremental), lookback_days=args.incremental)


if __name__ == "__main__":
    main()
