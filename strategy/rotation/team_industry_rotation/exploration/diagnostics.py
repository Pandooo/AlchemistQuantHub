#!/usr/bin/env python3
"""TEAM strategy replication diagnostics.

This script is research-specific. It does not change strategy rules or matrix
data. It reads existing round artifacts plus matrix inputs, then writes
diagnostic CSV/JSON/MD files under rounds/rN/diagnostics/.
"""

from __future__ import annotations

import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

import argparse
import importlib.util
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[6]
RESEARCH_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from quant_core.data.adapter import MatrixAdapter  # noqa: E402


INDUSTRY_OBIDS = [f"CI005{i:03d}" for i in range(1, 31)]
START_DATE = "2012-03-01"
FUND_START_DATE = "2013-01-01"
END_DATE = "2026-05-22"
ANNUAL_DAYS = 252.0


P36_RANKS = {
    "CI005001": {"trend": 21, "crowd": 27, "composite": 27, "financial": 26, "analyst": 16, "analyst_z": 28, "roe_z": 14, "fund": 28},
    "CI005002": {"trend": 20, "crowd": 18, "composite": 13, "financial": 13, "analyst": 17, "analyst_z": 25, "roe_z": 16, "fund": 27},
    "CI005003": {"trend": 25, "crowd": 28, "composite": 15, "financial": 15, "analyst": 27, "analyst_z": 13, "roe_z": 28, "fund": 6},
    "CI005004": {"trend": 15, "crowd": 23, "composite": 18, "financial": 23, "analyst": 7, "analyst_z": 8, "roe_z": 6, "fund": 23},
    "CI005005": {"trend": 17, "crowd": 26, "composite": 12, "financial": 12, "analyst": 15, "analyst_z": 9, "roe_z": 11, "fund": 20},
    "CI005006": {"trend": 27, "crowd": 19, "composite": 19, "financial": 16, "analyst": 18, "analyst_z": 24, "roe_z": 25, "fund": 22},
    "CI005007": {"trend": 11, "crowd": 14, "composite": 2, "financial": 3, "analyst": 2, "analyst_z": 18, "roe_z": 1, "fund": 16},
    "CI005008": {"trend": 24, "crowd": 25, "composite": 26, "financial": 25, "analyst": 20, "analyst_z": 23, "roe_z": 22, "fund": 14},
    "CI005009": {"trend": 18, "crowd": 15, "composite": 4, "financial": 6, "analyst": 4, "analyst_z": 5, "roe_z": 9, "fund": 10},
    "CI005010": {"trend": 23, "crowd": 13, "composite": 17, "financial": 18, "analyst": 13, "analyst_z": 3, "roe_z": 19, "fund": 12},
    "CI005011": {"trend": 22, "crowd": 21, "composite": 9, "financial": 4, "analyst": 26, "analyst_z": 26, "roe_z": 24, "fund": 18},
    "CI005012": {"trend": 19, "crowd": 24, "composite": 25, "financial": 27, "analyst": 8, "analyst_z": 10, "roe_z": 3, "fund": 8},
    "CI005013": {"trend": 10, "crowd": 2, "composite": 10, "financial": 10, "analyst": 3, "analyst_z": 16, "roe_z": 4, "fund": 11},
    "CI005014": {"trend": 1, "crowd": 17, "composite": 23, "financial": 22, "analyst": 24, "analyst_z": 15, "roe_z": 18, "fund": 3},
    "CI005015": {"trend": 2, "crowd": 6, "composite": 28, "financial": 27, "analyst": 14, "analyst_z": 17, "roe_z": 13, "fund": 13},
    "CI005016": {"trend": 12, "crowd": 4, "composite": 1, "financial": 1, "analyst": 5, "analyst_z": 1, "roe_z": 2, "fund": 7},
    "CI005017": {"trend": 16, "crowd": 10, "composite": 20, "financial": 21, "analyst": 9, "analyst_z": 21, "roe_z": 10, "fund": 26},
    "CI005018": {"trend": 6, "crowd": 7, "composite": 16, "financial": 17, "analyst": 10, "analyst_z": 11, "roe_z": 15, "fund": 21},
    "CI005019": {"trend": 4, "crowd": 3, "composite": 5, "financial": 8, "analyst": 1, "analyst_z": 6, "roe_z": 7, "fund": 24},
    "CI005020": {"trend": 8, "crowd": 11, "composite": 3, "financial": 5, "analyst": 11, "analyst_z": 4, "roe_z": 5, "fund": 9},
    "CI005021": {"trend": 9, "crowd": 5, "composite": 11, "financial": 11, "analyst": 6, "analyst_z": 20, "roe_z": 8, "fund": 19},
    "CI005022": {"trend": 3, "crowd": 1, "composite": 7, "financial": 6, "analyst": 19, "analyst_z": 12, "roe_z": 17, "fund": 2},
    "CI005023": {"trend": 7, "crowd": 16, "composite": 8, "financial": 9, "analyst": 12, "analyst_z": 7, "roe_z": 12, "fund": 25},
    "CI005024": {"trend": 5, "crowd": 8, "composite": 6, "financial": 1, "analyst": 21, "analyst_z": 27, "roe_z": 21, "fund": 17},
    "CI005025": {"trend": 26, "crowd": 12, "composite": 21, "financial": 20, "analyst": 25, "analyst_z": 2, "roe_z": 26, "fund": 4},
    "CI005026": {"trend": 28, "crowd": 22, "composite": 22, "financial": 19, "analyst": 22, "analyst_z": 14, "roe_z": 27, "fund": 15},
    "CI005027": {"trend": 14, "crowd": 9, "composite": 24, "financial": 24, "analyst": 28, "analyst_z": 22, "roe_z": 20, "fund": 5},
    "CI005028": {"trend": 13, "crowd": 20, "composite": 14, "financial": 14, "analyst": 23, "analyst_z": 19, "roe_z": 23, "fund": 1},
}


