#!/usr/bin/env python3
"""
FSR factor_swing_r5 — Standalone 双策略 (TEST_PY004).

factor_swing_reversal 研究线两个 standard 定版策略的实盘落地脚本:

  TEST_PY004_TRI_300_W10 (FSR_300_TRI_VOTE2_K15_W20):
    三信号融合 — 月末 ① ICCALMAR 动量 ② RAWNAV 摆动反转 ③ EXNAV 摆动反转
    各选 top-15 → ≥2 票过滤 (平均秩补齐满员) → IC 加权 MKTZ 共识
    → hs300 Top-30 SW + BM1.5 + W10 周度微调.

  TEST_PY004_EW3_300_W10 (FSR_300_EW3_K15_W20):
    三策略等权组合 — 三腿各自独立信号链 (R12 ICCALMAR 动量 / EXNAV RGM 相位
    切换+H veto / RAWNAV XS 摆动反转), 各腿 IC 加权共识 top-30 + 腿级 W10 微调,
    持仓层等权合并 (各 1/3 预算, 月末再平衡).

底本: factor_momentum_r12.py (Standalone v2, TEST_PY003) — 数据加载 / staleness
水位 / 共识 / 微调 / live 状态机 / 落库全部沿用 (新增 RWPD 摆动检测 + 因子多头
净值序列构造 + EW3 三腿引擎)。
无 rqalpha / quant_core 依赖, 仅需 pandas + numpy + sqlalchemy + cx_Oracle.

Modes:
    full  — 全量历史回算 (月度 + W10 逐日模拟), 输出 CSV + 可选落库
    live  — 增量定时任务, 自动识别调仓日, 追赶缺失信号, 落库 + 状态持久化

Usage:
    # 全量历史 + CSV
    python factor_swing_r5.py --mode full \
        --factor-root /data/factors \
        --wind-dsn "oracle+cx_Oracle://user:pass@host:port/?service_name=xxx" \
        --output /tmp/positions.csv --start 2020-01-01

    # 定时增量 (cron 每4h: 6/8/10/18/21/23)
    python factor_swing_r5.py --mode live \
        --factor-root /data/factors \
        --wind-dsn "oracle+cx_Oracle://user:pass@host:port/?service_name=xxx" \
        --state-file /tmp/fsr_tri_state.json

Output columns: factor_code, trade_code, dt, weight  (+ pit_update_time 落库时)
"""

from __future__ import annotations

import argparse
import json as _json
import logging
import sys
import warnings
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import sqlalchemy as sa

# ════════════════════════════════════════════════════════════════════
# §0  持久化配置 — 部署时直接修改此处, CLI 参数可覆盖
# ════════════════════════════════════════════════════════════════════

# --- 数据源 ---
FACTOR_ROOT = "Z:/data/Factor"                      # 因子数据根目录, 如 "Z:/data/factor" (含 DEEP_GRU/data/ 等子目录)
WIND_DSN = ("oracle+cx_oracle://wind:wind@(DESCRIPTION =(ADDRESS = (PROTOCOL = TCP)(HOST = 10.70.36.17)(PORT = 1521))(CONNECT_DATA =(SERVER = DEDICATED)(SERVICE_NAME = windadg)))")                         # Wind Oracle DSN, 如 "oracle+cx_oracle://user:pass@host:port/?service_name=xxx"

# --- 运行模式 ---
MODE = "full"                         # "full"=全量历史; "live"=增量定时任务
START_DATE = "2020-01-01"             # full 模式起始日
OUTPUT_CSV = ""                       # CSV 输出路径 (留空=脚本同目录/positions.csv)
STATE_FILE = ""                       # live 模式状态文件 (留空=脚本同目录/state.json)
LOG_FILE = ""                         # 日志文件 (留空=脚本同目录/factor_momentum_r12.log)

# --- 落库: 个股持仓 ---
OUTPUT_DSN = "oracle+cx_oracle://mkt_app:mkt_app_uuju1113@(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST = 10.70.13.71)(PORT = 1521)) (CONNECT_DATA=(SERVER=DEDICATED)(SERVICE_NAME=rsdb)))"                       # 目标 Oracle, 例 "oracle+cx_oracle://user:pass@host:port/?service_name=xxx"
OUTPUT_TABLE = "MKT.CN_EQ_INDEX_MEMBERS"  # 个股持仓表

COLUMN_MAP = {                        # 脚本字段 → 内部表字段
    "factor_code": "INDEX_CODE",
    "trade_code":  "TRADE_CODE",
    "dt":          "DT",
    "weight":      "WEIGHT",
}
PIT_COLUMN = ""                       # PIT 审计时间列名 (留空则不写 PIT 列, 且增量模式下跳过已有 dt 不覆盖)

# --- 落库: 因子持仓 ---
FACTOR_OUTPUT_TABLE = "MKT.CN_EQ_INDEX_MEMBERS_FACTOR"              # 因子持仓表 (留空则不落库)
FACTOR_COLUMN_MAP = {
    "factor_code": "INDEX_CODE",      # universe alias
    "trade_code":  "FACTOR_CODE",      # 因子内部名
    "dt":          "DT",
    "weight":      "WEIGHT",          # 因子比例 (归一化)
}
FACTOR_PIT_COLUMN = ""                # 同 PIT_COLUMN 语义

# --- 因子注册表 (PIT 来源, 从 OUTPUT_DSN 查询) ---
FACTOR_INFO_SQL = "SELECT TRADE_CODE FROM mkt.cn_eq_factor_basicinfo_ai"

# --- 活跃策略 ---
ACTIVE_UNIVERSES: list[str] = [       # 双策略 (factor_swing_reversal standard v1 ×2)
    "TRI_300_W10", "EW3_300_W10",
]
# ════════════════════════════════════════════════════════════════════
# §1  策略参数 (R12 冻结)
# ════════════════════════════════════════════════════════════════════

K = 15                    # top-K factors per month
LB = 12                   # lookback months for IC/fret scoring
BLEND_ALPHA = 0.3         # blend_calmar = α×ICIR + (1-α)×Calmar
BUFFER_MULT = 1.5         # buffer zone = N × BUFFER_MULT
MIN_STOCKS_FOR_IC = 50    # IC 计算最少样本量 (与 research 对齐)
WEEKLY_N_PCT = 0.10       # W10: 每周最多换 N×10% 持仓
DAILY_N_PCT = 0.03        # D1: 每日最多换 N×3% (N=30→1 股, N=100→3 股)

# --- 水位推进 / 活跃因子 (强制推进机制) ---
# 设计目标: 不让单个掉队因子 (如某因子卡在 1.5 年前) 通过 min(所有因子水位)
# 把全局水位绑架, 导致策略卡死在历史某点无法推进到最新。
#   · 推进上限改用收盘价水位 (full: min(--end, 收盘价); live 窗内: 收盘价)。
#   · 每个调仓时点只用「活跃因子」(PIT 滞后 ≤ 阈值) 计算动量与共识, 掉队/低频
#     因子在该时点显式剔除并打日志 — 不会用陈旧值污染信号 (绝不 forward-fill)。
STALE_THRESHOLD_DAYS = 22  # 因子滞后阈值 (交易日): 调仓时点距该因子≤T最新数据
                           # 超过此交易日数 → 该时点视为 stale 剔除 (≈1 个月)。
                           # 调大 → 更贴近 research 全因子池 (含低频因子); 调小 → 只用最新鲜因子。
                           # ★ 与 research 的已知差异: research 无显式 staleness, 对低频(季度)因子
                           #   靠 12 月窗内 ≥4 个 IC 点隐式保留; 本阈值 22 日会在「季末后第2个月」起
                           #   提前剔除季度因子。影响面: 主力日/周/月更因子 0 差异, 仅低频因子在
                           #   非更新月池差异 0~2 个 (且多在 top-15 外, 对选股常无影响)。
                           #   要严格贴近 research 设为 66 (≈1 季度交易日); 共识阶段季度因子在非季末
                           #   月 panel 无该 date 行天然跳过, 故调大只多保留其历史 IC, 不会用陈旧截面。
# [水位推进口径 2026-06-29 修复] live watermark 一律用收盘价水位, 不再分时间窗。
# 原 LIVE_FORCE_START/END 时间窗 + 窗外 min(因子,收盘价) 口径已移除 —— 窗外口径会被
# 单个停更因子的 min 水位绑架 (与上方"不让掉队因子绑架全局水位"的设计目标直接矛盾,
# 实测停更因子卡死在 2025-01-06 导致盘后手动跑无新信号)。staleness 打分剔除掉队因子 +
# 当日因子截面缺失时微调/大调自动跳过 (consensus None), 已提供双重前视保护, 推进到
# 收盘价水位安全。

# alias 后缀 W10 = 周度微调 10% (沿 TEST_PY003 惯例, 名字与事实对齐 2026-07-07);
# RWPD 摆动确认窗口 = 20 (RWPD_W, 不进 alias)。
UNIVERSES = {
    "TRI_300_W10": dict(alias="TEST_PY004_TRI_300_W10", n=30,
                        indices=["000300.SH"], tune="W10", engine="TRI"),
    "EW3_300_W10": dict(alias="TEST_PY004_EW3_300_W10", n=30,
                        indices=["000300.SH"], tune="W10", engine="EW3"),
}

EW3_LEGS = ("R12", "RGM", "XS")   # EW3 三腿: 动量 / 相位切换+veto / 摆动反转
REGIME_THETA = 0.5                # RGM 相位阈值 (frac_down >= θ → 反转相位)

# --- TRI_VOTE2 摆动检测参数 (SPEC.3.2 冻结, r2 网格 + r4 稳健性已验证) ---
RWPD_W = 20               # RWPD 确认窗口 (交易日, H/L 对称 — r4 证伪不对称分离)
TOP_I = 30                # 序列构造: 因子 hs300 内多头组合股数 (月末名单)
MIN_SWING_HISTORY = 4     # 最少已确认摆动数 (资格门)
SERIES_BUFFER_YEARS = 3   # 序列 warm-up: close 加载提前量 (RWPD 初始化 + ≥4 摆动 ≈ 2 年)
BMK_INDEX = "000300.SH"   # EXNAV 分母基准指数

# ════════════════════════════════════════════════════════════════════
# §2  因子注册表 (运行时从 DB + 文件系统动态加载)
# ════════════════════════════════════════════════════════════════════

