"""
Barra CNE6 数据加载模块。

从本地缓存加载所有所需数据，统一为 (date × stock) panel 格式。
数据源: gild (聚源) + Wind 一致预期。
"""

from __future__ import annotations

import pandas as pd
import numpy as np
from pathlib import Path

from qlib.factors.fundamental import align_fundamental_to_dates

from .algo_config import (
    CACHE, MARKET_INDEX, INDUSTRY_STANDARD, MIN_LIST_DAYS,
)


# ── 工具 ─────────────────────────────────────────────

def _load_yearly_parquets(directory: Path, years: range) -> pd.DataFrame:
    """加载按年分片的 parquet 文件并合并。"""
    frames = []
    for y in years:
        p = directory / f"{y}.parquet"
        if p.exists():
            frames.append(pd.read_parquet(p))
    if not frames:
        raise FileNotFoundError(f"No parquet files in {directory} for years {years}")
    return pd.concat(frames, ignore_index=True)


def _gild_to_ts_code(secu_code: str, exchange: str) -> str:
    """gild (secucode, exchange) → ts_code 格式 (如 000001.SZ)。"""
    return f"{secu_code}.{exchange}"


def _add_ts_code(df: pd.DataFrame) -> pd.DataFrame:
    """为 gild DataFrame 添加 ts_code 列。"""
    df = df.copy()
    df["ts_code"] = df["secu_code"] + "." + df["exchange"]
    return df


def _add_ts_code_valuation(df: pd.DataFrame) -> pd.DataFrame:
    """为 gild valuation DataFrame 添加 ts_code 列 (列名不同)。"""
    df = df.copy()
    df["ts_code"] = df["secucode"] + "." + df["exchange"]
    return df


def _to_panel(df: pd.DataFrame, date_col: str, code_col: str,
              value_col: str) -> pd.DataFrame:
    """长表转宽表 (date × stock)。"""
    df = df[[date_col, code_col, value_col]].copy()
    if df[date_col].dtype in ("int64", "Int64", "int32"):
        df[date_col] = pd.to_datetime(df[date_col].astype(str), format="%Y%m%d")
    else:
        df[date_col] = pd.to_datetime(df[date_col])
    return df.pivot_table(index=date_col, columns=code_col,
                          values=value_col, aggfunc="first")


# ── 行情数据 (gild/cn_eq_stock_quote_1d) ────────────

def _load_quote(start_year: int, end_year: int) -> pd.DataFrame:
    """加载 gild 日行情数据。"""
    directory = CACHE / "gild" / "cn_eq_stock_quote_1d"
    df = _load_yearly_parquets(directory, range(start_year, end_year + 1))
    df = _add_ts_code(df)
    # 计算涨跌幅 (gild 无 pct_chg 字段)
    df["pct_chg"] = (df["close_price"] - df["prev_close"]) / df["prev_close"]
    return df


def load_stock_returns(start_year: int = 2005, end_year: int = 2026) -> pd.DataFrame:
    """加载个股日收益率 (小数)，返回 (date × stock)。"""
    df = _load_quote(start_year, end_year)
    panel = _to_panel(df, "trading_day", "ts_code", "pct_chg")
    return panel.sort_index()


def load_stock_close(start_year: int = 2005, end_year: int = 2026) -> pd.DataFrame:
    """加载个股日收盘价，返回 (date × stock)。"""
    df = _load_quote(start_year, end_year)
    return _to_panel(df, "trading_day", "ts_code", "close_price").sort_index()