def load_strategy_module():
    path = RESEARCH_DIR / "exploration" / "strategy.py"
    spec = importlib.util.spec_from_file_location("team_strategy_module", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load strategy module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["team_strategy_module"] = module
    spec.loader.exec_module(module)
    return module


def dedupe(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.loc[:, ~frame.columns.duplicated(keep="last")]


def clean_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        x = float(value)
    except Exception:
        return None
    if math.isnan(x) or math.isinf(x):
        return None
    return x


def annualized_return(returns: pd.Series) -> float:
    r = pd.Series(returns).dropna()
    if r.empty:
        return float("nan")
    total = float((1.0 + r).prod())
    if total <= 0:
        return float("nan")
    return total ** (ANNUAL_DAYS / len(r)) - 1.0


def nav_from_returns(returns: pd.Series) -> pd.Series:
    r = pd.Series(returns).fillna(0.0)
    return (1.0 + r).cumprod()


def drawdown(nav: pd.Series) -> pd.Series:
    return nav / nav.cummax() - 1.0


def max_drawdown(returns: pd.Series) -> float:
    nav = nav_from_returns(returns)
    if nav.empty:
        return float("nan")
    return float(drawdown(nav).min())


def ann_vol(returns: pd.Series) -> float:
    r = pd.Series(returns).dropna()
    return float(r.std(ddof=0) * math.sqrt(ANNUAL_DAYS)) if len(r) else float("nan")


def sharpe_like(returns: pd.Series) -> float:
    ar = annualized_return(returns)
    vol = ann_vol(returns)
    return ar / vol if vol and math.isfinite(vol) and vol != 0 else float("nan")


def relative_metrics(strategy_ret: pd.Series, benchmark_ret: pd.Series) -> dict[str, float]:
    aligned = pd.concat(
        [strategy_ret.rename("strategy"), benchmark_ret.rename("benchmark")], axis=1
    ).dropna()
    if aligned.empty:
        return {}
    active = aligned["strategy"] - aligned["benchmark"]
    relative_ret = (1.0 + aligned["strategy"]) / (1.0 + aligned["benchmark"]) - 1.0
    relative_nav = nav_from_returns(relative_ret)
    tracking_error = float(active.std(ddof=0) * math.sqrt(ANNUAL_DAYS))
    information_ratio = (
        float(active.mean() / active.std(ddof=0) * math.sqrt(ANNUAL_DAYS))
        if active.std(ddof=0) != 0
        else float("nan")
    )
    return {
        "annualized_return": annualized_return(aligned["strategy"]),
        "benchmark_annualized_return": annualized_return(aligned["benchmark"]),
        "annualized_excess_return": annualized_return(relative_ret),
        "annualized_excess_return_diff": annualized_return(aligned["strategy"])
        - annualized_return(aligned["benchmark"]),
        "excess_max_drawdown": float(drawdown(relative_nav).min()),
        "tracking_error": tracking_error,
        "information_ratio": information_ratio,
        "relative_nav_end": float(relative_nav.iloc[-1]),
    }


def metric_row(name: str, returns: pd.Series, benchmark_ret: pd.Series | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "name": name,
        "start": str(pd.Series(returns).dropna().index.min().date()) if len(pd.Series(returns).dropna()) else None,
        "end": str(pd.Series(returns).dropna().index.max().date()) if len(pd.Series(returns).dropna()) else None,
        "n": int(pd.Series(returns).dropna().shape[0]),
        "annualized_return": annualized_return(returns),
        "annualized_vol": ann_vol(returns),
        "max_drawdown": max_drawdown(returns),
        "sharpe": sharpe_like(returns),
        "nav_end": float(nav_from_returns(returns).iloc[-1]) if len(pd.Series(returns).dropna()) else float("nan"),
    }
    if benchmark_ret is not None:
        row.update(relative_metrics(returns, benchmark_ret))
    return row


def select(row: pd.Series, n: int, high_good: bool) -> tuple[list[str], list[str]]:
    clean = row.dropna()
    if clean.empty:
        return [], []
    ascending = not high_good
    ordered = list(clean.sort_values(ascending=ascending).index)
    long_names = ordered[:n]
    short_names = ordered[-n:]
    return long_names, short_names


def first_dates_by_month(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    periods = index.to_period("M")
    return pd.DatetimeIndex(index.to_series().groupby(periods).first().to_list(), name="date")


def previous_date(index: pd.DatetimeIndex, now: pd.Timestamp) -> pd.Timestamp | None:
    loc = index.searchsorted(pd.Timestamp(now), side="left") - 1
    if loc < 0:
        return None
    return pd.Timestamp(index[loc])


def asof_le(panel: pd.DataFrame, date: str | pd.Timestamp) -> pd.Series:
    idx = pd.DatetimeIndex(panel.index)
    loc = idx.searchsorted(pd.Timestamp(date), side="right") - 1
    if loc < 0:
        return pd.Series(dtype=float)
    return panel.iloc[loc]


def build_monthly_leg_returns(
    signal: pd.DataFrame,
    daily_ret: pd.DataFrame,
    *,
    start: str,
    end: str,
    n: int,
    high_good: bool,
) -> pd.DataFrame:
    ret = daily_ret.loc[start:end].copy()
    rebal_dates = first_dates_by_month(pd.DatetimeIndex(ret.index))
    out = pd.DataFrame(index=ret.index, columns=["long", "short", "long_short", "benchmark"], dtype=float)
    for i, rebal_date in enumerate(rebal_dates):
        signal_date = previous_date(pd.DatetimeIndex(signal.index), rebal_date)
        if signal_date is None:
            continue
        row = signal.loc[signal_date]
        long_names, short_names = select(row, n, high_good)
        if not long_names or not short_names:
            continue
        next_date = rebal_dates[i + 1] if i + 1 < len(rebal_dates) else ret.index[-1] + pd.Timedelta(days=1)
        idx = ret.index[(ret.index >= rebal_date) & (ret.index < next_date)]
        out.loc[idx, "long"] = ret.reindex(columns=long_names).loc[idx].mean(axis=1)
        out.loc[idx, "short"] = ret.reindex(columns=short_names).loc[idx].mean(axis=1)
        out.loc[idx, "benchmark"] = ret.loc[idx].mean(axis=1)
        out.loc[idx, "long_short"] = out.loc[idx, "long"] - out.loc[idx, "short"]
    return out.dropna(how="all")


def signal_change_dates(panel: pd.DataFrame, start: str, end: str) -> list[pd.Timestamp]:
    p = panel.loc[start:end].copy()
    rows = []
    prev_key = None
    for date, row in p.iterrows():
        clean = tuple((k, round(float(v), 10)) for k, v in row.dropna().sort_index().items())
        if not clean:
            continue
        if clean != prev_key:
            rows.append(pd.Timestamp(date))
            prev_key = clean
    return rows


def next_trading_date(index: pd.DatetimeIndex, date: pd.Timestamp) -> pd.Timestamp | None:
    loc = index.searchsorted(pd.Timestamp(date), side="right")
    if loc >= len(index):
        return None
    return pd.Timestamp(index[loc])


def build_event_leg_returns(
    signal: pd.DataFrame,
    daily_ret: pd.DataFrame,
    *,
    start: str,
    end: str,
    n: int,
    high_good: bool,
) -> pd.DataFrame:
    ret = daily_ret.loc[start:end].copy()
    events = signal_change_dates(signal, start, end)
    out = pd.DataFrame(index=ret.index, columns=["long", "short", "long_short", "benchmark"], dtype=float)
    for i, signal_date in enumerate(events):
        rebal_date = next_trading_date(pd.DatetimeIndex(ret.index), signal_date)
        if rebal_date is None:
            continue
        row = signal.loc[signal_date]
        long_names, short_names = select(row, n, high_good)
        if not long_names or not short_names:
            continue
        next_signal = events[i + 1] if i + 1 < len(events) else ret.index[-1] + pd.Timedelta(days=1)
        next_rebal = next_trading_date(pd.DatetimeIndex(ret.index), next_signal)
        if next_rebal is None:
            next_rebal = ret.index[-1] + pd.Timedelta(days=1)
        idx = ret.index[(ret.index >= rebal_date) & (ret.index < next_rebal)]
        out.loc[idx, "long"] = ret.reindex(columns=long_names).loc[idx].mean(axis=1)
        out.loc[idx, "short"] = ret.reindex(columns=short_names).loc[idx].mean(axis=1)
        out.loc[idx, "benchmark"] = ret.loc[idx].mean(axis=1)
        out.loc[idx, "long_short"] = out.loc[idx, "long"] - out.loc[idx, "short"]
    return out.dropna(how="all")


def load_close() -> pd.DataFrame:
    ma = MatrixAdapter(ROOT / ".data" / "matrix", auto_update=False)
    close = ma.load_panel("gild_cn_eq_index_quote_1d_close_price", start=START_DATE, end=END_DATE)
    return dedupe(close).reindex(columns=INDUSTRY_OBIDS).dropna(how="all")


def build_signal_holder():
    module = load_strategy_module()
    holder = module.Strategy()
    holder.prepare({"spec_params": {"end_date": END_DATE}, "matrix_root": str(ROOT / ".data" / "matrix")})
    return module, holder


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=clean_float), encoding="utf-8")


def make_jsonable(data: Any) -> Any:
    if isinstance(data, dict):
        return {k: make_jsonable(v) for k, v in data.items()}
    if isinstance(data, list):
        return [make_jsonable(v) for v in data]
    if isinstance(data, tuple):
        return [make_jsonable(v) for v in data]
    if isinstance(data, (np.integer,)):
        return int(data)
    if isinstance(data, (np.floating, float)):
        return clean_float(data)
    if isinstance(data, pd.Timestamp):
        return data.isoformat()
    return data


def write_round_strategy_excess(round_dir: Path, daily_ret: pd.DataFrame, out_dir: Path) -> pd.DataFrame:
    rows = []
    strategy_root = round_dir / "strategies"
    for nav_path in sorted(strategy_root.glob("*/nav.csv")):
        code = nav_path.parent.name
        nav = pd.read_csv(nav_path, parse_dates=["date"]).set_index("date")
        strat_ret = nav["daily_return"].astype(float)
        bench_ret = daily_ret.mean(axis=1).reindex(strat_ret.index)
        row = {"strategy_code": code, **relative_metrics(strat_ret, bench_ret)}
        rows.append(row)
        write_json(nav_path.parent / "diagnostic_excess_metrics.json", make_jsonable(row))
    frame = pd.DataFrame(rows)
    frame.to_csv(out_dir / "strategy_excess_metrics.csv", index=False)
    write_json(out_dir / "strategy_excess_metrics.json", make_jsonable(rows))
    return frame


def write_factor_diagnostics(holder, daily_ret: pd.DataFrame, out_dir: Path) -> pd.DataFrame:
    trend = holder._trend_panel
    crowd = holder._crowd_panel
    trend_rank = trend.rank(axis=1, ascending=True, method="first")
    crowd_rank = crowd.rank(axis=1, ascending=True, method="first")
    two_dim = 1.01 * trend_rank - crowd_rank
    specs = [
        ("diagnostic_trend", trend, True, "A1"),
        ("diagnostic_crowd", crowd, False, "A2"),
        ("diagnostic_2d", two_dim, True, "A3"),
    ]
    metric_rows = []
    nav_cols = {}
    for name, signal, high_good, anchor in specs:
        legs = build_monthly_leg_returns(
            signal,
            daily_ret,
            start=START_DATE,
            end=END_DATE,
            n=5,
            high_good=high_good,
        )
        legs.to_csv(out_dir / f"{name}_daily_returns.csv")
        nav_cols[f"{name}_long"] = nav_from_returns(legs["long"])
        nav_cols[f"{name}_short"] = nav_from_returns(legs["short"])
        nav_cols[f"{name}_long_short"] = nav_from_returns(legs["long_short"])
        bench = legs["benchmark"]
        for leg in ["long", "short", "long_short"]:
            row = metric_row(f"{name}_{leg}", legs[leg], bench if leg == "long" else None)
            row["anchor"] = anchor
            metric_rows.append(row)
    nav = pd.DataFrame(nav_cols)
    nav.index.name = "date"
    nav.to_csv(out_dir / "factor_diagnostic_nav.csv")
    metrics = pd.DataFrame(metric_rows)
    metrics.to_csv(out_dir / "factor_long_short_metrics.csv", index=False)
    return metrics


def write_core_factor_ic_diagnostics(holder, daily_ret: pd.DataFrame, out_dir: Path) -> pd.DataFrame:
    trend = holder._trend_panel
    crowd = holder._crowd_panel
    trend_rank = trend.rank(axis=1, ascending=True, method="first")
    crowd_rank = crowd.rank(axis=1, ascending=True, method="first")
    two_dim = 1.01 * trend_rank - crowd_rank
    specs = [
        ("trend", trend, True),
        ("crowd_alpha", crowd, False),
        ("two_dim", two_dim, True),
        ("financial", holder._financial_panel, True),
        ("composite", holder._composite_panel, True),
        ("fund", holder._fund_panel, True),
    ]
    summary_rows = []
    ts_rows = []
    for name, signal, high_good in specs:
        ic = monthly_factor_ic(signal, daily_ret, start=START_DATE, end=END_DATE, high_good=high_good)
        if not ic.empty:
            ic.insert(0, "factor", name)
            ts_rows.append(ic)
        summary_rows.append(ic_summary(name, ic))
    summary = pd.DataFrame(summary_rows)
    summary.to_csv(out_dir / "factor_ic_summary.csv", index=False)
    ts = pd.concat(ts_rows, ignore_index=True) if ts_rows else pd.DataFrame()
    ts.to_csv(out_dir / "factor_ic_timeseries.csv", index=False)
    return summary


def aggregate_stock_panel_to_industry(
    panel: pd.DataFrame,
    industry_state: pd.DataFrame,
    index_map: pd.Series,
) -> pd.DataFrame:
    out = pd.DataFrame(index=panel.index, columns=INDUSTRY_OBIDS, dtype=float)
    industry_numeric = industry_state.apply(pd.to_numeric, errors="coerce")
    for index_code in INDUSTRY_OBIDS:
        industry_code = index_map.get(index_code)
        if pd.isna(industry_code):
            continue
        mask = industry_numeric.eq(float(industry_code))
        out[index_code] = panel.where(mask).mean(axis=1)
    return out


def crowd_ratio_z(module, frame: pd.DataFrame) -> pd.DataFrame:
    ratio = frame.div(frame.mean(axis=1), axis=0)
    return module._rolling_z(ratio, module.CROWD_Z_MONTHS).reindex(columns=INDUSTRY_OBIDS)


def build_current_crowd_components(module, ma: MatrixAdapter, close: pd.DataFrame) -> dict[str, pd.DataFrame]:
    calendar = pd.DatetimeIndex(close.index)
    month_dates = module._last_dates_by_period(calendar, "M")
    turnover = ma.load_panel(
        "ricequant_cn_eq_stock_turnover_1d_month",
        calendar=month_dates,
    )
    turnover = dedupe(turnover)
    industry_state = ma.load_state_panel(
        "gild_cn_eq_stock_industry_zx1_firstindustrycode",
        calendar=month_dates,
        universe=list(turnover.columns),
    )
    industry_state = dedupe(industry_state)
    turnover = turnover.reindex(columns=industry_state.columns)
    index_map = ma.get_matrix(
        "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode",
        warn_stale=False,
    ).iloc[-1]

    industry_turnover = aggregate_stock_panel_to_industry(turnover, industry_state, index_map)
    turnover_ratio = industry_turnover.rolling(
        module.CROWD_MONTH_WINDOW, min_periods=module.CROWD_MONTH_WINDOW
    ).mean()
    turnover_z = crowd_ratio_z(module, turnover_ratio)

    daily_ret = close.pct_change()
    vol = daily_ret.rolling(module.TRADING_DAYS_3M, min_periods=module.TRADING_DAYS_3M).std(ddof=0)
    vol_z = crowd_ratio_z(module, vol.reindex(month_dates, method="ffill"))

    benchmark_ret = daily_ret.mean(axis=1, skipna=True)
    bench_var = benchmark_ret.rolling(
        module.TRADING_DAYS_3M, min_periods=module.TRADING_DAYS_3M
    ).var(ddof=0)
    beta_parts = {}
    for col in daily_ret.columns:
        cov = daily_ret[col].rolling(module.TRADING_DAYS_3M, min_periods=module.TRADING_DAYS_3M).cov(
            benchmark_ret
        )
        beta_parts[col] = cov / bench_var.replace(0, np.nan)
    beta = pd.DataFrame(beta_parts, index=daily_ret.index)
    beta_z = crowd_ratio_z(module, beta.reindex(month_dates, method="ffill"))

    crowd_current = pd.concat(
        [turnover_z, vol_z, beta_z], axis=1, keys=["turnover", "vol_index", "beta_index"]
    ).groupby(level=1, axis=1).mean()
    return {
        "turnover_stock_z": turnover_z.reindex(calendar, method="ffill"),
        "vol_index_z": vol_z.reindex(calendar, method="ffill"),
        "beta_index_z": beta_z.reindex(calendar, method="ffill"),
        "crowd_current_recalc": crowd_current.reindex(calendar, method="ffill"),
    }


def build_stock_level_crowd_candidates(
    module,
    ma: MatrixAdapter,
    close: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    calendar = pd.DatetimeIndex(close.index)
    month_dates = module._last_dates_by_period(calendar, "M")
    index_map = ma.get_matrix(
        "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode",
        warn_stale=False,
    ).iloc[-1]

    stock_close = ma.load_panel(
        "ricequant_cn_eq_stock_quote_1d_close",
        start=module.HISTORY_START,
        end=END_DATE,
    )
    stock_close = dedupe(stock_close).dropna(axis=1, how="all")
    stock_ret = stock_close.pct_change()
    stock_ret = stock_ret.replace([np.inf, -np.inf], np.nan)
    industry_state = ma.load_state_panel(
        "gild_cn_eq_stock_industry_zx1_firstindustrycode",
        calendar=month_dates,
        universe=list(stock_ret.columns),
    )
    industry_state = dedupe(industry_state)
    stock_ret = stock_ret.reindex(columns=industry_state.columns)

    stock_vol = stock_ret.rolling(
        module.TRADING_DAYS_3M, min_periods=module.TRADING_DAYS_3M
    ).std(ddof=0)
    industry_stock_vol = aggregate_stock_panel_to_industry(
        stock_vol.reindex(month_dates, method="ffill"), industry_state, index_map
    )
    stock_vol_z = crowd_ratio_z(module, industry_stock_vol)

    market_ret = stock_ret.mean(axis=1, skipna=True)
    mean_x = stock_ret.rolling(module.TRADING_DAYS_3M, min_periods=module.TRADING_DAYS_3M).mean()
    mean_y = market_ret.rolling(module.TRADING_DAYS_3M, min_periods=module.TRADING_DAYS_3M).mean()
    mean_xy = stock_ret.mul(market_ret, axis=0).rolling(
        module.TRADING_DAYS_3M, min_periods=module.TRADING_DAYS_3M
    ).mean()
    cov = mean_xy.sub(mean_x.mul(mean_y, axis=0))
    var_y = market_ret.rolling(module.TRADING_DAYS_3M, min_periods=module.TRADING_DAYS_3M).var(ddof=0)
    stock_beta = cov.div(var_y.replace(0, np.nan), axis=0)
    industry_stock_beta = aggregate_stock_panel_to_industry(
        stock_beta.reindex(month_dates, method="ffill"), industry_state, index_map
    )
    stock_beta_z = crowd_ratio_z(module, industry_stock_beta)

    barra_beta = ma.load_panel(
        "mkt_cn_eq_stock_barra_cne5_1d_beta",
        calendar=month_dates,
    )
    barra_beta = dedupe(barra_beta).reindex(columns=industry_state.columns)
    industry_barra_beta = aggregate_stock_panel_to_industry(barra_beta, industry_state, index_map)
    barra_beta_z = crowd_ratio_z(module, industry_barra_beta)

    return {
        "vol_stock_z": stock_vol_z.reindex(calendar, method="ffill"),
        "beta_stock_calc_z": stock_beta_z.reindex(calendar, method="ffill"),
        "beta_barra_z": barra_beta_z.reindex(calendar, method="ffill"),
    }


def future_period_returns(
    daily_ret: pd.DataFrame,
    rebal_dates: pd.DatetimeIndex,
    i: int,
) -> pd.Series:
    start = rebal_dates[i]
    end = rebal_dates[i + 1] if i + 1 < len(rebal_dates) else daily_ret.index[-1] + pd.Timedelta(days=1)
    idx = daily_ret.index[(daily_ret.index >= start) & (daily_ret.index < end)]
    if len(idx) == 0:
        return pd.Series(dtype=float)
    return (1.0 + daily_ret.loc[idx]).prod() - 1.0


def monthly_factor_ic(
    signal: pd.DataFrame,
    daily_ret: pd.DataFrame,
    *,
    start: str,
    end: str,
    high_good: bool,
) -> pd.DataFrame:
    ret = daily_ret.loc[start:end].copy()
    rebal_dates = first_dates_by_month(pd.DatetimeIndex(ret.index))
    rows = []
    for i, rebal_date in enumerate(rebal_dates):
        signal_date = previous_date(pd.DatetimeIndex(signal.index), rebal_date)
        if signal_date is None:
            continue
        factor = signal.loc[signal_date].reindex(ret.columns)
        alpha_factor = factor if high_good else -factor
        fwd = future_period_returns(ret, rebal_dates, i).reindex(ret.columns)
        pair = pd.concat(
            [
                factor.rename("raw_factor"),
                alpha_factor.rename("alpha_factor"),
                fwd.rename("future_return"),
            ],
            axis=1,
        ).dropna()
        if len(pair) < 5:
            continue
        rows.append(
            {
                "date": rebal_date,
                "signal_date": signal_date,
                "n": int(len(pair)),
                "raw_rank_ic": pair["raw_factor"].corr(pair["future_return"], method="spearman"),
                "alpha_rank_ic": pair["alpha_factor"].corr(pair["future_return"], method="spearman"),
                "raw_pearson_ic": pair["raw_factor"].corr(pair["future_return"], method="pearson"),
                "alpha_pearson_ic": pair["alpha_factor"].corr(pair["future_return"], method="pearson"),
            }
        )
    return pd.DataFrame(rows)


def ic_summary(name: str, frame: pd.DataFrame) -> dict[str, Any]:
    out: dict[str, Any] = {"name": name}
    if frame.empty:
        out.update(
            {
                "n_months": 0,
                "alpha_rank_ic_mean": np.nan,
                "alpha_rank_ic_t": np.nan,
                "alpha_rank_ic_positive_rate": np.nan,
                "raw_rank_ic_mean": np.nan,
                "alpha_pearson_ic_mean": np.nan,
            }
        )
        return out
    ic = frame["alpha_rank_ic"].dropna()
    raw_ic = frame["raw_rank_ic"].dropna()
    pearson = frame["alpha_pearson_ic"].dropna()
    out.update(
        {
            "n_months": int(len(ic)),
            "alpha_rank_ic_mean": float(ic.mean()) if len(ic) else np.nan,
            "alpha_rank_ic_std": float(ic.std(ddof=1)) if len(ic) > 1 else np.nan,
            "alpha_rank_ic_t": float(ic.mean() / ic.std(ddof=1) * math.sqrt(len(ic)))
            if len(ic) > 1 and ic.std(ddof=1) != 0
            else np.nan,
            "alpha_rank_ic_positive_rate": float((ic > 0).mean()) if len(ic) else np.nan,
            "raw_rank_ic_mean": float(raw_ic.mean()) if len(raw_ic) else np.nan,
            "alpha_pearson_ic_mean": float(pearson.mean()) if len(pearson) else np.nan,
        }
    )
    return out


def write_crowd_deep_diagnostics(module, holder, daily_ret: pd.DataFrame, out_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    ma = MatrixAdapter(ROOT / ".data" / "matrix", auto_update=False)
    close = load_close()
    current = build_current_crowd_components(module, ma, close)
    candidates = build_stock_level_crowd_candidates(module, ma, close)
    panels = {**current, **candidates}
    panels["crowd_strategy_panel"] = holder._crowd_panel
    stock_vol_beta_recalc = (
        current["turnover_stock_z"] + candidates["vol_stock_z"] + candidates["beta_stock_calc_z"]
    ) / 3.0
    panels["crowd_stock_vol_beta_recalc"] = stock_vol_beta_recalc
    panels["crowd_stock_vol_beta"] = holder._crowd_panel
    panels["crowd_stock_vol_barra_beta"] = (
        current["turnover_stock_z"] + candidates["vol_stock_z"] + candidates["beta_barra_z"]
    ) / 3.0
    panels["crowd_index_vol_stock_beta"] = (
        current["turnover_stock_z"] + current["vol_index_z"] + candidates["beta_stock_calc_z"]
    ) / 3.0

    metric_rows = []
    nav_cols = {}
    ic_rows = []
    ic_ts = []
    for name, signal in panels.items():
        legs = build_monthly_leg_returns(
            signal,
            daily_ret,
            start=START_DATE,
            end=END_DATE,
            n=5,
            high_good=False,
        )
        legs.to_csv(out_dir / f"crowd_{name}_daily_returns.csv")
        nav_cols[f"{name}_long"] = nav_from_returns(legs["long"])
        nav_cols[f"{name}_short"] = nav_from_returns(legs["short"])
        nav_cols[f"{name}_long_short"] = nav_from_returns(legs["long_short"])
        for leg in ["long", "short", "long_short"]:
            row = metric_row(f"{name}_{leg}", legs[leg], legs["benchmark"] if leg == "long" else None)
            row["component"] = name
            metric_rows.append(row)
        ic = monthly_factor_ic(signal, daily_ret, start=START_DATE, end=END_DATE, high_good=False)
        if not ic.empty:
            ic.insert(0, "component", name)
            ic_ts.append(ic)
        ic_rows.append(ic_summary(name, ic))

    nav = pd.DataFrame(nav_cols)
    nav.index.name = "date"
    nav.to_csv(out_dir / "crowd_component_nav.csv")
    metrics = pd.DataFrame(metric_rows)
    metrics.to_csv(out_dir / "crowd_component_long_short_metrics.csv", index=False)
    ic_summary_frame = pd.DataFrame(ic_rows)
    ic_summary_frame.to_csv(out_dir / "crowd_component_ic_summary.csv", index=False)
    ic_ts_frame = pd.concat(ic_ts, ignore_index=True) if ic_ts else pd.DataFrame()
    ic_ts_frame.to_csv(out_dir / "crowd_component_ic_timeseries.csv", index=False)
    p36 = pd.DataFrame(P36_RANKS).T["crowd"]
    p36_rows = []
    for name, signal in panels.items():
        row = asof_le(signal, END_DATE).reindex(p36.index)
        actual = row.dropna().rank(ascending=True, method="first")
        pair = pd.concat([p36.rename("expected"), actual.rename("actual")], axis=1).dropna()
        p36_rows.append(
            {
                "component": name,
                "mae": float((pair["expected"] - pair["actual"]).abs().mean()) if len(pair) else np.nan,
                "max_abs_error": float((pair["expected"] - pair["actual"]).abs().max()) if len(pair) else np.nan,
                "spearman": pair["expected"].corr(pair["actual"], method="spearman") if len(pair) else np.nan,
                "n": int(len(pair)),
            }
        )
    pd.DataFrame(p36_rows).to_csv(out_dir / "crowd_component_p36_summary.csv", index=False)
    return metrics, ic_summary_frame


def write_fund_diagnostics(holder, daily_ret: pd.DataFrame, out_dir: Path) -> pd.DataFrame:
    signal = holder._fund_panel
    legs = build_event_leg_returns(
        signal,
        daily_ret,
        start=FUND_START_DATE,
        end=END_DATE,
        n=3,
        high_good=True,
    )
    legs.to_csv(out_dir / "fund_top3_bottom3_daily_returns.csv")
    nav = pd.DataFrame({
        "long": nav_from_returns(legs["long"]),
        "short": nav_from_returns(legs["short"]),
        "long_short": nav_from_returns(legs["long_short"]),
        "benchmark": nav_from_returns(legs["benchmark"]),
    })
    nav.index.name = "date"
    nav.to_csv(out_dir / "fund_top3_bottom3_nav.csv")
    rows = []
    for start, label in [(FUND_START_DATE, "2013_since"), ("2016-01-01", "2016_since"), ("2023-01-01", "2023_since")]:
        sub = legs.loc[start:]
        for leg in ["long", "short", "long_short"]:
            row = metric_row(f"fund_{label}_{leg}", sub[leg], sub["benchmark"] if leg == "long" else None)
            row["anchor"] = "A10/A11/A12"
            rows.append(row)
        bench = metric_row(f"fund_{label}_benchmark", sub["benchmark"])
        bench["anchor"] = "A10/A11/A12"
        rows.append(bench)
    metrics = pd.DataFrame(rows)
    metrics.to_csv(out_dir / "fund_long_short_metrics.csv", index=False)
    return metrics


def rank_like_p36(row: pd.Series, columns: list[str]) -> pd.Series:
    clean = row.reindex(columns).dropna()
    return clean.rank(ascending=True, method="first")


def write_p36_comparison(holder, out_dir: Path) -> pd.DataFrame:
    p36 = pd.DataFrame(P36_RANKS).T
    columns = list(p36.index)
    date = pd.Timestamp(END_DATE)
    panels = {
        "trend": holder._trend_panel,
        "crowd": holder._crowd_panel,
        "financial": holder._financial_panel,
        "composite": holder._composite_panel,
        "fund": holder._fund_panel,
    }
    rows = []
    for field, panel in panels.items():
        actual = rank_like_p36(asof_le(panel, date), columns)
        expected = p36[field].dropna()
        pair = pd.concat([expected.rename("expected"), actual.rename("actual")], axis=1).dropna()
        for obid, row in pair.iterrows():
            rows.append({
                "field": field,
                "obid": obid,
                "expected_rank": row["expected"],
                "actual_rank": row["actual"],
                "abs_error": abs(row["actual"] - row["expected"]),
            })
    frame = pd.DataFrame(rows)
    frame.to_csv(out_dir / "p36_rank_comparison.csv", index=False)
    summary = (
        frame.groupby("field")
        .agg(mae=("abs_error", "mean"), max_abs_error=("abs_error", "max"), n=("abs_error", "size"))
        .reset_index()
    )
    spearman = []
    for field, sub in frame.groupby("field"):
        spearman.append({"field": field, "spearman": sub["expected_rank"].corr(sub["actual_rank"], method="spearman")})
    summary = summary.merge(pd.DataFrame(spearman), on="field", how="left")
    summary.to_csv(out_dir / "p36_rank_summary.csv", index=False)
    return summary


def write_financial_layers(module, out_dir: Path) -> pd.DataFrame:
    ma = MatrixAdapter(ROOT / ".data" / "matrix", auto_update=False)
    names = [
        ("roe", "ricequant_cn_eq_industry_financial_monthly_roe_single_q"),
        ("net_profit_yoy", "ricequant_cn_eq_industry_financial_monthly_net_profit_yoy_single_q"),
        ("revenue_yoy", "ricequant_cn_eq_industry_financial_monthly_revenue_yoy_single_q"),
    ]
    rows = []
    component_scores = []
    date = pd.Timestamp(END_DATE)
    columns = list(pd.DataFrame(P36_RANKS).T.index)
    for component, name in names:
        base = ma.get_matrix(name, warn_stale=False).sort_index().reindex(columns=INDUSTRY_OBIDS)
        smoothed = base.ewm(span=module.FINANCIAL_EMA_SPAN, adjust=False, min_periods=1).mean()
        diff = smoothed.diff(1)
        rank = module._rank_high_good(diff)
        score_date = asof_le(rank, date)
        component_scores.append(score_date.rename(component))
        base_date = asof_le(base, date)
        smoothed_date = asof_le(smoothed, date)
        diff_date = asof_le(diff, date)
        for obid in INDUSTRY_OBIDS:
            rows.append({
                "component": component,
                "obid": obid,
                "base": base_date.get(obid),
                "ema": smoothed_date.get(obid),
                "ema_diff": diff_date.get(obid),
                "component_rank": score_date.get(obid),
            })
    score = pd.concat(component_scores, axis=1).mean(axis=1)
    final_rank = module._rank_high_good(pd.DataFrame([score], index=[date])).iloc[0]
    p36_financial = pd.DataFrame(P36_RANKS).T["financial"]
    for row in rows:
        row["final_score"] = score.get(row["obid"])
        row["final_rank_30"] = final_rank.get(row["obid"])
        if row["obid"] in columns:
            row["p36_financial_rank"] = p36_financial.get(row["obid"])
    frame = pd.DataFrame(rows)
    frame.to_csv(out_dir / "financial_component_layers.csv", index=False)
    return frame


def fmt_pct(value: Any) -> str:
    x = clean_float(value)
    return "--" if x is None else f"{x * 100:.2f}%"


def write_report(
    out_dir: Path,
    strategy_excess: pd.DataFrame,
    factor_metrics: pd.DataFrame,
    factor_ic_summary: pd.DataFrame,
    crowd_component_metrics: pd.DataFrame,
    crowd_ic_summary: pd.DataFrame,
    fund_metrics: pd.DataFrame,
    p36_summary: pd.DataFrame,
) -> None:
    def lookup(frame: pd.DataFrame, name: str, field: str) -> Any:
        sub = frame[frame["name"] == name]
        if sub.empty:
            return None
        return sub.iloc[0].get(field)

    lines = [
        "# TEAM diagnostics report",
        "",
        f"- generated_round: {out_dir.parents[0].name}",
        f"- end_date: {END_DATE}",
        "- note: diagnostics use matrix data and existing round artifacts; they do not change strategy rules.",
        "",
        "## Strategy excess",
        "",
        "| strategy_code | annualized_return | benchmark_ann | annualized_excess | excess_maxdd | IR |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for _, row in strategy_excess.iterrows():
        lines.append(
            f"| {row['strategy_code']} | {fmt_pct(row['annualized_return'])} | "
            f"{fmt_pct(row['benchmark_annualized_return'])} | {fmt_pct(row['annualized_excess_return'])} | "
            f"{fmt_pct(row['excess_max_drawdown'])} | {clean_float(row['information_ratio']) or float('nan'):.4f} |"
        )
    lines.extend([
        "",
        "## Factor long-short",
        "",
        "| anchor | diagnostic | long_ann | long_excess | short_ann | long_short_ann |",
        "|---|---|---:|---:|---:|---:|",
    ])
    for prefix, anchor in [("diagnostic_trend", "A1"), ("diagnostic_crowd", "A2"), ("diagnostic_2d", "A3")]:
        long_name = f"{prefix}_long"
        short_name = f"{prefix}_short"
        ls_name = f"{prefix}_long_short"
        lines.append(
            f"| {anchor} | {prefix} | {fmt_pct(lookup(factor_metrics, long_name, 'annualized_return'))} | "
            f"{fmt_pct(lookup(factor_metrics, long_name, 'annualized_excess_return'))} | "
            f"{fmt_pct(lookup(factor_metrics, short_name, 'annualized_return'))} | "
            f"{fmt_pct(lookup(factor_metrics, ls_name, 'annualized_return'))} |"
        )
    lines.extend([
        "",
        "## Core factor IC",
        "",
        "| factor | alpha_rank_ic | IC t | hit_rate | raw_rank_ic |",
        "|---|---:|---:|---:|---:|",
    ])
    for name in ["trend", "crowd_alpha", "two_dim", "financial", "composite", "fund"]:
        sub = factor_ic_summary[factor_ic_summary["name"] == name]
        if sub.empty:
            continue
        row = sub.iloc[0]
        lines.append(
            f"| {name} | {clean_float(row.get('alpha_rank_ic_mean')) or float('nan'):.4f} | "
            f"{clean_float(row.get('alpha_rank_ic_t')) or float('nan'):.2f} | "
            f"{fmt_pct(row.get('alpha_rank_ic_positive_rate'))} | "
            f"{clean_float(row.get('raw_rank_ic_mean')) or float('nan'):.4f} |"
        )
    lines.extend([
        "",
        "## Crowd component diagnostics",
        "",
        "| component | long_ann | long_excess | short_ann | long_short_ann | alpha_rank_ic | IC t | hit_rate |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])

    def ic_lookup(component: str, field: str) -> Any:
        sub = crowd_ic_summary[crowd_ic_summary["name"] == component]
        if sub.empty:
            return None
        return sub.iloc[0].get(field)

    crowd_order = [
        "turnover_stock_z",
        "vol_index_z",
        "vol_stock_z",
        "beta_index_z",
        "beta_stock_calc_z",
        "beta_barra_z",
        "crowd_strategy_panel",
        "crowd_stock_vol_beta",
        "crowd_stock_vol_barra_beta",
    ]
    for component in crowd_order:
        long_name = f"{component}_long"
        short_name = f"{component}_short"
        ls_name = f"{component}_long_short"
        if crowd_component_metrics[crowd_component_metrics["name"] == long_name].empty:
            continue
        lines.append(
            f"| {component} | {fmt_pct(lookup(crowd_component_metrics, long_name, 'annualized_return'))} | "
            f"{fmt_pct(lookup(crowd_component_metrics, long_name, 'annualized_excess_return'))} | "
            f"{fmt_pct(lookup(crowd_component_metrics, short_name, 'annualized_return'))} | "
            f"{fmt_pct(lookup(crowd_component_metrics, ls_name, 'annualized_return'))} | "
            f"{clean_float(ic_lookup(component, 'alpha_rank_ic_mean')) or float('nan'):.4f} | "
            f"{clean_float(ic_lookup(component, 'alpha_rank_ic_t')) or float('nan'):.2f} | "
            f"{fmt_pct(ic_lookup(component, 'alpha_rank_ic_positive_rate'))} |"
        )
    lines.extend([
        "",
        "## Fund top3-bottom3",
        "",
        "| window | long_ann | long_excess | short_ann | long_short_ann | long_short_maxdd |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for label in ["2013_since", "2016_since", "2023_since"]:
        lines.append(
            f"| {label} | {fmt_pct(lookup(fund_metrics, f'fund_{label}_long', 'annualized_return'))} | "
            f"{fmt_pct(lookup(fund_metrics, f'fund_{label}_long', 'annualized_excess_return'))} | "
            f"{fmt_pct(lookup(fund_metrics, f'fund_{label}_short', 'annualized_return'))} | "
            f"{fmt_pct(lookup(fund_metrics, f'fund_{label}_long_short', 'annualized_return'))} | "
            f"{fmt_pct(lookup(fund_metrics, f'fund_{label}_long_short', 'max_drawdown'))} |"
        )
    lines.extend([
        "",
        "## P36 rank summary",
        "",
        "| field | MAE | Spearman | n |",
        "|---|---:|---:|---:|",
    ])
    for _, row in p36_summary.iterrows():
        lines.append(
            f"| {row['field']} | {clean_float(row['mae']) or float('nan'):.4f} | "
            f"{clean_float(row['spearman']) or float('nan'):.4f} | {int(row['n'])} |"
        )
    (out_dir / "DIAGNOSTICS_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="TEAM diagnostics")
    parser.add_argument("--round", default="r2", help="round name under research rounds/")
    args = parser.parse_args()

    round_dir = RESEARCH_DIR / "rounds" / args.round
    if not round_dir.exists():
        raise FileNotFoundError(round_dir)
    out_dir = round_dir / "diagnostics"
    out_dir.mkdir(parents=True, exist_ok=True)

    close = load_close()
    daily_ret = close.pct_change().loc[START_DATE:END_DATE]
    module, holder = build_signal_holder()

    strategy_excess = write_round_strategy_excess(round_dir, daily_ret, out_dir)
    factor_metrics = write_factor_diagnostics(holder, daily_ret, out_dir)
    factor_ic_summary = write_core_factor_ic_diagnostics(holder, daily_ret, out_dir)
    crowd_component_metrics, crowd_ic_summary = write_crowd_deep_diagnostics(module, holder, daily_ret, out_dir)
    fund_metrics = write_fund_diagnostics(holder, daily_ret, out_dir)
    p36_summary = write_p36_comparison(holder, out_dir)
    write_financial_layers(module, out_dir)
    write_report(
        out_dir,
        strategy_excess,
        factor_metrics,
        factor_ic_summary,
        crowd_component_metrics,
        crowd_ic_summary,
        fund_metrics,
        p36_summary,
    )

    print(f"diagnostics: {out_dir.relative_to(ROOT)}")
    print((out_dir / "DIAGNOSTICS_REPORT.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