def load_factor_registry(
    out_engine: sa.Engine | None,
    factor_root: Path,
) -> set[str]:
    """加载 AI 因子列表. 返回 trade_code 集合.

    DB 可用时: 从 FACTOR_INFO_SQL 取在池 AI 因子名, 与 factor_root 子目录取交集
    (factor_root 含大量非 AI 因子, 必须用 DB 过滤).
    DB 不可用时: 回退扫描 factor_root 全部子目录.
    """
    db_factors: set[str] | None = None

    if out_engine is not None and FACTOR_INFO_SQL:
        try:
            df = pd.read_sql(FACTOR_INFO_SQL, out_engine)
            db_factors = {str(row.iloc[0]).strip() for _, row in df.iterrows()}
            print(f"  因子注册表: DB {len(db_factors)} 个 AI 因子")
        except Exception as e:
            print(f"  WARN: 因子注册表查询失败 ({e}), 回退文件系统扫描")

    fs_factors: set[str] = set()
    if factor_root.exists():
        for d in sorted(factor_root.iterdir()):
            if (d / "data").is_dir():
                fs_factors.add(d.name)

    if db_factors is not None:
        registry = db_factors & fs_factors
        skipped = db_factors - fs_factors
        if skipped:
            print(f"  因子注册表: DB 中 {len(skipped)} 个因子在 factor_root 无目录, 跳过")
        print(f"  因子注册表: 最终 {len(registry)} 个 (DB ∩ 磁盘)")
    else:
        registry = fs_factors
        print(f"  因子注册表: 文件系统 {len(registry)} 个 (无 DB 过滤)")

    return registry


# ════════════════════════════════════════════════════════════════════
# §3  数据加载
# ════════════════════════════════════════════════════════════════════

def load_trading_calendar(engine: sa.Engine) -> pd.DatetimeIndex:
    sql = """
        SELECT TRADE_DAYS
        FROM wind.AShareCalendar
        WHERE S_INFO_EXCHMARKET = 'SSE'
        ORDER BY TRADE_DAYS
    """
    df = pd.read_sql(sql, engine)
    df.columns = df.columns.str.upper()
    return pd.DatetimeIndex(pd.to_datetime(df["TRADE_DAYS"], format="%Y%m%d"))


def load_adj_close(engine: sa.Engine, start: str, end: str) -> pd.DataFrame:
    sql = f"""
        SELECT S_INFO_WINDCODE, TRADE_DT, S_DQ_CLOSE, S_DQ_ADJFACTOR
        FROM wind.AShareEODPrices
        WHERE TRADE_DT >= '{start}' AND TRADE_DT <= '{end}'
    """
    df = pd.read_sql(sql, engine)
    df.columns = df.columns.str.upper()
    df["TRADE_DT"] = pd.to_datetime(df["TRADE_DT"], format="%Y%m%d")
    df["adj_close"] = df["S_DQ_CLOSE"] * df["S_DQ_ADJFACTOR"]
    pivot = df.pivot_table(
        index="TRADE_DT", columns="S_INFO_WINDCODE",
        values="adj_close", aggfunc="last",
    )
    pivot.sort_index(inplace=True)
    return pivot


def load_index_close(engine: sa.Engine, index_code: str,
                     start: str, end: str) -> pd.Series:
    """指数收盘价 (EXNAV 序列分母)."""
    sql = f"""
        SELECT TRADE_DT, S_DQ_CLOSE
        FROM wind.AIndexEODPrices
        WHERE S_INFO_WINDCODE = '{index_code}'
          AND TRADE_DT >= '{start}' AND TRADE_DT <= '{end}'
        ORDER BY TRADE_DT
    """
    df = pd.read_sql(sql, engine)
    df.columns = df.columns.str.upper()
    df["TRADE_DT"] = pd.to_datetime(df["TRADE_DT"], format="%Y%m%d")
    return df.set_index("TRADE_DT")["S_DQ_CLOSE"].sort_index()


def load_index_members(engine: sa.Engine, index_codes: list[str]) -> pd.DataFrame:
    codes_str = ",".join(f"'{c}'" for c in index_codes)
    sql = f"""
        SELECT S_CON_WINDCODE, S_CON_INDATE, S_CON_OUTDATE
        FROM wind.AIndexMembers
        WHERE S_INFO_WINDCODE IN ({codes_str})
    """
    df = pd.read_sql(sql, engine)
    df.columns = df.columns.str.upper()
    return df


def build_membership_matrix(
    members_df: pd.DataFrame, calendar: pd.DatetimeIndex
) -> pd.DataFrame:
    if members_df.empty:
        return pd.DataFrame(index=calendar, dtype=float)
    stocks = sorted(members_df["S_CON_WINDCODE"].unique())
    mat = pd.DataFrame(0.0, index=calendar, columns=stocks)
    for _, row in members_df.iterrows():
        code = row["S_CON_WINDCODE"]
        in_dt = pd.Timestamp(str(row["S_CON_INDATE"]))
        out_dt = (pd.Timestamp(str(row["S_CON_OUTDATE"]))
                  if pd.notna(row["S_CON_OUTDATE"])
                  else calendar[-1] + pd.Timedelta(days=1))
        mask = (mat.index >= in_dt) & (mat.index < out_dt)
        mat.loc[mask, code] = 1.0
    return mat


def load_st_status(engine: sa.Engine) -> pd.DataFrame:
    sql = """
        SELECT S_INFO_WINDCODE, ENTRY_DT, REMOVE_DT, S_TYPE_ST
        FROM wind.AShareST
        ORDER BY S_INFO_WINDCODE, ENTRY_DT
    """
    df = pd.read_sql(sql, engine)
    df.columns = df.columns.str.upper()
    return df


def build_st_matrix(
    st_df: pd.DataFrame, calendar: pd.DatetimeIndex
) -> pd.DataFrame:
    if st_df.empty:
        return pd.DataFrame(index=calendar, dtype=float)
    stocks = sorted(st_df["S_INFO_WINDCODE"].unique())
    mat = pd.DataFrame(0.0, index=calendar, columns=stocks)
    for _, row in st_df.iterrows():
        code = row["S_INFO_WINDCODE"]
        if code not in mat.columns:
            continue
        in_dt = pd.Timestamp(str(row["ENTRY_DT"]))
        out_dt = (pd.Timestamp(str(row["REMOVE_DT"]))
                  if pd.notna(row["REMOVE_DT"])
                  else calendar[-1] + pd.Timedelta(days=1))
        mask = (mat.index >= in_dt) & (mat.index < out_dt)
        mat.loc[mask, code] = 1.0
    return mat


def load_factor_panels(
    factor_root: Path,
    calendar: pd.DatetimeIndex,
    factor_registry: set[str],
) -> tuple[dict[str, pd.DataFrame], pd.Timestamp, dict[str, pd.DatetimeIndex]]:
    """加载月末因子面板 (月度评分用). 返回 {trade_code: DataFrame} + 最小水位
    + {trade_code: 全部 CSV 日期序列} (供 active_factors_at PIT 活跃判定)。"""
    panels: dict[str, pd.DataFrame] = {}
    factor_dates: dict[str, pd.DatetimeIndex] = {}
    min_watermark = pd.Timestamp.max
    month_end_strs = set(calendar.to_series().groupby(
        calendar.to_period("M")).last().dt.strftime("%Y%m%d"))

    for trade_code in sorted(factor_registry):
        data_dir = factor_root / trade_code / "data"
        if not data_dir.exists():
            continue
        csv_files = sorted(data_dir.glob("*.csv"))
        if not csv_files:
            continue
        all_dates = pd.DatetimeIndex(
            sorted(pd.Timestamp(f.stem) for f in csv_files))
        factor_dates[trade_code] = all_dates
        latest_date = all_dates[-1]
        if latest_date < min_watermark:
            min_watermark = latest_date
        rows = {}
        for f in csv_files:
            if f.stem not in month_end_strs:
                continue
            try:
                df = pd.read_csv(f)
                rows[pd.Timestamp(f.stem)] = df.set_index("stock")["factor_value"]
            except Exception:
                continue
        if rows:
            panels[trade_code] = pd.DataFrame(rows).T.sort_index()

    print(f"  加载 {len(panels)}/{len(factor_registry)} 个因子, "
          f"因子最小水位: {min_watermark.strftime('%Y-%m-%d')}")
    return panels, min_watermark, factor_dates


def load_factor_for_date(
    factor_root: Path, fkey: str, date: pd.Timestamp
) -> pd.Series | None:
    """加载单个因子在指定日期的截面数据 (D1/W10 微调用)."""
    csv_path = factor_root / fkey / "data" / f"{date.strftime('%Y%m%d')}.csv"
    if not csv_path.exists():
        return None
    try:
        df = pd.read_csv(csv_path)
        return df.set_index("stock")["factor_value"]
    except Exception:
        return None


def compute_month_ends(calendar: pd.DatetimeIndex) -> pd.DatetimeIndex:
    s = calendar.to_series()
    me = s.groupby(calendar.to_period("M")).transform("max")
    return pd.DatetimeIndex(sorted(me.unique()))


def compute_week_ends(calendar: pd.DatetimeIndex) -> set[pd.Timestamp]:
    """每周最后一个交易日 (信号日)."""
    s = pd.Series(calendar, index=calendar)
    key = s.apply(lambda x: "%04d-W%02d" % (x.isocalendar()[0], x.isocalendar()[1]))
    return set(pd.Timestamp(v) for v in s.groupby(key.values).max().values)


# ════════════════════════════════════════════════════════════════════
# §4  策略核心算法
# ════════════════════════════════════════════════════════════════════

def compute_ic(
    factor_panel: pd.DataFrame, monthly_returns: pd.DataFrame,
    month_ends: pd.DatetimeIndex, tidx: int,
    universe: set[str] | None = None,
) -> float:
    if tidx + 1 >= len(month_ends):
        return np.nan
    date_t, date_t1 = month_ends[tidx], month_ends[tidx + 1]
    if date_t not in factor_panel.index or date_t1 not in monthly_returns.index:
        return np.nan
    scores = factor_panel.loc[date_t]
    rets = monthly_returns.loc[date_t1]
    valid = scores.dropna().index.intersection(rets.dropna().index)
    if universe:
        valid = valid.intersection(universe)
    if len(valid) < MIN_STOCKS_FOR_IC:
        return np.nan
    return float(scores.loc[valid].rank().corr(rets.loc[valid].rank()))


def compute_factor_return(
    factor_panel: pd.DataFrame, monthly_returns: pd.DataFrame,
    month_ends: pd.DatetimeIndex, tidx: int,
    universe: set[str] | None = None,
) -> float:
    if tidx + 1 >= len(month_ends):
        return np.nan
    date_t, date_t1 = month_ends[tidx], month_ends[tidx + 1]
    if date_t not in factor_panel.index or date_t1 not in monthly_returns.index:
        return np.nan
    scores = factor_panel.loc[date_t].dropna()
    rets = monthly_returns.loc[date_t1]
    valid = scores.index.intersection(rets.dropna().index)
    if universe:
        valid = valid.intersection(universe)
    if len(valid) < MIN_STOCKS_FOR_IC:
        return np.nan
    s, r = scores.loc[valid], rets.loc[valid]
    q80, q20 = s.quantile(0.8), s.quantile(0.2)
    return float(r[s >= q80].mean()) - float(r[s <= q20].mean())