def load_market_returns(start_year: int = 2005, end_year: int = 2026) -> pd.Series:
    """加载中证全指日收益率，返回 Series (date → return)。

    CSI 全指 (000985) 从 2005-12 起才有数据。当 start_year < 2005 时，
    用流通市值加权的个股收益率合成市场代理收益率，拼接到 CSI 全指前面。
    """
    INDEX_START_YEAR = 2005
    directory = CACHE / "gild" / "cn_eq_index_quote"
    frames = []
    for y in range(max(start_year, INDEX_START_YEAR), end_year + 1):
        p = directory / f"{y}.parquet"
        if p.exists():
            frames.append(pd.read_parquet(p))
    if not frames:
        raise FileNotFoundError(f"No index data in {directory}")
    df = pd.concat(frames, ignore_index=True)

    # 筛选中证全指 (MARKET_INDEX 格式: "000985.CSI"，gild 用 secu_code="000985")
    idx_code = MARKET_INDEX.split(".")[0]
    df = df[df["secu_code"] == idx_code].copy()
    df["trading_day"] = pd.to_datetime(df["trading_day"])
    # change_pct 已是百分比形式 (如 -0.70 表示 -0.70%)
    s = df.set_index("trading_day")["change_pct"].sort_index() / 100.0

    # ── 回退: 2005 之前用流通市值加权个股收益合成 ──
    if start_year < INDEX_START_YEAR:
        stock_ret = load_stock_returns(start_year, INDEX_START_YEAR - 1)
        circ_mv = load_circ_mv(start_year, INDEX_START_YEAR - 1)
        common = sorted(set(stock_ret.columns) & set(circ_mv.columns))
        sr, mv = stock_ret[common], circ_mv.reindex(columns=common)
        mv_filled = mv.ffill()
        proxy = (sr * mv_filled).sum(axis=1) / mv_filled.sum(axis=1)
        proxy = proxy.dropna()
        proxy.name = s.name if hasattr(s, "name") else None
        s = pd.concat([proxy, s]).sort_index()
        s = s[~s.index.duplicated(keep="last")]
        print(f"  市场收益率回退: 合成 {start_year}~{INDEX_START_YEAR-1} "
              f"({len(proxy)} 日), 总计 {len(s)} 日")
    return s


# ── 估值数据 (gild/cn_eq_stock_valuation_1d) ────────

def _load_valuation(start_year: int, end_year: int) -> pd.DataFrame:
    """加载 gild 估值数据。"""
    directory = CACHE / "gild" / "cn_eq_stock_valuation_1d"
    df = _load_yearly_parquets(directory, range(start_year, end_year + 1))
    df = _add_ts_code_valuation(df)
    return df


def load_total_mv(start_year: int = 2005, end_year: int = 2026) -> pd.DataFrame:
    """总市值 (万元)，(date × stock)。"""
    df = _load_valuation(start_year, end_year)
    df["total_mv"] = df["totalmv"] / 10000.0  # 元 → 万元
    return _to_panel(df, "tradingday", "ts_code", "total_mv").sort_index()


def load_circ_mv(start_year: int = 2005, end_year: int = 2026) -> pd.DataFrame:
    """流通市值 (万元)，(date × stock)。"""
    df = _load_valuation(start_year, end_year)
    df["circ_mv"] = df["negotiablemv"] / 10000.0  # 元 → 万元
    return _to_panel(df, "tradingday", "ts_code", "circ_mv").sort_index()


def load_turnover(start_year: int = 2005, end_year: int = 2026) -> pd.DataFrame:
    """日换手率 (成交额/总市值)，(date × stock)。"""
    # 需要 quote (turnover_value) 和 valuation (totalmv)
    quote_dir = CACHE / "gild" / "cn_eq_stock_quote_1d"
    quote_df = _load_yearly_parquets(quote_dir, range(start_year, end_year + 1))
    quote_df = _add_ts_code(quote_df)

    val_df = _load_valuation(start_year, end_year)

    # 构建换手率: turnover_value / totalmv
    tv_panel = _to_panel(quote_df, "trading_day", "ts_code", "turnover_value").sort_index()
    mv_panel = _to_panel(val_df, "tradingday", "ts_code", "totalmv").sort_index()

    # 对齐日期和列
    common_dates = tv_panel.index.intersection(mv_panel.index)
    common_cols = sorted(set(tv_panel.columns) & set(mv_panel.columns))
    turnover = tv_panel.loc[common_dates, common_cols] / mv_panel.loc[common_dates, common_cols]
    # 转为百分比
    return (turnover * 100.0).sort_index()


