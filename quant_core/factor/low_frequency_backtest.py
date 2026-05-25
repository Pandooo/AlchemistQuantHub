"""Low-frequency factor backtest metrics.

The standard contract is event based: a factor observed at T is traded from
T+entry_lag, and group returns are compounded only on factor/rebalance dates.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass(frozen=True)
class LowFrequencyBacktestResult:
    nav: pd.DataFrame
    drawdown: pd.DataFrame
    group_summary: pd.DataFrame
    metrics: dict[str, float | int | str] = field(default_factory=dict)


def _compound(returns: pd.Series) -> pd.Series:
    return (1.0 + returns.fillna(0.0)).cumprod()


def _max_drawdown(nav: pd.Series) -> float:
    if nav.empty:
        return float("nan")
    return float((nav / nav.cummax() - 1.0).min())


def _annualized_return(returns: pd.Series, periods_per_year: float) -> float:
    returns = returns.dropna()
    if returns.empty:
        return float("nan")
    terminal = float((1.0 + returns).prod())
    if terminal <= 0:
        return float("nan")
    return terminal ** (periods_per_year / len(returns)) - 1.0


def benchmark_returns_from_valid_scores(
    factor_values: pd.DataFrame,
    forward_returns: pd.DataFrame,
) -> pd.Series:
    """Equal-weight benchmark over stocks with both score and forward return."""

    common_cols = factor_values.columns.intersection(forward_returns.columns)
    scores = factor_values.reindex(columns=common_cols)
    returns = forward_returns.reindex(index=scores.index, columns=common_cols)
    values: list[float] = []
    for dt in scores.index:
        valid = scores.loc[dt].notna() & returns.loc[dt].notna()
        values.append(float(returns.loc[dt, valid].mean()) if valid.any() else float("nan"))
    return pd.Series(values, index=scores.index, name="benchmark_return")


def compute_low_frequency_backtest(
    group_returns: pd.DataFrame,
    *,
    horizon: int,
    factor_values: pd.DataFrame | None = None,
    forward_returns: pd.DataFrame | None = None,
    top_group: int | None = None,
    bottom_group: int | None = None,
    entry_lag: int = 1,
    periods_per_year: float | None = None,
) -> LowFrequencyBacktestResult:
    """Build standard long/benchmark/excess/drawdown metrics for grouped factors."""

    if group_returns.empty:
        raise ValueError("group_returns cannot be empty")
    if horizon <= 0:
        raise ValueError("horizon must be positive")
    group_returns = group_returns.copy()
    group_returns.index = pd.to_datetime(group_returns.index)
    periods_per_year = periods_per_year or (252.0 / int(horizon))
    top_group = group_returns.shape[1] - 1 if top_group is None else int(top_group)
    bottom_group = 0 if bottom_group is None else int(bottom_group)

    long_ret = group_returns.iloc[:, top_group].rename("long_return")
    bottom_ret = group_returns.iloc[:, bottom_group].rename("bottom_return")
    if factor_values is not None and forward_returns is not None:
        benchmark_ret = benchmark_returns_from_valid_scores(factor_values, forward_returns).reindex(long_ret.index)
    else:
        benchmark_ret = group_returns.mean(axis=1).rename("benchmark_return")
    excess_ret = (long_ret - benchmark_ret).rename("long_excess_return")
    long_short_ret = (long_ret - bottom_ret).rename("long_short_return")

    nav = pd.concat(
        [
            _compound(long_ret).rename("long_nav"),
            _compound(benchmark_ret).rename("benchmark_nav"),
            _compound(excess_ret).rename("long_excess_nav"),
            _compound(long_short_ret).rename("long_short_nav"),
        ],
        axis=1,
    )
    drawdown = nav.apply(lambda s: s / s.cummax() - 1.0)
    drawdown.columns = [c.replace("_nav", "_drawdown") for c in drawdown.columns]

    group_navs = (1.0 + group_returns.fillna(0.0)).cumprod()
    group_summary = pd.DataFrame(
        {
            "group": [f"G{i + 1}" for i in range(group_returns.shape[1])],
            "final_nav": group_navs.iloc[-1].to_numpy(),
            "cumulative_return": (group_navs.iloc[-1] - 1.0).to_numpy(),
            "annualized_return": [
                _annualized_return(group_returns.iloc[:, i], periods_per_year)
                for i in range(group_returns.shape[1])
            ],
        }
    )
    metrics = {
        "horizon": int(horizon),
        "entry_lag": int(entry_lag),
        "n_periods": int(len(group_returns)),
        "periods_per_year": float(periods_per_year),
        "long_annualized_return": _annualized_return(long_ret, periods_per_year),
        "benchmark_annualized_return": _annualized_return(benchmark_ret, periods_per_year),
        "long_excess_annualized_return": _annualized_return(excess_ret, periods_per_year),
        "long_short_annualized_return": _annualized_return(long_short_ret, periods_per_year),
        "long_max_drawdown": _max_drawdown(nav["long_nav"]),
        "long_excess_max_drawdown": _max_drawdown(nav["long_excess_nav"]),
        "long_short_max_drawdown": _max_drawdown(nav["long_short_nav"]),
    }
    return LowFrequencyBacktestResult(nav=nav, drawdown=drawdown, group_summary=group_summary, metrics=metrics)