def active_factors_at(
    date: pd.Timestamp,
    factor_dates: dict[str, pd.DatetimeIndex],
    calendar: pd.DatetimeIndex,
    threshold_days: int,
) -> set[str]:
    """PIT 活跃因子: 在 date 时点滞后 ≤ threshold_days 交易日的因子集。

    滞后 = calendar 中 (该因子 ≤date 的最新数据日, date] 之间的交易日数。
    仅用 ≤date 的因子日期 → 无 look-ahead: 历史任一调仓时点只见当时新鲜的因子,
    某因子「现在」掉队不会改变它在历史活跃时点的参与 (PIT 安全)。
    factor_dates 为空 (未提供日期序列) 时返回全集语义由调用方处理。"""
    date_pos = int(calendar.searchsorted(date, side="right"))
    active: set[str] = set()
    for fkey, dates in factor_dates.items():
        prior = dates[dates <= date]
        if len(prior) == 0:
            continue
        last_pos = int(calendar.searchsorted(prior[-1], side="right"))
        if date_pos - last_pos <= threshold_days:
            active.add(fkey)
    return active


def _build_me_active(
    month_ends: pd.DatetimeIndex,
    lo: pd.Timestamp,
    hi: pd.Timestamp,
    factor_dates: dict[str, pd.DatetimeIndex],
    calendar: pd.DatetimeIndex,
    log_lo: pd.Timestamp | None = None,
) -> dict[pd.Timestamp, set[str]]:
    """对 [lo, hi] 范围内的月末预计算活跃因子集, 并对 ≥ log_lo 的月末打 stale 剔除日志。
    剔除含两类: 因子未上线 (无 ≤me 数据) 与因子滞后 (>阈值未更新), 二者在该时点都不可用。"""
    me_active: dict[pd.Timestamp, set[str]] = {}
    total_f = len(factor_dates)
    log_from = log_lo if log_lo is not None else lo
    for me in month_ends[(month_ends >= lo) & (month_ends <= hi)]:
        act = active_factors_at(me, factor_dates, calendar, STALE_THRESHOLD_DAYS)
        me_active[me] = act
        if me >= log_from:
            n_stale = total_f - len(act)
            if n_stale > 0:
                stale_list = sorted(set(factor_dates) - act)
                shown = ", ".join(stale_list[:6])
                more = f" …+{n_stale - 6}" if n_stale > 6 else ""
                print(f"  [stale] {me.strftime('%Y-%m-%d')}: 活跃 {len(act)}/{total_f} 因子"
                      f", 剔除 {n_stale}: {shown}{more}")
    return me_active