def load_pb(start_year: int = 2005, end_year: int = 2026) -> pd.DataFrame:
    """市净率，(date × stock)。"""
    df = _load_valuation(start_year, end_year)
    return _to_panel(df, "tradingday", "ts_code", "pb").sort_index()


# ── 行业分类 (gild/cn_eq_stock_industry) ─────────────

def load_industry_map() -> pd.DataFrame:
    """
    加载一级行业分类.

    Returns:
        DataFrame with columns: secucode, firstindustryname, infopubldate
        仅含 standard=INDUSTRY_STANDARD 的记录 (默认 37 = 中信 2019 新版, 33 行业含综合金融).
    """
    p = CACHE / "gild" / "cn_eq_stock_industry" / "classification.parquet"
    df = pd.read_parquet(p)
    sub = df[df["standard"] == INDUSTRY_STANDARD].copy()
    sub["infopubldate"] = pd.to_datetime(sub["infopubldate"])
    return sub[["secucode", "firstindustryname", "infopubldate", "ifperformed"]].copy()


def get_industry_at_date(industry_df: pd.DataFrame, date: pd.Timestamp,
                         stocks: list[str]) -> dict[str, str]:
    """
    获取给定日期每只股票的中信一级行业（避免前视偏差）。

    Args:
        industry_df: load_industry_map() 返回值
        date: 查询日期
        stocks: 股票代码列表 (ts_code 格式如 '000001.SZ')

    Returns:
        {ts_code: industry_name}
    """
    code_map = {code: code.split(".")[0] for code in stocks}

    valid = industry_df[industry_df["infopubldate"] <= date].copy()
    latest = (valid.sort_values(["secucode", "ifperformed", "infopubldate"],
                                ascending=[True, False, False])
              .drop_duplicates(subset=["secucode"], keep="first"))
    secu_to_ind = dict(zip(latest["secucode"], latest["firstindustryname"]))

    result = {}
    for ts_code in stocks:
        secu = code_map[ts_code]
        if secu in secu_to_ind:
            result[ts_code] = secu_to_ind[secu]
    return result


# ── 财务数据 (gild/cn_eq_stock_fininfo) ──────────────

def load_gild_fininfo(table: str, period: str,
                      start_year: int = 2005, end_year: int = 2026) -> pd.DataFrame:
    """
    加载聚源财务数据。

    Args:
        table: 'bs', 'is', 'cf'
        period: 'MRQ', 'TTM', 'Q'

    Returns:
        DataFrame (长表格式)
    """
    directory = CACHE / "gild" / "cn_eq_stock_fininfo" / table / period
    return _load_yearly_parquets(directory, range(start_year, end_year + 1))


# ── 分红数据 (gild/cn_eq_stock_dividinfo) ────────────

def load_dividend_info() -> pd.DataFrame:
    """加载分红数据。"""
    p = CACHE / "gild" / "cn_eq_stock_dividinfo" / "all.parquet"
    return pd.read_parquet(p)


# ── 基础信息 (gild/cn_eq_stock_basicinfo) ────────────

def load_basicinfo() -> pd.DataFrame:
    """加载股票基础信息（上市日期等）。

    返回 DataFrame 含 ts_code, list_date 列 (兼容下游代码)。
    """
    p = CACHE / "gild" / "cn_eq_stock_basicinfo" / "all.parquet"
    df = pd.read_parquet(p)
    df["ts_code"] = df["secucode"] + "." + df["exchange"]
    df["list_date"] = pd.to_datetime(df["listeddate"])
    return df


def load_st_info() -> pd.DataFrame:
    """加载 ST 状态信息。"""
    p = CACHE / "gild" / "cn_eq_stock_st" / "all.parquet"
    return pd.read_parquet(p)


