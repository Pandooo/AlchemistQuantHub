"""股票池分组计算模块 (⚠️ 数据源已失效, 待切换到 gild)。

原实现依赖 tushare 日频成分股+行情, 2026-Q2 tushare 全面退役后两个源均不存在.
调用本模块的 skill (目前仅 skills/archive) 会在 load_index_members/load_market_data
触发 FileNotFoundError. 修复方向: 改为 .cache/gild/cn_eq_index_members/ +
.cache/gild/cn_eq_stock_quote_1d/, 字段差异见各自 README.

原路径 (已废弃):
  - .cache/tushare/cn_eq_index_members/basic_index/{pool_code}/
  - .cache/tushare/cn_eq_stock_mktinfo_1d/
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from common.cache_path import CACHE_ROOT

# ⚠️ 两个路径在当前数据布局下不存在; 保留符号便于追踪, 使用处已改抛错
_IDX_BASE = CACHE_ROOT / "tushare" / "cn_eq_index_members" / "basic_index"
_MKT_BASE = CACHE_ROOT / "tushare" / "cn_eq_stock_mktinfo_1d"


# ── 成分股加载 ──────────────────────────────────────────────


def load_index_members(pool_code: str) -> dict[pd.Timestamp, set[str]]:
    """加载指数成分股快照，返回 {date: {stock_codes}} 字典。"""
    idx_dir = _IDX_BASE / pool_code
    if not idx_dir.is_dir():
        raise FileNotFoundError(f"指数 {pool_code} 成分数据不存在: {idx_dir}")
    parts = [pd.read_parquet(str(f)) for f in sorted(idx_dir.glob("*.parquet"))]
    idx_all = pd.concat(parts, ignore_index=True)
    idx_all["trade_date"] = pd.to_datetime(idx_all["trade_date"], format="%Y%m%d")
    snap: dict[pd.Timestamp, set[str]] = {}
    for d, g in idx_all.groupby("trade_date"):
        snap[d] = set(g["con_code"])
    return snap


def nearest_members(
    snap: dict[pd.Timestamp, set[str]],
    snap_dates: list[pd.Timestamp],
    dt: pd.Timestamp,
) -> set[str]:
    """返回 dt 当日或之前最近的成分股集合。"""
    best = None
    for d in snap_dates:
        if d <= dt:
            best = d
        else:
            break
    return snap.get(best, set()) if best else set()


# ── 行情数据加载 ─────────────────────────────────────────────


def load_market_data(
    years: list[int], stock_universe: set[str] | None = None
) -> pd.DataFrame:
    """加载指定年份的月末复权收盘价，返回 pivot 表 (date × symbol)。"""
    frames = []
    for y in years:
        fp = _MKT_BASE / f"{y}.parquet"
        if fp.exists():
            chunk = pd.read_parquet(
                str(fp),
                columns=["ts_code", "trade_date", "close", "adj_factor"],
            )
            if stock_universe:
                chunk = chunk[chunk["ts_code"].isin(stock_universe)]
            frames.append(chunk)
    if not frames:
        raise FileNotFoundError("无股票行情数据")

    mkt = pd.concat(frames, ignore_index=True)
    mkt["trade_date"] = pd.to_datetime(mkt["trade_date"], format="%Y%m%d")
    mkt["adj_close"] = pd.to_numeric(mkt["close"], errors="coerce") * pd.to_numeric(
        mkt["adj_factor"], errors="coerce"
    )
    mkt["ym"] = mkt["trade_date"].dt.to_period("M")
    mkt_me = mkt.sort_values("trade_date").groupby(["ts_code", "ym"]).tail(1)
    pivot = mkt_me.pivot_table(index="trade_date", columns="ts_code", values="adj_close")
    return pivot.sort_index()


# ── 核心计算 ─────────────────────────────────────────────────


def compute_pool_group_nav(
    factor_df: pd.DataFrame,
    pool_code: str,
    start: str | None = None,
    end: str | None = None,
    n_groups: int = 10,
) -> pd.DataFrame:
    """计算指定股票池下的分组累计净值。

    Args:
        factor_df: 因子宽表 (index=DatetimeIndex, columns=symbol, values=factor_value)
        pool_code: 指数代码 (如 '000300.SH')
        start/end: 日期范围 (YYYYMMDD 或 YYYY-MM-DD)
        n_groups: 分组数量

    Returns:
        DataFrame columns=G1..G{n_groups}, index=DatetimeIndex, values=累计净值
    """
    factor_df = factor_df.copy()
    factor_df.index = pd.to_datetime(factor_df.index)
    factor_df = factor_df.sort_index()
    if start:
        factor_df = factor_df[factor_df.index >= pd.Timestamp(str(start))]
    if end:
        factor_df = factor_df[factor_df.index <= pd.Timestamp(str(end))]
    if len(factor_df) < 2:
        raise ValueError("因子数据不足")

    factor_stocks = set(factor_df.columns)

    # 加载成分股
    snap = load_index_members(pool_code)
    snap_dates = sorted(snap.keys())

    # 加载行情
    years = sorted(set(factor_df.index.year))
    close_pivot = load_market_data(years, factor_stocks)

    # 逐期计算分组收益
    factor_dates = factor_df.index.tolist()
    group_rets: list[dict[str, float]] = []
    ret_dates: list[pd.Timestamp] = []

    for i in range(len(factor_dates) - 1):
        dt = factor_dates[i]
        next_dt = factor_dates[i + 1]
        members = nearest_members(snap, snap_dates, dt)
        fvals = factor_df.loc[dt].dropna()
        if members:
            fvals = fvals[fvals.index.isin(members)]
        if len(fvals) < n_groups:
            group_rets.append({f"G{g + 1}": 0.0 for g in range(n_groups)})
            ret_dates.append(next_dt)
            continue

        ranked = fvals.rank(method="first")
        n_stocks = len(ranked)
        assignments: dict[int, list[str]] = {}
        for stock, rv in ranked.items():
            g = min(int((rv - 1) / n_stocks * n_groups), n_groups - 1) + 1
            assignments.setdefault(g, []).append(stock)

        p0_candidates = close_pivot.loc[:dt]
        p1_candidates = close_pivot.loc[:next_dt]
        if len(p0_candidates) == 0 or len(p1_candidates) == 0:
            group_rets.append({f"G{g + 1}": 0.0 for g in range(n_groups)})
            ret_dates.append(next_dt)
            continue
        period_ret = p1_candidates.iloc[-1] / p0_candidates.iloc[-1] - 1

        row: dict[str, float] = {}
        for g in range(1, n_groups + 1):
            stocks = assignments.get(g, [])
            r = period_ret.reindex(stocks).dropna()
            row[f"G{g}"] = float(r.mean()) if len(r) > 0 else 0.0
        group_rets.append(row)
        ret_dates.append(next_dt)

    if not group_rets:
        raise ValueError("无法计算分组收益")

    nav_df = pd.DataFrame(group_rets, index=pd.DatetimeIndex(ret_dates, name="date"))
    for c in nav_df.columns:
        nav_df[c] = (1 + nav_df[c]).cumprod()
    return nav_df


def compute_pool_ic_series(
    factor_df: pd.DataFrame,
    pool_code: str,
    start: str | None = None,
    end: str | None = None,
) -> pd.DataFrame:
    """计算指定股票池下的 IC 序列 (Rank IC)。

    Args:
        factor_df: 因子宽表 (index=DatetimeIndex, columns=symbol, values=factor_value)
        pool_code: 指数代码
        start/end: 日期范围

    Returns:
        DataFrame columns=['date', 'rank_ic'], 每行一个因子换仓期的截面 Rank IC
    """
    factor_df = factor_df.copy()
    factor_df.index = pd.to_datetime(factor_df.index)
    factor_df = factor_df.sort_index()
    if start:
        factor_df = factor_df[factor_df.index >= pd.Timestamp(str(start))]
    if end:
        factor_df = factor_df[factor_df.index <= pd.Timestamp(str(end))]
    if len(factor_df) < 2:
        raise ValueError("因子数据不足")

    factor_stocks = set(factor_df.columns)

    # 加载成分股
    snap = load_index_members(pool_code)
    snap_dates = sorted(snap.keys())

    # 加载行情
    years = sorted(set(factor_df.index.year))
    close_pivot = load_market_data(years, factor_stocks)

    factor_dates = factor_df.index.tolist()
    ic_dates = []
    ic_vals = []

    for i in range(len(factor_dates) - 1):
        dt = factor_dates[i]
        next_dt = factor_dates[i + 1]
        members = nearest_members(snap, snap_dates, dt)
        fvals = factor_df.loc[dt].dropna()
        if members:
            fvals = fvals[fvals.index.isin(members)]
        if len(fvals) < 30:
            continue

        # 计算 forward return
        p0_candidates = close_pivot.loc[:dt]
        p1_candidates = close_pivot.loc[:next_dt]
        if len(p0_candidates) == 0 or len(p1_candidates) == 0:
            continue
        period_ret = p1_candidates.iloc[-1] / p0_candidates.iloc[-1] - 1

        shared = fvals.index.intersection(period_ret.dropna().index)
        if len(shared) < 30:
            continue

        rank_ic = float(fvals[shared].rank().corr(period_ret[shared].rank()))
        if not np.isnan(rank_ic):
            ic_dates.append(dt)
            ic_vals.append(rank_ic)

    if not ic_dates:
        raise ValueError("IC 序列为空")

    return pd.DataFrame({"date": ic_dates, "rank_ic": ic_vals})