def score_factors_blend_calmar(
    panels: dict[str, pd.DataFrame],
    monthly_returns: pd.DataFrame,
    month_ends: pd.DatetimeIndex,
    T_idx: int,
    active_factors: set[str] | None = None,
) -> dict[str, float]:
    if T_idx < LB:
        return {}
    result: dict[str, float] = {}
    for fkey, panel in panels.items():
        if active_factors is not None and fkey not in active_factors:
            continue
        ics = np.array([compute_ic(panel, monthly_returns, month_ends, t)
                        for t in range(T_idx - LB, T_idx)])
        ics = ics[~np.isnan(ics)]
        if len(ics) < max(3, LB // 3):
            continue
        frets = np.array([compute_factor_return(panel, monthly_returns, month_ends, t)
                          for t in range(T_idx - LB, T_idx)])
        frets = frets[~np.isnan(frets)]
        if len(frets) < max(3, LB // 3):
            continue
        ic_std = float(ics.std())
        icir = float(ics.mean() / ic_std) if ic_std > 1e-10 else 0.0
        fret_mu = float(frets.mean())
        cum = np.cumsum(frets)
        running_max = np.maximum.accumulate(cum)
        mdd = float(np.abs((cum - running_max).min()))
        calmar = fret_mu / mdd if mdd > 1e-10 else 0.0
        result[fkey] = BLEND_ALPHA * icir + (1.0 - BLEND_ALPHA) * calmar
    # cs_normalize: cross-factor z-score (与 research _score_factors 对齐)
    if result:
        vals = np.array(list(result.values()))
        m, s = float(vals.mean()), float(vals.std())
        if s > 1e-10:
            result = {k: (v - m) / s for k, v in result.items()}
    sorted_f = sorted(result.items(), key=lambda x: x[1], reverse=True)
    return dict(sorted_f[:K])


# ════════════════════════════════════════════════════════════════════
# §4A  TRI_VOTE2 — RWPD 摆动检测 + 因子净值序列 + 三信号融合
#      (factor_swing_reversal SPEC.4 内联, 与 standard v1 strategy.py 同源)
# ════════════════════════════════════════════════════════════════════

# kind: 'H'/'L'; confirmed_at 是 PIT 过滤唯一合法键 (SPEC.10 #1)
from collections import namedtuple  # noqa: E402
_Pivot = namedtuple("_Pivot", ["pivot_time", "price", "kind", "confirmed_at"])


def detect_pivots(series: pd.Series, w: int) -> list:
    """RWPD 状态机 (单点日频版): 返回确认摆动点列表 (H/L 严格交替).

    空间确认 (p 越过 anchor) 或时间确认 (pending 保持 w 根 bar 未刷新) 触发;
    confirmed_at = 触发确认的 bar 时间 (> pivot_time), 打分只用 confirmed_at <= T。"""
    s = series.dropna()
    n = len(s)
    if n < w + 1:
        return []
    idx = s.index
    vals = s.to_numpy(dtype=float)
    init = vals[:w]
    i_max, i_min = int(np.argmax(init)), int(np.argmin(init))
    if i_max == i_min:
        return []
    init_t = idx[w - 1]
    if i_max > i_min:
        anchor_p, pend_i, pend_p, pend_k = vals[i_min], i_max, vals[i_max], "H"
        confirmed = [_Pivot(idx[i_min], float(vals[i_min]), "L", init_t)]
    else:
        anchor_p, pend_i, pend_p, pend_k = vals[i_max], i_min, vals[i_min], "L"
        confirmed = [_Pivot(idx[i_max], float(vals[i_max]), "H", init_t)]
    for i in range(w, n):
        p, t = vals[i], idx[i]
        if pend_k == "H":
            if p > pend_p:
                pend_i, pend_p = i, p
                continue
            spatial = p < anchor_p
            temporal = (i - pend_i) >= w
            if spatial or temporal:
                confirmed.append(_Pivot(idx[pend_i], float(pend_p), "H", t))
                anchor_p = pend_p
                if spatial:
                    pend_i, pend_p, pend_k = i, p, "L"
                else:
                    seg = vals[pend_i + 1: i + 1]
                    j = pend_i + 1 + int(np.argmin(seg))
                    pend_i, pend_p, pend_k = j, vals[j], "L"
        else:
            if p < pend_p:
                pend_i, pend_p = i, p
                continue
            spatial = p > anchor_p
            temporal = (i - pend_i) >= w
            if spatial or temporal:
                confirmed.append(_Pivot(idx[pend_i], float(pend_p), "L", t))
                anchor_p = pend_p
                if spatial:
                    pend_i, pend_p, pend_k = i, p, "H"
                else:
                    seg = vals[pend_i + 1: i + 1]
                    j = pend_i + 1 + int(np.argmax(seg))
                    pend_i, pend_p, pend_k = j, vals[j], "H"
    return confirmed


def swing_score_at(series: pd.Series, pivots: list, T: pd.Timestamp) -> float:
    """T 截面归一回撤深度 = (ln(最近确认H) - ln(P_T)) / 历史摆幅中位 (expanding).

    只用 confirmed_at <= T 的确认点 (PIT); 摆动数 < MIN_SWING_HISTORY → NaN 不参赛。"""
    from bisect import bisect_right
    conf_times = [p.confirmed_at for p in pivots]
    k = bisect_right(conf_times, T)
    vis = pivots[:k]
    if len(vis) < MIN_SWING_HISTORY + 1:
        return np.nan
    sv = series.dropna()
    sv = sv[sv.index <= T]
    if sv.empty:
        return np.nan
    p_now = float(sv.iloc[-1])
    if p_now <= 0 or any(p.price <= 0 for p in vis):
        return np.nan
    amps = np.array([abs(np.log(vis[i + 1].price) - np.log(vis[i].price))
                     for i in range(len(vis) - 1)])
    amp_med = float(np.median(amps))
    if amp_med <= 1e-12:
        return np.nan
    last_h = None
    for p in reversed(vis):
        if p.kind == "H":
            last_h = p
            break
    if last_h is None:
        return np.nan
    return (np.log(last_h.price) - np.log(p_now)) / amp_med


def build_swing_data(
    panels: dict[str, pd.DataFrame],
    close: pd.DataFrame,
    bmk_close: pd.Series,
    membership_300: pd.DataFrame | None,
    month_ends: pd.DatetimeIndex,
) -> dict[str, dict[str, tuple]]:
    """构造因子多头净值序列 + RWPD 摆动点 (SPEC.4.1/4.2).

    每因子: 月末 hs300 内 score top-30 等权名单, 持有 (T_m, T_{m+1}], 日收益等权
    → RAWNAV 累乘; EXNAV = RAWNAV / 基准归一净值。返回
    {"rawnav"|"exnav": {fkey: (series, pivots)}}。全量重算 (~10-30s), 每次运行执行。"""
    ret = close.pct_change()
    bmk_nav = (bmk_close.reindex(close.index).ffill())
    bmk_nav = bmk_nav / bmk_nav.dropna().iloc[0]
    out: dict[str, dict[str, tuple]] = {"rawnav": {}, "exnav": {}}
    n_built = 0
    for fkey, fp in panels.items():
        me = fp.index
        leg = pd.Series(np.nan, index=close.index)
        for i, tm in enumerate(me):
            members = get_universe_members_at(membership_300, tm)
            row = fp.loc[tm].dropna()
            if members:
                row = row.reindex(row.index.intersection(members)).dropna()
            if len(row) < TOP_I:
                continue
            names = [c for c in row.nlargest(TOP_I).index if c in close.columns]
            if not names:
                continue
            t_next = me[i + 1] if i + 1 < len(me) else close.index[-1]
            win = close.index[(close.index > tm) & (close.index <= t_next)]
            if len(win):
                leg.loc[win] = ret.loc[win, names].mean(axis=1)
        has = leg.notna()
        if not has.any():
            continue
        rawnav = (1.0 + leg.fillna(0.0)).cumprod().where(has.cummax())
        exnav = rawnav / bmk_nav
        for kind, s in (("rawnav", rawnav), ("exnav", exnav)):
            pv = detect_pivots(s.dropna(), RWPD_W)
            if pv:
                out[kind][fkey] = (s, pv)
        n_built += 1
    print(f"  [swing] 序列构造: {n_built}/{len(panels)} 因子, "
          f"rawnav {len(out['rawnav'])} / exnav {len(out['exnav'])} 条摆动序列")
    return out


def score_factors_tri_vote2(
    panels: dict[str, pd.DataFrame],
    monthly_returns: pd.DataFrame,
    month_ends: pd.DatetimeIndex,
    T_idx: int,
    swing_data: dict[str, dict[str, tuple]],
    active_factors: set[str] | None = None,
) -> dict[str, float]:
    """TRI_VOTE2 (SPEC.8 r5): 三原子信号各 top-K → ≥2 票过滤 → 平均秩补齐满员.

    信号: ① blend_calmar (ICCALMAR 动量) ② rawnav swing ③ exnav swing。
    资格门与 staleness (active_factors) 对三信号统一生效。返回 {fkey: 平均秩 pct}。"""
    if T_idx < LB:
        return {}
    T = month_ends[T_idx]

    # 信号 1: ICCALMAR (复用 blend_calmar 打分, 取全排序而非 top-K)
    sig_mom: dict[str, float] = {}
    swing_eligible: set[str] = set()
    for fkey, panel in panels.items():
        if active_factors is not None and fkey not in active_factors:
            continue
        ics = np.array([compute_ic(panel, monthly_returns, month_ends, t)
                        for t in range(T_idx - LB, T_idx)])
        ics = ics[~np.isnan(ics)]
        if len(ics) < max(3, LB // 3):
            continue
        swing_eligible.add(fkey)  # 资格门 (IC 点数) 对摆动信号同样生效
        frets = np.array([compute_factor_return(panel, monthly_returns, month_ends, t)
                          for t in range(T_idx - LB, T_idx)])
        frets = frets[~np.isnan(frets)]
        if len(frets) < max(3, LB // 3):
            continue
        ic_std = float(ics.std())
        icir = float(ics.mean() / ic_std) if ic_std > 1e-10 else 0.0
        cum = np.cumsum(frets)
        mdd = float(np.abs((cum - np.maximum.accumulate(cum)).min()))
        calmar = float(frets.mean()) / mdd if mdd > 1e-10 else 0.0
        sig_mom[fkey] = BLEND_ALPHA * icir + (1.0 - BLEND_ALPHA) * calmar

    # 信号 2/3: RAWNAV / EXNAV 摆动反转
    signals = [sig_mom]
    for kind in ("rawnav", "exnav"):
        sig = {}
        for fkey in swing_eligible:
            entry = swing_data.get(kind, {}).get(fkey)
            if entry is None:
                continue
            s, pv = entry
            sc = swing_score_at(s, pv, T)
            if not np.isnan(sc):
                sig[fkey] = float(sc)
        signals.append(sig)
    signals = [s for s in signals if s]
    if not signals:
        return {}

    # VOTE2 融合: 各信号内排名百分位 → 票数过滤 → 平均秩排序
    rankpct: dict[str, list] = {}
    tops = []
    for s in signals:
        order = sorted(s, key=s.get, reverse=True)
        tops.append(set(order[:K]))
        n = len(order)
        for i, f in enumerate(order):
            rankpct.setdefault(f, []).append(1.0 - i / n)
    avg_rank = {f: float(np.mean(v)) for f, v in rankpct.items()}
    votes: dict[str, int] = {}
    for t in tops:
        for f in t:
            votes[f] = votes.get(f, 0) + 1
    cand = sorted((f for f, v in votes.items() if v >= 2),
                  key=lambda f: (-votes[f], -avg_rank[f]))
    picked = cand[:K]
    if len(picked) < K:  # 并集平均秩补齐满员 (r4 教训: 不留现金)
        rest = [f for f in sorted(avg_rank, key=avg_rank.get, reverse=True)
                if f not in picked]
        picked += rest[:K - len(picked)]
    return {f: avg_rank[f] for f in picked}


# ════════════════════════════════════════════════════════════════════
# §4B  EW3 三腿引擎 (TEST_PY004_EW3_300_W10)
#      腿级: R12=blend_calmar / XS=rawnav swing / RGM=exnav 相位切换+H veto
#      各腿独立共识 top-30 + 腿级 W10 swap (freed=n_swap/N 不归一, 研究版语义),
#      持仓层等权合并 (各 1/3 预算, 月末再平衡), 输出前整体归一 (快照和=1)。
# ════════════════════════════════════════════════════════════════════

def score_factors_swing(
    panels: dict[str, pd.DataFrame],
    monthly_returns: pd.DataFrame,
    month_ends: pd.DatetimeIndex,
    T_idx: int,
    swing_data: dict,
    kind: str,
    active_factors: set[str] | None = None,
) -> dict[str, float]:
    """摆动反转打分 top-K (资格门 = IC 点数, 与动量腿同门)."""
    if T_idx < LB:
        return {}
    T = month_ends[T_idx]
    out: dict[str, float] = {}
    for fkey, panel in panels.items():
        if active_factors is not None and fkey not in active_factors:
            continue
        ics = np.array([compute_ic(panel, monthly_returns, month_ends, t)
                        for t in range(T_idx - LB, T_idx)])
        ics = ics[~np.isnan(ics)]
        if len(ics) < max(3, LB // 3):
            continue
        entry = swing_data.get(kind, {}).get(fkey)
        if entry is None:
            continue
        sc = swing_score_at(entry[0], entry[1], T)
        if not np.isnan(sc):
            out[fkey] = float(sc)
    return dict(sorted(out.items(), key=lambda x: x[1], reverse=True)[:K])


def frac_down_at(swing_data: dict, T: pd.Timestamp) -> float:
    """池级摆动相位占比 (exnav 序列最近确认点为 H 的因子占比, PIT)."""
    from bisect import bisect_right
    vals = []
    for _, pv in swing_data.get("exnav", {}).values():
        conf_times = [x.confirmed_at for x in pv]
        k = bisect_right(conf_times, T)
        if k:
            vals.append(1.0 if pv[k - 1].kind == "H" else 0.0)
    return float(np.mean(vals)) if vals else np.nan


def select_leg_factors(
    leg: str,
    panels: dict[str, pd.DataFrame],
    monthly_returns: pd.DataFrame,
    month_ends: pd.DatetimeIndex,
    T_idx: int,
    swing_data: dict,
    active_factors: set[str] | None,
) -> dict[str, float]:
    if leg == "R12":
        return score_factors_blend_calmar(
            panels, monthly_returns, month_ends, T_idx, active_factors=active_factors)
    if leg == "XS":
        return score_factors_swing(
            panels, monthly_returns, month_ends, T_idx, swing_data, "rawnav",
            active_factors=active_factors)
    # RGM: frac_down >= θ → exnav 摆动反转 (出清期); 否则 ICCALMAR 动量
    fd = frac_down_at(swing_data, month_ends[T_idx])
    if fd == fd and fd >= REGIME_THETA:
        return score_factors_swing(
            panels, monthly_returns, month_ends, T_idx, swing_data, "exnav",
            active_factors=active_factors)
    return score_factors_blend_calmar(
        panels, monthly_returns, month_ends, T_idx, active_factors=active_factors)


def apply_hveto_leg(leg_state: dict, swing_data: dict, T: pd.Timestamp) -> None:
    """RGM 腿 H veto: (上一信号日, T] 内 exnav 新确认 H 的持有因子剔除
    (动量相位=逃顶 / 反转相位=回归完成了结)."""
    last = leg_state.get("last_signal")
    if not last or not leg_state["frozen"]:
        return
    last_ts = pd.Timestamp(last)
    vetoed = []
    for fkey in list(leg_state["frozen"]):
        entry = swing_data.get("exnav", {}).get(fkey)
        if entry is None:
            continue
        for pv in reversed(entry[1]):
            if pv.confirmed_at <= last_ts:
                break
            if pv.confirmed_at <= T and pv.kind == "H":
                vetoed.append(fkey)
                break
    for f in vetoed:
        leg_state["frozen"].pop(f, None)


def _combine_legs(legs_state: dict) -> dict[str, float]:
    """三腿持仓层等权合并 + 整体归一 (输出快照和=1)."""
    combined: dict[str, float] = {}
    for leg in EW3_LEGS:
        for s, w in legs_state[leg]["target"].items():
            combined[s] = combined.get(s, 0.0) + w / len(EW3_LEGS)
    total = sum(combined.values())
    if total > 0:
        combined = {s: round(w / total, 8) for s, w in combined.items()}
    return combined


def process_day_ew3(
    date: pd.Timestamp,
    is_month_end: bool,
    is_week_end: bool,
    n: int,
    panels: dict[str, pd.DataFrame],
    monthly_returns: pd.DataFrame,
    month_ends: pd.DatetimeIndex,
    me_idx: dict,
    mem_mat: pd.DataFrame | None,
    st_mat: pd.DataFrame,
    close: pd.DataFrame,
    factor_root: Path,
    legs_state: dict,
    me_active: dict | None,
    swing_data: dict,
) -> dict[str, float] | None:
    """EW3 单日: 月末三腿全量重选 / 周末腿级 swap (+RGM veto).
    返回合并目标持仓 (有变更) 或 None。legs_state 原地更新。"""
    members = get_universe_members_at(mem_mat, date)
    st_stocks = get_st_at(st_mat, date)
    delisted = get_delisted_at(close, date)

    if is_month_end:
        T_idx = me_idx.get(date)
        if T_idx is None or T_idx < LB:
            return None
        active = me_active.get(date) if me_active else None
        changed = False
        for leg in EW3_LEGS:
            st_leg = legs_state[leg]
            selected = select_leg_factors(
                leg, panels, monthly_returns, month_ends, T_idx, swing_data, active)
            if not selected:
                st_leg["frozen"], st_leg["target"] = {}, {}
                changed = True
                continue
            ic_w = ic_consensus_weights(
                panels, monthly_returns, month_ends, T_idx, selected)
            frozen = {f: ic_w.get(f, 0.0) for f in selected}
            consensus = build_consensus_mktz(
                panels, frozen, date, members, st_stocks, delisted)
            if consensus is None:
                continue
            target = select_top_n(consensus, n, set(st_leg["target"]))
            if not target:
                continue
            st_leg["frozen"], st_leg["target"] = frozen, target
            st_leg["last_signal"] = date.strftime("%Y-%m-%d")
            changed = True
        return _combine_legs(legs_state) if changed else None

    if not is_week_end:
        return None
    changed = False
    for leg in EW3_LEGS:
        st_leg = legs_state[leg]
        if not st_leg["frozen"]:
            continue
        if leg == "RGM":
            apply_hveto_leg(st_leg, swing_data, date)
            st_leg["last_signal"] = date.strftime("%Y-%m-%d")
            if not st_leg["frozen"]:
                continue
        consensus = build_consensus_daily(
            factor_root, st_leg["frozen"], date, members, st_stocks, delisted)
        if consensus is None:
            continue
        swap = buffer_band_swap(consensus, set(st_leg["target"]),
                                dict(st_leg["target"]), n, WEEKLY_N_PCT)
        if swap is None:
            continue
        sell, buy_w = swap
        for s in sell:                    # 研究版语义: 不归一, 保持漂移
            st_leg["target"].pop(s, None)
        st_leg["target"].update(buy_w)
        changed = True
    return _combine_legs(legs_state) if changed else None


def ic_consensus_weights(
    panels: dict[str, pd.DataFrame],
    monthly_returns: pd.DataFrame,
    month_ends: pd.DatetimeIndex,
    T_idx: int,
    selected: dict[str, float],
) -> dict[str, float]:
    """共识合成权重 = |过去 LB 月 IC 均值| (SPEC.4.6: IC 加权是稳定器, r3 证伪 swing 加权).

    注意: TRI 的 selected 值是平均秩 (非动量分), 共识权重必须另取 IC 口径。"""
    w = {}
    for fkey in selected:
        panel = panels.get(fkey)
        if panel is None:
            w[fkey] = 0.0
            continue
        ics = np.array([compute_ic(panel, monthly_returns, month_ends, t)
                        for t in range(T_idx - LB, T_idx)])
        ics = ics[~np.isnan(ics)]
        w[fkey] = abs(float(ics.mean())) if len(ics) else 0.0
    return w


def _consensus_core(
    factor_scores: dict[str, pd.Series],
    selected_factors: dict[str, float],
    membership_at: set[str] | None,
    st_stocks: set[str],
    delisted_stocks: set[str],
) -> pd.Series | None:
    """共识合成核心: zscore → 加权 → universe/ST/退市过滤."""
    ranks_dict: dict[str, pd.Series] = {}
    weights: dict[str, float] = {}
    for fkey, mscore in selected_factors.items():
        row = factor_scores.get(fkey)
        if row is None or row.empty:
            continue
        row = row.dropna()
        sd = float(row.std())
        ranks_dict[fkey] = (row - row.mean()) / sd if sd > 1e-12 else row * 0.0
        weights[fkey] = abs(mscore)
    if not ranks_dict:
        return None
    ranks_df = pd.DataFrame(ranks_dict)
    w_ser = pd.Series(weights)
    weighted_sum = ranks_df.mul(w_ser).sum(axis=1)
    weight_total = ranks_df.notna().astype(float).mul(w_ser).sum(axis=1)
    min_factors = max(3, len(selected_factors) // 3)
    factor_count = ranks_df.notna().sum(axis=1)
    eligible = (weight_total > 0) & (factor_count >= min_factors)
    consensus = (weighted_sum / weight_total).where(eligible)
    if membership_at:
        consensus = consensus.reindex(consensus.index.intersection(membership_at)).dropna()
    else:
        consensus = consensus.dropna()
    if consensus.empty:
        return None
    to_drop = consensus.index.intersection(st_stocks | delisted_stocks)
    if len(to_drop):
        consensus = consensus.drop(to_drop)
    return consensus if not consensus.empty else None


def build_consensus_mktz(
    panels: dict[str, pd.DataFrame],
    selected_factors: dict[str, float],
    date: pd.Timestamp,
    membership_at: set[str] | None,
    st_stocks: set[str],
    delisted_stocks: set[str],
) -> pd.Series | None:
    """月度共识: 从月末面板取截面."""
    scores: dict[str, pd.Series] = {}
    for fkey in selected_factors:
        fp = panels.get(fkey)
        if fp is not None and date in fp.index:
            scores[fkey] = fp.loc[date]
    return _consensus_core(scores, selected_factors, membership_at,
                           st_stocks, delisted_stocks)


def build_consensus_daily(
    factor_root: Path,
    selected_factors: dict[str, float],
    date: pd.Timestamp,
    membership_at: set[str] | None,
    st_stocks: set[str],
    delisted_stocks: set[str],
) -> pd.Series | None:
    """日度/周度共识: 从 CSV 加载当日截面 (D1/W10 微调用)."""
    scores: dict[str, pd.Series] = {}
    for fkey in selected_factors:
        s = load_factor_for_date(factor_root, fkey, date)
        if s is not None:
            scores[fkey] = s
    return _consensus_core(scores, selected_factors, membership_at,
                           st_stocks, delisted_stocks)


def select_top_n(
    consensus: pd.Series, n: int, prev_holdings: set[str],
) -> dict[str, float]:
    """Top-N 选股 + buffer monthly + score-weighted."""
    if prev_holdings:
        entry = list(consensus.nlargest(n).index)
        keep_zone = set(consensus.nlargest(int(n * BUFFER_MULT)).index)
        kept = ([s for s in entry if s in prev_holdings]
                + [s for s in prev_holdings
                   if s in keep_zone and s not in entry])
        fill = [s for s in entry if s not in kept]
        target = (kept + fill)[:n]
        top_n = consensus.reindex(target).dropna()
    else:
        top_n = consensus.nlargest(n)
    if top_n.empty:
        return {}
    raw_w = {s: max(float(top_n[s]), 0.0) for s in top_n.index}
    total = sum(raw_w.values())
    if total > 0:
        return {k: v / total for k, v in raw_w.items()}
    return {k: 1.0 / len(raw_w) for k in raw_w}


def buffer_band_swap(
    consensus: pd.Series,
    cur_holdings: set[str],
    cur_weights: dict[str, float],
    n: int,
    cap_pct: float,
) -> tuple[list[str], dict[str, float]] | None:
    """缓冲带配对换股. 返回 (卖出列表, {买入: 权重}) 或 None."""
    if not cur_holdings:
        return None
    entry = set(consensus.nlargest(n).index)
    exit_keep = set(consensus.nlargest(int(n * BUFFER_MULT)).index)
    drop_cand = [s for s in cur_holdings if s in consensus.index and s not in exit_keep]
    drop_cand += [s for s in cur_holdings if s not in consensus.index]
    add_cand = [s for s in entry if s not in cur_holdings]
    if not drop_cand or not add_cand:
        return None
    k_max = max(1, int(n * cap_pct))
    drop_rank = {s: consensus.get(s, -1.0) for s in drop_cand}
    drop = sorted(drop_cand, key=lambda s: drop_rank[s])[:k_max]
    add = sorted(add_cand, key=lambda s: consensus[s], reverse=True)[:len(drop)]
    if not add:
        return None
    n_swap = min(len(drop), len(add))
    sell = drop[:n_swap]
    buy = add[:n_swap]
    freed = n_swap / n  # 与 research 对齐: 按 n_swap/N 固定比例
    raw = {b: max(float(consensus.get(b, 0.0)), 0.0) for b in buy}
    tot = sum(raw.values())
    if tot > 1e-12:
        buy_w = {b: freed * raw[b] / tot for b in buy}
    else:
        buy_w = {b: 1.0 / n for b in buy}  # 与 research 对齐: fallback 用 1/N
    return sell, buy_w


# ════════════════════════════════════════════════════════════════════
# §5  PIT helpers + 主循环
# ════════════════════════════════════════════════════════════════════

def get_universe_members_at(
    membership_mat: pd.DataFrame | None, date: pd.Timestamp
) -> set[str] | None:
    if membership_mat is None or membership_mat.empty:
        return None
    earlier = membership_mat.index[membership_mat.index <= date]
    if len(earlier) == 0:
        return None
    return set(membership_mat.loc[earlier[-1]][
        membership_mat.loc[earlier[-1]] == 1.0].index)


def get_st_at(st_mat: pd.DataFrame, date: pd.Timestamp) -> set[str]:
    if st_mat.empty:
        return set()
    idx = st_mat.index[st_mat.index <= date]
    if len(idx) == 0:
        return set()
    row = st_mat.loc[idx[-1]]
    return set(row[row == 1.0].index)


def get_delisted_at(close: pd.DataFrame, date: pd.Timestamp) -> set[str]:
    if date not in close.index:
        return set()
    row = close.loc[date]
    return set(row[row.isna()].index)


def _apply_swap(
    cur_holdings: set[str],
    cur_weights: dict[str, float],
    swap: tuple[list[str], dict[str, float]],
) -> tuple[set[str], dict[str, float]]:
    """应用 swap 并归一化权重."""
    sell, buy_w = swap
    for s in sell:
        cur_holdings.discard(s)
        cur_weights.pop(s, None)
    for s, w in buy_w.items():
        cur_holdings.add(s)
        cur_weights[s] = w
    total = sum(cur_weights.values())
    if total > 0:
        cur_weights = {k: v / total for k, v in cur_weights.items()}
    return cur_holdings, cur_weights


def _process_day(
    date: pd.Timestamp,
    is_month_end: bool,
    is_week_end: bool,
    tune: str,
    n: int,
    panels: dict[str, pd.DataFrame],
    monthly_returns: pd.DataFrame,
    month_ends: pd.DatetimeIndex,
    me_idx: dict,
    mem_mat: pd.DataFrame | None,
    st_mat: pd.DataFrame,
    close: pd.DataFrame,
    factor_root: Path,
    frozen_factors: dict[str, float],
    cur_holdings: set[str],
    cur_weights: dict[str, float],
    me_active: dict[pd.Timestamp, set[str]] | None = None,
    swing_data: dict | None = None,
) -> tuple[dict[str, float] | None, dict[str, float], set[str], dict[str, float]]:
    """处理单日信号. 返回 (new_weights|None, frozen, holdings, weights)。

    me_active: {月末日期: 活跃因子集} — 月度打分只用该时点活跃因子 (PIT staleness)。
    None 表示不做 staleness 过滤 (退回全因子, 仅靠 IC 不足/无值的隐式降级)。
    frozen_factors 的值 = IC 共识权重 (TRI 口径: 选因子用平均秩, 配权用 |IC均值|,
    SPEC.4.6 — 周度微调 build_consensus_daily 直接复用该权重)。"""
    members = get_universe_members_at(mem_mat, date)
    st_stocks = get_st_at(st_mat, date)
    delisted = get_delisted_at(close, date)

    if is_month_end:
        T_idx = me_idx.get(date)
        if T_idx is None or T_idx < LB:
            return None, frozen_factors, cur_holdings, cur_weights
        active = me_active.get(date) if me_active else None
        if me_active and active is None:
            print(f"  [warn] {date.strftime('%Y-%m-%d')} 不在活跃因子预算范围"
                  f" (--force-date 越收盘价水位?), 本月退回全因子打分, 未做 staleness 剔除")
        selected = score_factors_tri_vote2(
            panels, monthly_returns, month_ends, T_idx, swing_data or {},
            active_factors=active)
        if not selected:
            return None, frozen_factors, cur_holdings, cur_weights
        ic_w = ic_consensus_weights(
            panels, monthly_returns, month_ends, T_idx, selected)
        selected = {f: ic_w.get(f, 0.0) for f in selected}
        consensus = build_consensus_mktz(
            panels, selected, date, members, st_stocks, delisted)
        if consensus is None:
            return None, frozen_factors, cur_holdings, cur_weights
        weights = select_top_n(consensus, n, cur_holdings)
        if not weights:
            return None, frozen_factors, cur_holdings, cur_weights
        return weights, selected, set(weights.keys()), dict(weights)

    if not frozen_factors:
        return None, frozen_factors, cur_holdings, cur_weights

    do_micro = False
    cap = WEEKLY_N_PCT
    if tune == "W10" and is_week_end and not is_month_end:
        do_micro = True
    elif tune == "D1" and not is_month_end:
        do_micro = True
        cap = DAILY_N_PCT

    if not do_micro:
        return None, frozen_factors, cur_holdings, cur_weights

    consensus = build_consensus_daily(
        factor_root, frozen_factors, date, members, st_stocks, delisted)
    if consensus is None:
        return None, frozen_factors, cur_holdings, cur_weights
    swap = buffer_band_swap(consensus, cur_holdings, cur_weights, n, cap)
    if swap is None:
        return None, frozen_factors, cur_holdings, cur_weights
    cur_holdings, cur_weights = _apply_swap(cur_holdings, cur_weights, swap)
    return cur_weights, frozen_factors, cur_holdings, cur_weights


def run_strategy(
    panels: dict[str, pd.DataFrame],
    close: pd.DataFrame,
    month_ends: pd.DatetimeIndex,
    calendar: pd.DatetimeIndex,
    membership_mats: dict[str, pd.DataFrame | None],
    st_mat: pd.DataFrame,
    factor_root: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    factor_watermark: pd.Timestamp,
    close_watermark: pd.Timestamp,
    factor_dates: dict[str, pd.DatetimeIndex],
    swing_data: dict | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """全量历史: 月度调仓 + D1/W10 逐日微调模拟. 返回 (个股持仓, 因子持仓)。

    强制推进: 不受因子 min 水位约束, 推进到 min(end, 收盘价水位) 前最后一个调仓日;
    每个历史调仓时点只用当时活跃因子 (PIT staleness) 计算动量与共识。"""
    monthly_returns = close.reindex(month_ends).pct_change()
    me_idx = {d: i for i, d in enumerate(month_ends)}
    watermark = close_watermark    # 仅受收盘价水位约束 (end 由 trade_days 另行 cap)
    trade_days = calendar[(calendar >= start) & (calendar <= end)
                          & (calendar <= watermark)]
    month_end_set = set(month_ends)
    week_end_set = compute_week_ends(calendar)
    me_active = (_build_me_active(month_ends, trade_days[0], trade_days[-1],
                                  factor_dates, calendar)
                 if len(trade_days) else {})
    print(f"  交易日: {len(trade_days)}, 推进水位(收盘价): {watermark.strftime('%Y-%m-%d')}"
          f", 因子min水位(仅参考): {factor_watermark.strftime('%Y-%m-%d')}")

    all_rows: list[dict] = []
    factor_rows: list[dict] = []
    prev_frozen: dict[str, dict[str, float]] = {}
    for uni_key, uni_cfg in UNIVERSES.items():
        alias = uni_cfg["alias"]
        n = uni_cfg["n"]
        tune = uni_cfg["tune"]
        engine = uni_cfg.get("engine", "TRI")
        base_uni = uni_key.rsplit("_", 1)[0]
        mem_mat = membership_mats.get(base_uni)
        frozen: dict[str, float] = {}
        holdings: set[str] = set()
        weights: dict[str, float] = {}
        legs_state = {leg: {"frozen": {}, "target": {}, "last_signal": None}
                      for leg in EW3_LEGS}
        uni_count = 0

        for date in trade_days:
            if engine == "EW3":
                new_w = process_day_ew3(
                    date, date in month_end_set, date in week_end_set, n,
                    panels, monthly_returns, month_ends, me_idx,
                    mem_mat, st_mat, close, factor_root,
                    legs_state, me_active, swing_data)
                # factor_rows 用三腿 frozen 合并 (IC 权重 ×1/3)
                frozen = {}
                for _leg in EW3_LEGS:
                    for _f, _w in legs_state[_leg]["frozen"].items():
                        frozen[_f] = frozen.get(_f, 0.0) + abs(_w) / len(EW3_LEGS)
            else:
                new_w, frozen, holdings, weights = _process_day(
                    date, date in month_end_set, date in week_end_set, tune, n,
                    panels, monthly_returns, month_ends, me_idx,
                    mem_mat, st_mat, close, factor_root,
                    frozen, holdings, weights, me_active=me_active,
                    swing_data=swing_data)
            if new_w is None:
                continue
            later = calendar[calendar > date]
            if len(later) == 0:
                continue
            trade_date = later[0]
            for stock, w in new_w.items():
                all_rows.append({
                    "factor_code": alias,
                    "trade_code": stock,
                    "dt": trade_date.strftime("%Y%m%d"),
                    "weight": round(w, 6),
                })
            if date in month_end_set and frozen and frozen != prev_frozen.get(alias):
                total_f = sum(abs(v) for v in frozen.values())
                for fkey, fscore in frozen.items():
                    factor_rows.append({
                        "factor_code": alias,
                        "trade_code": fkey,
                        "dt": trade_date.strftime("%Y%m%d"),
                        "weight": round(abs(fscore) / total_f, 6) if total_f > 0 else 0,
                    })
                prev_frozen[alias] = dict(frozen)
            uni_count += 1
        print(f"    {alias}: {uni_count} 个调仓日")

    return pd.DataFrame(all_rows), pd.DataFrame(factor_rows)


# ════════════════════════════════════════════════════════════════════
# §6  数据库落库
# ════════════════════════════════════════════════════════════════════

def write_to_db(
    df: pd.DataFrame,
    engine: sa.Engine,
    table: str,
    col_map: dict[str, str],
    pit_col: str,
    force_overwrite: bool = False,
    close_watermark: pd.Timestamp | None = None,
) -> tuple[int, int]:
    """落库. 返回 (written, skipped).

    每组 (factor_code, dt) 的写入策略取决于该调仓日 dt 是否"已执行" —— 以调仓当日
    15:00 收盘为界, 数据上等价于 dt 是否 <= close_watermark (收盘价水位):

    PIT_COLUMN 非空 / force_overwrite:
        无条件先 DELETE 再 INSERT (PIT 列记录写入时间可追溯; force 为人工覆盖).

    PIT_COLUMN 为空 (默认增量口径):
        · pending (dt > 水位, 执行日 15:00 收盘未到): 先 DELETE 再 INSERT —— 允许用更新
          ann 时间戳的因子数据刷新同一 dt 的目标仓位, 维持 PIT 最新 (库不存多版本 ann,
          只保留最新一版).
        · executed (dt <= 水位, 执行日 15:00 收盘已过): 已有记录不动, 只补尚不存在的组合
          —— 冻结当时真实成交的仓位, 事后再新的 ann 也不改写已执行历史.
        (close_watermark 为 None 时退回"executed 一律 skip-existing"的保守口径.)
    """
    if df.empty:
        return 0, 0
    fc_c = col_map["factor_code"]
    tc_c = col_map["trade_code"]
    dt_c = col_map["dt"]
    wt_c = col_map["weight"]
    use_pit = bool(pit_col)
    pit_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    wm_db = (close_watermark.strftime("%Y%m%d")
             if close_watermark is not None and close_watermark != pd.Timestamp.min
             else None)
    written = 0
    skipped = 0

    with engine.begin() as conn:
        for (fc, dt), grp in df.groupby(["factor_code", "dt"]):
            dt_db = dt.replace("-", "") if "-" in str(dt) else str(dt)
            # pending: 执行日 dt 收盘未 settle (dt > 水位) → 允许覆盖刷新; executed: dt <= 水位
            # → 冻结. dt_db / wm_db 均为 YYYYMMDD 字符串, 字典序即时间序。
            is_pending = wm_db is not None and dt_db > wm_db
            if use_pit or force_overwrite or is_pending:
                conn.execute(sa.text(
                    f"DELETE FROM {table} "
                    f"WHERE {fc_c} = :fc AND {dt_c} = :dt"
                ), {"fc": fc, "dt": dt_db})
            else:
                row_exists = conn.execute(sa.text(
                    f"SELECT 1 FROM {table} "
                    f"WHERE {fc_c} = :fc AND {dt_c} = :dt "
                    f"AND ROWNUM = 1"
                ), {"fc": fc, "dt": dt_db}).fetchone()
                if row_exists:
                    skipped += len(grp)
                    continue

            if use_pit:
                cols = f"{fc_c}, {tc_c}, {dt_c}, {wt_c}, {pit_col}"
                vals = (":fc, :tc, :dt, :w, "
                        "TO_TIMESTAMP(:pit, 'YYYY-MM-DD HH24:MI:SS')")
            else:
                cols = f"{fc_c}, {tc_c}, {dt_c}, {wt_c}"
                vals = ":fc, :tc, :dt, :w"

            for _, row in grp.iterrows():
                row_dt = row["dt"].replace("-", "") if "-" in str(row["dt"]) else str(row["dt"])
                params: dict = {
                    "fc": row["factor_code"],
                    "tc": row["trade_code"],
                    "dt": row_dt,
                    "w": float(row["weight"]),
                }
                if use_pit:
                    params["pit"] = pit_time
                conn.execute(sa.text(
                    f"INSERT INTO {table} ({cols}) VALUES ({vals})"
                ), params)
                written += 1

    return written, skipped


# ════════════════════════════════════════════════════════════════════
# §7  状态管理 (live 模式)
# ════════════════════════════════════════════════════════════════════

def load_state(path: Path) -> dict:
    if path.exists():
        with open(path) as f:
            return _json.load(f)
    return {}


def save_state(path: Path, state: dict) -> None:
    with open(path, "w") as f:
        _json.dump(state, f, ensure_ascii=False, indent=2)


def run_live(
    panels: dict[str, pd.DataFrame],
    close: pd.DataFrame,
    month_ends: pd.DatetimeIndex,
    calendar: pd.DatetimeIndex,
    membership_mats: dict[str, pd.DataFrame | None],
    st_mat: pd.DataFrame,
    factor_root: Path,
    factor_watermark: pd.Timestamp,
    close_watermark: pd.Timestamp,
    factor_dates: dict[str, pd.DatetimeIndex],
    state_file: Path,
    force_date: pd.Timestamp | None = None,
    swing_data: dict | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """增量模式: 追赶未处理的信号日, 输出新持仓. 返回 (个股持仓, 因子持仓)。

    水位一律推进到收盘价水位 (不再分强制推进时间窗, 见文件头口径说明): staleness 打分
    剔除掉队因子 + 当日因子截面缺失自动跳过, 已提供双重前视保护。每个调仓时点只用当时
    活跃因子。--force-date 用于人工补算指定信号日。"""
    monthly_returns = close.reindex(month_ends).pct_change()
    me_idx = {d: i for i, d in enumerate(month_ends)}
    month_end_set = set(month_ends)
    week_end_set = compute_week_ends(calendar)
    # [水位推进口径 2026-06-29] 一律用收盘价水位, 不再分强制推进时间窗 (见文件头口径说明)。
    watermark = close_watermark
    print(f"  [live] 推进水位: {watermark.strftime('%Y-%m-%d')}"
          f" (收盘价 {close_watermark.strftime('%Y-%m-%d')}, 因子min {factor_watermark.strftime('%Y-%m-%d')})")
    me_active = _build_me_active(
        month_ends, month_ends[0], close_watermark, factor_dates, calendar,
        log_lo=watermark - pd.DateOffset(months=3))

    state = load_state(state_file)
    all_rows: list[dict] = []
    factor_rows: list[dict] = []

    for uni_key, uni_cfg in UNIVERSES.items():
        alias = uni_cfg["alias"]
        n = uni_cfg["n"]
        tune = uni_cfg["tune"]
        base_uni = uni_key.rsplit("_", 1)[0]
        mem_mat = membership_mats.get(base_uni)

        # 恢复状态
        us = state.get(alias, {})
        engine = uni_cfg.get("engine", "TRI")
        frozen: dict[str, float] = us.get("frozen_factors", {})
        holdings: set[str] = set(us.get("cur_holdings", []))
        weights: dict[str, float] = us.get("cur_weights", {})
        legs_state = us.get("legs") or {
            leg: {"frozen": {}, "target": {}, "last_signal": None}
            for leg in EW3_LEGS}
        last_sig = pd.Timestamp(us["last_signal_date"]) if us.get("last_signal_date") else None
        prev_frozen = dict(frozen)

        if force_date is not None:
            if force_date not in calendar:
                print(f"  {alias}: {force_date.strftime('%Y-%m-%d')} 不是交易日, 跳过")
                continue
            unprocessed = pd.DatetimeIndex([force_date])
            print(f"  {alias}: --force-date {force_date.strftime('%Y-%m-%d')} (覆盖重算)")
        elif last_sig:
            unprocessed = calendar[(calendar > last_sig) & (calendar <= watermark)]
        else:
            recent_me = month_ends[month_ends <= watermark]
            if len(recent_me) == 0:
                print(f"  {alias}: 无可用月末, 跳过")
                continue
            unprocessed = calendar[calendar >= recent_me[-1]]
            unprocessed = unprocessed[unprocessed <= watermark]

        last_sig_str = last_sig.strftime("%Y-%m-%d") if last_sig else "None"
        if len(unprocessed) == 0:
            print(f"  [{alias}] last_sig={last_sig_str}, 已追赶到水位"
                  f" {watermark.strftime('%Y-%m-%d')}, 无新信号")
            continue

        # [调仓/微调判定日志 2026-06-29] 打印每个被判为调仓的日期 + 判定类型 + 执行日。
        _WD = "一二三四五六日"
        print(f"  [{alias}] last_sig={last_sig_str} → 水位 {watermark.strftime('%Y-%m-%d')}"
              f", 待处理 {len(unprocessed)} 日"
              f" [{unprocessed[0].strftime('%Y-%m-%d')} ~ {unprocessed[-1].strftime('%Y-%m-%d')}]"
              f" (tune={tune})")
        new_count = 0
        n_major = n_micro = n_skip = n_idle = 0
        processed_until = last_sig
        # committed = 最后一个"执行日已 settle"信号处理后的状态快照。pending 边界信号 (执行日
        # 收盘仍未到, trade_date > 水位) 的状态变更不并入 committed、也不推进 last_sig, 使其
        # 下次运行仍从同一 baseline 重算 —— 保证多次刷新幂等 (月末 buffer 始终锚定"调仓前
        # 持仓", 不会在自身上一次产出上反复叠加)。
        committed = (dict(frozen), set(holdings), dict(weights),
                     _json.loads(_json.dumps(legs_state)))
        for date in unprocessed:
            # 判定动作类型 (与 _process_day 内分支顺序严格一致: 月末优先, 再周/日微调)
            is_me = date in month_end_set
            is_we = date in week_end_set
            if is_me:
                kind = "月末大调"
            elif tune == "W10" and is_we:
                kind = "周末微调W10"
            elif tune == "D1":
                kind = "日度微调D1"
            else:
                kind = None  # 非调仓日

            later = calendar[calendar > date]
            trade_date = later[0] if len(later) else None
            # 执行日已 settle (trade_date <= 收盘价水位, 即调仓日 15:00 收盘已过) 才提交为
            # 已处理; pending 边界不提交, 下次重算刷新 (DB 侧 pending 允许覆盖, executed 冻结)。
            settled = trade_date is not None and trade_date <= watermark

            if engine == "EW3":
                new_w = process_day_ew3(
                    date, is_me, is_we, n,
                    panels, monthly_returns, month_ends, me_idx,
                    mem_mat, st_mat, close, factor_root,
                    legs_state, me_active, swing_data)
                frozen = {}
                for _leg in EW3_LEGS:
                    for _f, _w in legs_state[_leg]["frozen"].items():
                        frozen[_f] = frozen.get(_f, 0.0) + abs(_w) / len(EW3_LEGS)
            else:
                new_w, frozen, holdings, weights = _process_day(
                    date, is_me, is_we, tune, n,
                    panels, monthly_returns, month_ends, me_idx,
                    mem_mat, st_mat, close, factor_root,
                    frozen, holdings, weights, me_active=me_active,
                    swing_data=swing_data)
            if settled:
                processed_until = date
                committed = (dict(frozen), set(holdings), dict(weights),
                             _json.loads(_json.dumps(legs_state)))

            dstr = f"{date.strftime('%Y-%m-%d')} 周{_WD[date.weekday()]}"
            if new_w is None:
                if kind is None:
                    n_idle += 1
                else:
                    n_skip += 1
                    reason = "未满LB/无共识/月末截面缺失" if is_me else "无持仓基底/当日截面缺失"
                    print(f"    {dstr} → {kind}: 跳过(无产出, {reason})")
                continue

            if trade_date is None:
                print(f"    {dstr} → {kind}: 命中但无次一交易日(日历边界), 不落库")
                continue
            for stock, w in new_w.items():
                all_rows.append({
                    "factor_code": alias,
                    "trade_code": stock,
                    "dt": trade_date.strftime("%Y%m%d"),
                    "weight": round(w, 6),
                })
            extra = ""
            if is_me and frozen and frozen != prev_frozen:
                total_f = sum(abs(v) for v in frozen.values())
                for fkey, fscore in frozen.items():
                    factor_rows.append({
                        "factor_code": alias,
                        "trade_code": fkey,
                        "dt": trade_date.strftime("%Y%m%d"),
                        "weight": round(abs(fscore) / total_f, 6) if total_f > 0 else 0,
                    })
                prev_frozen = dict(frozen)
                extra = f", 当选因子 {len(frozen)} 个 (top1={next(iter(frozen))})"
            if is_me:
                n_major += 1
            else:
                n_micro += 1
            tag = "" if settled else " [pending, 执行日收盘前可刷新]"
            print(f"    {dstr} → {kind}: 执行日(T+1) {trade_date.strftime('%Y-%m-%d')}"
                  f", 持仓 {len(new_w)} 只{extra}{tag}")
            new_count += 1

        c_frozen, c_holdings, c_weights, c_legs = committed
        state[alias] = {
            "frozen_factors": c_frozen,
            "cur_holdings": sorted(c_holdings),
            "cur_weights": c_weights,
            "legs": c_legs if engine == "EW3" else None,
            "last_signal_date": processed_until.strftime("%Y-%m-%d")
                                if processed_until else "",
        }
        print(f"  [{alias}] 汇总: 处理 {len(unprocessed)} 日 → 月末大调 {n_major}"
              f", 微调 {n_micro}, 调仓日无产出 {n_skip}, 非调仓日 {n_idle}"
              f"; 落库调仓日 {new_count}")

    save_state(state_file, state)
    print(f"  状态已保存: {state_file}")
    return pd.DataFrame(all_rows), pd.DataFrame(factor_rows)


# ════════════════════════════════════════════════════════════════════
# §8  入口
# ════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="FSR factor_swing_r5 — standalone 双策略 (TEST_PY004 TRI + EW3)")
    parser.add_argument("--factor-root", default="",
                        help="因子数据根目录 (默认: §0 FACTOR_ROOT)")
    parser.add_argument("--wind-dsn", default="",
                        help="Wind Oracle DSN (默认: §0 WIND_DSN)")
    parser.add_argument("--mode", choices=["full", "live"], default="",
                        help="full=全量历史; live=增量定时 (默认: §0 MODE)")
    parser.add_argument("--output", default="",
                        help="CSV 输出路径 (默认: §0 OUTPUT_CSV)")
    parser.add_argument("--start", default="",
                        help="起始日 (full 模式, 默认: §0 START_DATE)")
    parser.add_argument("--end", default="",
                        help="截止日 (full 模式, 默认=今天)")
    parser.add_argument("--universes", default="",
                        help="universe 过滤, 逗号分隔 (如 300_W10,800_D1; 空=全部)")
    parser.add_argument("--state-file", default="",
                        help="live 模式状态文件路径 (默认: §0 STATE_FILE)")
    parser.add_argument("--force-date", default="",
                        help="手动强制重算指定信号日 (live 模式, 如 2026-06-17); "
                             "跳过水位/已处理检查, DB 落库强制覆盖")
    parser.add_argument("--log-file", default="",
                        help="日志文件路径 (默认: §0 LOG_FILE)")
    parser.add_argument("--dry-run", action="store_true",
                        help="仅检查水位, 不输出")
    args = parser.parse_args()

    # CLI 覆盖 §0 持久化配置 (CLI 非空时优先)
    script_dir = Path(__file__).resolve().parent
    factor_root_str = args.factor_root or FACTOR_ROOT
    wind_dsn        = args.wind_dsn    or WIND_DSN
    mode            = args.mode        or MODE
    start_date      = args.start       or START_DATE
    output_csv      = args.output      or OUTPUT_CSV or str(script_dir / "positions.csv")
    state_file      = args.state_file  or STATE_FILE or str(script_dir / "fsr_tri_state.json")
    log_file_str    = args.log_file    or LOG_FILE   or str(script_dir / "factor_swing_r5.log")

    if not factor_root_str:
        print("ERROR: 需要 --factor-root 或在 §0 配置 FACTOR_ROOT", file=sys.stderr)
        return 1
    if not wind_dsn:
        print("ERROR: 需要 --wind-dsn 或在 §0 配置 WIND_DSN", file=sys.stderr)
        return 1

    # 日志: stdout + 文件双写 (追加模式)
    log_path = Path(log_file_str)
    log_fh = open(log_path, "a", encoding="utf-8")
    _orig_stdout = sys.stdout

    class _Tee:
        def __init__(self, terminal, fh):
            self.terminal = terminal
            self.fh = fh
        def write(self, data):
            self.terminal.write(data)
            self.fh.write(data)
        def flush(self):
            self.terminal.flush()
            self.fh.flush()

    sys.stdout = _Tee(_orig_stdout, log_fh)  # type: ignore[assignment]
    print(f"\n{'─' * 60}")
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 启动")

    factor_root = Path(factor_root_str)
    if not factor_root.exists():
        print(f"ERROR: 因子目录不存在: {factor_root}", file=sys.stderr)
        return 1

    end_date = args.end or datetime.now().strftime("%Y-%m-%d")
    force_date = pd.Timestamp(args.force_date) if args.force_date else None
    if force_date and mode != "live":
        print("ERROR: --force-date 仅用于 live 模式", file=sys.stderr)
        return 1

    # universe 过滤: CLI --universes > §0 ACTIVE_UNIVERSES > 全部
    global UNIVERSES
    uni_filter = args.universes
    if uni_filter:
        keep = {u.strip() for u in uni_filter.split(",")}
        UNIVERSES = {k: v for k, v in UNIVERSES.items() if k in keep}
    elif ACTIVE_UNIVERSES:
        UNIVERSES = {k: v for k, v in UNIVERSES.items() if k in ACTIVE_UNIVERSES}
    if not UNIVERSES:
        print(f"ERROR: 无有效 universe", file=sys.stderr)
        return 1

    mode_label = "全量历史" if mode == "full" else "增量定时"
    print(f"=== FSR factor_swing_r5 Standalone TEST_PY004 TRI+EW3 ({mode_label}) ===")
    print(f"  因子目录: {factor_root}")
    print(f"  日志文件: {log_path}")
    print(f"  状态文件: {state_file}")
    print(f"  Universe: {list(UNIVERSES.keys())}")
    if mode == "full":
        print(f"  区间: {start_date} → {end_date}")
    print()

    # [1] 连接数据库
    print("[1/6] 连接数据库 ...")
    engine = sa.create_engine(wind_dsn)
    with engine.connect() as conn:
        conn.execute(sa.text("SELECT 1 FROM DUAL"))
    print(f"  Wind: 连接成功")
    out_engine = None
    if OUTPUT_DSN:
        out_engine = sa.create_engine(OUTPUT_DSN)
        with out_engine.connect() as conn:
            conn.execute(sa.text("SELECT 1 FROM DUAL"))
        print(f"  Output: 连接成功")

    # [2] 因子注册表 (PIT)
    print("[2/6] 加载因子注册表 ...")
    factor_registry = load_factor_registry(out_engine, factor_root)
    if not factor_registry:
        print("ERROR: 无可用因子 (DB 查询为空且 factor_root 无子目录)", file=sys.stderr)
        return 1

    # [3] 交易日历 + 收盘价
    print("[3/6] 加载交易日历 + 收盘价 ...")
    calendar = load_trading_calendar(engine)
    data_start = (pd.Timestamp(start_date) - pd.DateOffset(years=SERIES_BUFFER_YEARS)).strftime("%Y%m%d")
    data_end = end_date.replace("-", "")
    close = load_adj_close(engine, data_start, data_end)
    close_watermark = close.index[-1] if len(close) else pd.Timestamp.min
    print(f"  收盘价: {close.shape}, 水位: {close_watermark.strftime('%Y-%m-%d')}")

    cal_in_range = calendar[(calendar >= close.index[0]) & (calendar <= close.index[-1])]
    # [月末口径 2026-07-01 修复] 月末必须从完整未来日历 calendar 推导 (与 week_end 一致),
    # 不能用被收盘价水位截断的 cal_in_range —— 否则当月真月末数据未到位时, 最新可得交易日
    # 会被误判为月末, 提前触发一次月末大调 (T+1 落库), 待真月末数据到位后再触发一次, 造成
    # 重复月末调仓 (如 6.29 被当成 6 月末 → 落 6.30, 6.30 真月末 → 落 7.1)。是否可交易由
    # 水位 (unprocessed <= watermark) 单独把关, 与"日历上哪天是月末"解耦。
    month_ends = compute_month_ends(calendar)

    # [4] 因子面板 (月末)
    print("[4/6] 加载因子面板 ...")
    panels, factor_watermark, factor_dates = load_factor_panels(
        factor_root, cal_in_range, factor_registry)
    if not panels:
        print("ERROR: 无因子数据", file=sys.stderr)
        return 1

    # 推进水位: 强制推进口径 = 收盘价水位 (full / live 窗内); 因子 min 水位仅作参考,
    # 不再作为硬闸 — 避免单个掉队因子绑架全局 (详见 §1 STALE_THRESHOLD_DAYS)。
    push_watermark = close_watermark
    latest_me = month_ends[month_ends <= push_watermark]
    print(f"\n  推进水位(收盘价): {push_watermark.strftime('%Y-%m-%d')}")
    print(f"  因子 min 水位(仅参考, 不卡推进): {factor_watermark.strftime('%Y-%m-%d')}")
    print(f"  最新可出信号月末: "
          f"{latest_me[-1].strftime('%Y-%m-%d') if len(latest_me) else 'N/A'}")

    if args.dry_run:
        print("\n[dry-run] 仅水位检查, 退出")
        return 0

    # [5] 成分股 + ST
    print("[5/6] 加载成分股 + ST ...")
    membership_mats: dict[str, pd.DataFrame | None] = {}
    base_unis = set()
    for uni_key, cfg in UNIVERSES.items():
        base = uni_key.rsplit("_", 1)[0]
        base_unis.add(base)

    st_df = load_st_status(engine)
    st_mat = build_st_matrix(st_df, cal_in_range)
    print(f"  ST 矩阵: {st_mat.shape}")

    for base in sorted(base_unis):
        cfg = next(v for k, v in UNIVERSES.items() if k.startswith(base))
        if cfg["indices"] is None:
            membership_mats[base] = None
        else:
            idx_members = pd.DataFrame()
            for idx_code in cfg["indices"]:
                idx_members = pd.concat(
                    [idx_members, load_index_members(engine, [idx_code])],
                    ignore_index=True)
            idx_members = idx_members.drop_duplicates(
                subset=["S_CON_WINDCODE", "S_CON_INDATE"])
            membership_mats[base] = build_membership_matrix(idx_members, cal_in_range)
            print(f"  {base} 成分股矩阵: {membership_mats[base].shape}")

    # [5.5] TRI: 因子净值序列 + RWPD 摆动检测 (全量重算, PIT 由 confirmed_at 保证)
    print("\n[5.5/6] 构造摆动序列 (RAWNAV/EXNAV + RWPD W%d) ..." % RWPD_W)
    bmk_close = load_index_close(engine, BMK_INDEX, data_start, data_end)
    print(f"  基准指数 {BMK_INDEX}: {len(bmk_close)} 日")
    swing_data = build_swing_data(
        panels, close, bmk_close, membership_mats.get("300"), month_ends)

    # [6] 运行策略
    print("\n[6/6] 运行策略 ...")
    if mode == "full":
        result, factor_result = run_strategy(
            panels, close, month_ends, calendar, membership_mats, st_mat,
            factor_root, pd.Timestamp(start_date), pd.Timestamp(end_date),
            factor_watermark, close_watermark, factor_dates,
            swing_data=swing_data)
    else:
        result, factor_result = run_live(
            panels, close, month_ends, calendar, membership_mats, st_mat,
            factor_root, factor_watermark, close_watermark, factor_dates,
            Path(state_file), force_date=force_date, swing_data=swing_data)

    if result.empty and factor_result.empty:
        print("\n无调仓记录产出")
        return 0

    # --- 个股持仓输出 ---
    if not result.empty:
        output_path = Path(output_csv)
        result.to_csv(output_path, index=False)
        print(f"\n  个股 CSV: {output_path} ({len(result)} 条)")

    # --- 因子持仓输出 ---
    if not factor_result.empty:
        factor_csv_path = Path(output_csv).with_name("factor_positions.csv")
        factor_result.to_csv(factor_csv_path, index=False)
        print(f"  因子 CSV: {factor_csv_path} ({len(factor_result)} 条)")

    # --- DB 落库 ---
    if out_engine is not None:
        force_ow = bool(force_date)
        if OUTPUT_TABLE and not result.empty:
            print(f"  落库: {OUTPUT_TABLE} ...")
            n_w, n_s = write_to_db(
                result, out_engine, OUTPUT_TABLE, COLUMN_MAP, PIT_COLUMN,
                force_overwrite=force_ow, close_watermark=close_watermark)
            msg = f"    个股: 写入 {n_w} 条"
            if n_s:
                msg += f", 跳过 {n_s} 条"
            if force_ow:
                msg += " [force]"
            print(msg)
        if FACTOR_OUTPUT_TABLE and not factor_result.empty:
            print(f"  落库: {FACTOR_OUTPUT_TABLE} ...")
            n_w, n_s = write_to_db(
                factor_result, out_engine, FACTOR_OUTPUT_TABLE,
                FACTOR_COLUMN_MAP, FACTOR_PIT_COLUMN,
                force_overwrite=force_ow, close_watermark=close_watermark)
            msg = f"    因子: 写入 {n_w} 条"
            if n_s:
                msg += f", 跳过 {n_s} 条"
            if force_ow:
                msg += " [force]"
            print(msg)

    # 汇总
    print(f"\n=== 完成 ===")
    if not result.empty:
        print(f"  个股持仓: {len(result)} 条")
        for alias in sorted(result["factor_code"].unique()):
            cnt = (result["factor_code"] == alias).sum()
            dates = result.loc[result["factor_code"] == alias, "dt"].nunique()
            print(f"    {alias}: {cnt} 条, {dates} 个调仓日")
    if not factor_result.empty:
        print(f"  因子持仓: {len(factor_result)} 条")
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 结束")

    return 0


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=FutureWarning)
    sys.exit(main())