def load_suspension_info() -> pd.DataFrame:
    """加载停牌信息."""
    p = CACHE / "gild" / "cn_eq_stock_suspension" / "all.parquet"
    if not p.exists():
        return pd.DataFrame()
    return pd.read_parquet(p)


# ── 流通股本 (gild/cn_eq_stock_freefloat) ────────────
# 📖原文附录p40: IGRO = 流通股本增长率 (非 CAPEX!)

def load_freefloat_events() -> pd.DataFrame:
    """加载自由流通股本变更事件表."""
    p = CACHE / "gild" / "cn_eq_stock_freefloat" / "all.parquet"
    if not p.exists():
        return pd.DataFrame()
    df = pd.read_parquet(p)
    df["ts_code"] = df["secucode"] + "." + df["exchange"]
    return df


def load_forecast_panels(
    trade_dates: pd.DatetimeIndex,
    start_year: int = 2006,
    end_year: int = 2026,
) -> dict[str, pd.DataFrame]:
    """🆕 v3 加载朝阳永续一致预期 (TTM 滚动), 返回 dict of (date × stock) panel.

    路径: .cache/mkt/cn_eq_stock_forecast/{year}.parquet
    覆盖: 2006-2026 (21 年), 2024 覆盖 6,470 只股票 (vs Wind FY1+综合 3,214)

    字段:
        con_np_yoy_roll   净利润同比增长率 (TTM 滚动)  → EGRLF
        con_or_yoy_roll   营业收入同比增长率            → SGRLF
        con_npcgrate_2y_roll  净利润 2 年复合增长率     (备选)
        con_eps_roll      预期 EPS (TTM)              → ETOPF
        con_np_roll       预期净利润 (TTM)
    """
    frames = []
    base = CACHE / "mkt" / "cn_eq_stock_forecast"
    for y in range(start_year, end_year + 1):
        p = base / f"{y}.parquet"
        if p.exists():
            frames.append(pd.read_parquet(p))
    if not frames:
        return {}
    df = pd.concat(frames, ignore_index=True)
    df["trade_date"] = pd.to_datetime(df["trade_date"])

    FIELDS = ["con_np_yoy_roll", "con_or_yoy_roll", "con_npcgrate_2y_roll",
              "con_eps_roll", "con_np_roll"]
    panels = {}
    for col in FIELDS:
        if col not in df.columns:
            continue
        panel = df.pivot_table(index="trade_date", columns="trade_code",
                                values=col, aggfunc="last")
        # 对齐到交易日 (朝阳永续含非交易日数据, 用 ffill 补齐)
        panel = panel.reindex(trade_dates, method="ffill")
        panels[col] = panel
    return panels


def load_sharestru_events() -> pd.DataFrame:
    """加载股本结构事件表 (含 totalshares 总股本)."""
    p = CACHE / "gild" / "cn_eq_stock_sharestru" / "all.parquet"
    if not p.exists():
        return pd.DataFrame()
    df = pd.read_parquet(p, columns=[
        "secucode", "exchange", "enddate", "infopubldate", "totalshares"])
    df["ts_code"] = df["secucode"] + "." + df["exchange"]
    return df


def build_annual_total_shares_panels(
    trade_dates: pd.DatetimeIndex,
    n_years: int = 5,
) -> list[pd.DataFrame]:
    """构建过去 N 年年度总股本面板 (从远到近).

    📖江海 §B.13 SGRLF 需要每股营业收入增长率.
    由 sharestru.totalshares 按报告期 (enddate=12/31) 和 PIT 披露日构建.
    """
    df = load_sharestru_events()
    if df.empty:
        return [pd.DataFrame(np.nan, index=trade_dates, columns=[])
                for _ in range(n_years)]
    df["enddate"] = pd.to_datetime(df["enddate"])
    df["infopubldate"] = pd.to_datetime(df["infopubldate"])
    df = df.dropna(subset=["totalshares"]).copy()
    annual = df[df["enddate"].dt.month == 12].copy()
    annual["year"] = annual["enddate"].dt.year
    yearly = (annual.sort_values(["ts_code", "year", "infopubldate"])
              .groupby(["ts_code", "year"], as_index=False)
              .agg(totalshares=("totalshares", "last"),
                   f_ann_date=("infopubldate", "last")))
    yearly["end_date"] = pd.to_datetime(yearly["year"].astype(str) + "-12-31")
    yearly = yearly.sort_values(["ts_code", "end_date"])

    panels: list[pd.DataFrame | None] = [None] * n_years
    for k in range(n_years):
        shift_n = n_years - 1 - k
        if shift_n == 0:
            panel = align_fundamental_to_dates(
                yearly, trade_dates, value_col="totalshares", date_col="f_ann_date")
        else:
            parts = []
            for code, grp in yearly.groupby("ts_code"):
                if len(grp) > shift_n:
                    parts.append(grp.iloc[:-shift_n])
            if parts:
                shifted = pd.concat(parts, ignore_index=True)
                panel = align_fundamental_to_dates(
                    shifted, trade_dates, value_col="totalshares", date_col="f_ann_date")
            else:
                panel = pd.DataFrame(np.nan, index=trade_dates, columns=[])
        panels[k] = panel
    return panels


def build_annual_freefloat_panels(
    trade_dates: pd.DatetimeIndex,
    n_years: int = 5,
) -> list[pd.DataFrame]:
    """构建过去 N 年的年度自由流通股本面板 (从远到近).

    用于 IGRO = 过去 5 年流通股本对时间回归斜率 / 均值. 📖原文附录p40
    每个财年末 (12/31) 取最后一条 changedate <= 年末 的 adjfreefloats;
    用 infopubldate 作为 PIT 披露日对齐到交易日 (避免前视).
    """
    df = load_freefloat_events()
    if df.empty:
        return [pd.DataFrame(np.nan, index=trade_dates, columns=[])
                for _ in range(n_years)]

    df = df[df["adjfreefloats"].notna()].copy()
    df["changedate"] = pd.to_datetime(df["changedate"])
    df["infopubldate"] = pd.to_datetime(df["infopubldate"])
    df["year"] = df["changedate"].dt.year
    # 取每年每只股票最后一条变更 (changedate 最大, 年末状态)
    yearly = (df.sort_values(["ts_code", "year", "changedate"])
              .groupby(["ts_code", "year"], as_index=False)
              .agg(adjfreefloats=("adjfreefloats", "last"),
                   f_ann_date=("infopubldate", "last")))
    # 把 year 强制为年报口径的 end_date=12/31
    yearly["end_date"] = pd.to_datetime(yearly["year"].astype(str) + "-12-31")
    yearly = yearly.sort_values(["ts_code", "end_date"])
    yearly["rank"] = yearly.groupby("ts_code").cumcount()

    panels: list[pd.DataFrame | None] = [None] * n_years
    for k in range(n_years):
        shift_n = n_years - 1 - k
        if shift_n == 0:
            panel = align_fundamental_to_dates(
                yearly, trade_dates,
                value_col="adjfreefloats", date_col="f_ann_date")
        else:
            parts = []
            for code, grp in yearly.groupby("ts_code"):
                if len(grp) > shift_n:
                    parts.append(grp.iloc[:-shift_n])
            if parts:
                shifted = pd.concat(parts, ignore_index=True)
                panel = align_fundamental_to_dates(
                    shifted, trade_dates,
                    value_col="adjfreefloats", date_col="f_ann_date")
            else:
                panel = pd.DataFrame(np.nan, index=trade_dates, columns=[])
        panels[k] = panel
    return panels


# ── Wind 一致预期 ────────────────────────────────────

def load_wind_consensus(start_year: int = 2005, end_year: int = 2026) -> pd.DataFrame:
    """
    加载 Wind 一致预期数据。

    过滤条件: consen_data_cycle_typ=263001000 (综合), s_est_yeartype=FY1
    返回长表: est_dt, wind_code, eps_avg, eps_dev, net_profit_avg, s_est_avgdps
    """
    directory = CACHE / "wind" / "cn_eq_stock_consensus"
    df = _load_yearly_parquets(directory, range(start_year, end_year + 1))
    mask = (df["consen_data_cycle_typ"] == "263001000")
    df = df[mask].copy()
    df["est_dt"] = pd.to_datetime(df["est_dt"])
    return df


def build_consensus_panels(
    start_year: int, end_year: int,
    trade_dates: pd.DatetimeIndex,
    stocks: list[str],
) -> dict[str, pd.DataFrame]:
    """
    构建一致预期面板 (date × stock)。

    从 Wind 一致预期数据中提取 FY1 和 FY2 的 EPS/DPS/EPS_STD，
    按 est_dt 对齐到交易日 (ffill)。

    Returns:
        dict with keys: eps_fy1, dps_fy1, eps_std_fy1, eps_fy2
    """
    df = load_wind_consensus(start_year, end_year)

    result = {}
    for yeartype, suffix in [("FY1", "fy1"), ("FY2", "fy2")]:
        sub = df[df["s_est_yeartype"] == yeartype].copy()
        if sub.empty:
            continue

        fields = [("eps_avg", f"eps_{suffix}"),
                  ("s_est_avgdps", f"dps_{suffix}"),
                  ("eps_dev", f"eps_std_{suffix}")]
        if yeartype == "FY1":
            fields += [
                ("net_profit_upgrade", "upgrade_fy1"),
                ("net_profit_downgrade", "downgrade_fy1"),
                ("net_profit_maintain", "maintain_fy1"),
            ]

        for col, name in fields:
            if col not in sub.columns:
                continue
            panel = sub.pivot_table(
                index="est_dt", columns="wind_code",
                values=col, aggfunc="last")
            panel = panel.reindex(trade_dates, method="ffill")
            panel = panel.reindex(columns=stocks)
            result[name] = panel

    return result


# ── 股票池构建 ────────────────────────────────────────

_ST_ENTER_TYPES = {1, 3, 5, 7, 8, 9, 10, 12, 14}   # 进入 ST/PT/退市整理等风险警示状态
_ST_EXIT_TYPES = {2, 4, 6, 11, 13, 15}             # 撤销各类 ST / 高风险 / 叠加 ST
_DELIST_TYPES = {9}                                # 退市整理期 (视为退市起始)


def build_stock_universe(
    trade_dates: pd.DatetimeIndex,
    all_stocks: list[str],
    stock_returns: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """
    构建每日可用股票池 (bool mask). 📖原文上篇 p12 "删除掉停牌、ST、上市不满 6 个月的股票"

    剔除:
      - 上市不满 MIN_LIST_DAYS 交易日 (📖SPEC §4.1, 原文 p12)
      - ST/*ST/PT/高风险警示/叠加 ST/退市整理期 (基于 cn_eq_stock_st 事件流)
      - 已退市日期后 (listedstate=9 + quote 最后交易日推断, 或 st type=9 退市整理期)
      - 停牌日期段 (cn_eq_stock_suspension)
      - 停牌单日 (returns 为 NaN) 保留由调用方按需处理

    Args:
        trade_dates: 交易日序列
        all_stocks: 股票 (ts_code) 列表
        stock_returns: (可选) 日收益率面板, 用于退市日代理 (取该股最后非 NaN 日)

    Returns:
        (date × stock) bool DataFrame, True = 可用
    """
    basicinfo = load_basicinfo()
    list_dates = dict(zip(basicinfo["ts_code"], basicinfo["list_date"]))
    # listedstate: 1=上市, 9=退市, 5=暂停上市
    listed_state = dict(zip(basicinfo["ts_code"], basicinfo["listedstate"]))

    try:
        st_df = load_st_info()
    except Exception:
        st_df = pd.DataFrame()
    try:
        susp_df = load_suspension_info()
    except Exception:
        susp_df = pd.DataFrame()

    mask = pd.DataFrame(True, index=trade_dates, columns=all_stocks)

    # 1) 上市不满 126 交易日 (MIN_LIST_DAYS); 用 BDay 明确交易日偏移.
    offset = pd.offsets.BDay(MIN_LIST_DAYS)
    for stock in all_stocks:
        ld = list_dates.get(stock)
        if ld is None:
            mask[stock] = False
            continue
        threshold = ld + offset
        mask.loc[mask.index < threshold, stock] = False

    # 2) ST/PT/高风险等事件流过滤
    if not st_df.empty and "infopubldate" in st_df.columns:
        st_df = st_df.copy()
        st_df["ts_code"] = st_df["secucode"] + "." + st_df["exchange"]
        st_df["event_date"] = pd.to_datetime(st_df["infopubldate"])
        st_df = st_df.dropna(subset=["event_date"])
        stock_set = set(all_stocks)
        for ts_code, grp in st_df.groupby("ts_code"):
            if ts_code not in stock_set:
                continue
            grp = grp.sort_values("event_date")
            # 依次累积 ST 状态: 进入 → True 段, 退出 → False 段
            is_st = False
            seg_start = None
            for _, row in grp.iterrows():
                t = int(row["specialtradetype"]) if pd.notna(row["specialtradetype"]) else -1
                d = row["event_date"]
                if t in _ST_ENTER_TYPES and not is_st:
                    is_st = True
                    seg_start = d
                elif t in _ST_EXIT_TYPES and is_st:
                    # 关闭一个 ST 区间 [seg_start, d)
                    if seg_start is not None:
                        seg_mask = (mask.index >= seg_start) & (mask.index < d)
                        mask.loc[seg_mask, ts_code] = False
                    is_st = False
                    seg_start = None
            # 最后仍处于 ST 状态 → 一直到最后
            if is_st and seg_start is not None:
                mask.loc[mask.index >= seg_start, ts_code] = False

    # 3) 退市处理: 对 listedstate=9 (已退市) 的股票, 取其行情最后日期之后全部 False.
    if stock_returns is not None:
        for stock in all_stocks:
            if listed_state.get(stock) == 9 and stock in stock_returns.columns:
                col = stock_returns[stock]
                last_valid = col.last_valid_index()
                if last_valid is not None:
                    mask.loc[mask.index > last_valid, stock] = False

    # 4) 停牌过滤: suspension 表含 suspenddate ~ resumptiondate 区间
    if not susp_df.empty and {"suspenddate", "secucode", "exchange"}.issubset(susp_df.columns):
        susp_df = susp_df.copy()
        susp_df["ts_code"] = susp_df["secucode"] + "." + susp_df["exchange"]
        susp_df["suspenddate"] = pd.to_datetime(susp_df["suspenddate"], errors="coerce")
        susp_df["resumptiondate"] = pd.to_datetime(susp_df["resumptiondate"], errors="coerce")
        stock_set = set(all_stocks)
        for ts_code, grp in susp_df.groupby("ts_code"):
            if ts_code not in stock_set:
                continue
            for _, row in grp.iterrows():
                sd = row["suspenddate"]
                rd = row["resumptiondate"]
                if pd.isna(sd):
                    continue
                # 未复牌或多日停牌: 锁到复牌前一日; 单日停牌 sd 当日即停止
                end_exclusive = rd if pd.notna(rd) else mask.index.max() + pd.Timedelta(days=1)
                seg = (mask.index >= sd) & (mask.index < end_exclusive)
                mask.loc[seg, ts_code] = False

    return mask
