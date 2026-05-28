"""Factor score analysis and backtest helpers.

`FactorRunner` is responsible for producing normalized factor scores.  This
module consumes those scores plus price/tradeability inputs to compute IC,
grouping, coverage, and staggered low-frequency return series.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable

import pandas as pd

from quant_core.factor.forward_returns import (
    compute_forward_returns,
    compute_single_period_return,
)
from quant_core.factor.staggered_backtest import (
    StaggeredBacktestResult,
    build_staggered_backtest,
    coverage_frame,
    rank_ic_series,
)
from quant_core.scorer import grouping_test, ic_score


@dataclass
class FactorBacktestResult:
    """Analysis result built from an already computed factor score frame."""

    factor_values: pd.DataFrame
    forward_returns: dict[int, pd.DataFrame]
    ic: dict[int, dict[str, Any]]
    groups: dict[int, dict[str, Any]]
    ir: dict[int, float]
    annualized_icir: dict[int, float]
    coverage_series: pd.Series
    metrics: dict[str, Any]
    cache_paths: dict[str, str] = field(default_factory=dict)
    run_id: str = ""
    duration_ms: int = 0

    def to_summary(self) -> dict[str, Any]:
        coverage_mean = float(self.coverage_series.mean(skipna=True)) if len(self.coverage_series) else 0.0
        return {
            "shape": [int(self.factor_values.shape[0]), int(self.factor_values.shape[1])],
            "coverage_mean": _safe_float(coverage_mean),
            "ic_mean": {h: _safe_float(v.get("ic_mean", float("nan"))) for h, v in self.ic.items()},
            "ic_std": {h: _safe_float(v.get("ic_std", float("nan"))) for h, v in self.ic.items()},
            "ir": {h: _safe_float(v) for h, v in self.ir.items()},
            "annualized_icir": {h: _safe_float(v) for h, v in self.annualized_icir.items()},
            "group_spread": {h: _safe_float(v.get("spread", float("nan"))) for h, v in self.groups.items()},
            "monotonicity": {h: _safe_float(v.get("monotonicity", float("nan"))) for h, v in self.groups.items()},
            "metrics": dict(self.metrics),
        }


def analyze_factor_scores(
    factor_values: pd.DataFrame,
    close: pd.DataFrame,
    *,
    horizons: Iterable[int],
    n_groups: int,
    entry_lag: int = 1,
    target_universe: pd.DataFrame | None = None,
    close_field: str = "",
    adj_factor_field: str | None = None,
) -> FactorBacktestResult:
    """Compute standard IC/grouping analysis from an existing score frame."""

    if factor_values is None or factor_values.empty:
        raise ValueError("factor_values is empty")
    if close is None or close.empty:
        raise ValueError("close is empty")
    horizons_t = tuple(int(h) for h in horizons)
    if not horizons_t:
        raise ValueError("horizons must be explicit and non-empty")
    n_groups = int(n_groups)
    if n_groups <= 1:
        raise ValueError("n_groups must be > 1")
    entry_lag = max(int(entry_lag), 0)

    start_ts = time.perf_counter()
    common_cols = sorted(set(factor_values.columns) & set(close.columns))
    if not common_cols:
        raise ValueError("factor_values and close have no common symbols")
    factor_values = factor_values.loc[:, common_cols].sort_index()
    close = close.loc[:, common_cols].sort_index()

    single_period_return = compute_single_period_return(close)
    forward_returns = compute_forward_returns(close, horizons_t, entry_lag=entry_lag)
    ic_results = ic_score(
        factor_values,
        single_period_return,
        periods=horizons_t,
        entry_lag=entry_lag,
    )
    ir_dict = {h: float(ic_results[h]["ic_ir"]) for h in horizons_t}
    annualized_icir = dict(ir_dict)

    group_results: dict[int, dict[str, Any]] = {}
    for horizon in horizons_t:
        group_results[horizon] = grouping_test(
            factor_values,
            single_period_return,
            n_groups=n_groups,
            forward_return_period=horizon,
            entry_lag=entry_lag,
        )

    coverage_series = coverage_series_from_scores(
        factor_values,
        close,
        target_universe=target_universe,
    )
    metrics = {
        "n_dates": int(factor_values.shape[0]),
        "n_symbols": int(factor_values.shape[1]),
        "horizons": list(horizons_t),
        "n_groups": int(n_groups),
        "entry_lag": int(entry_lag),
        "close_field": close_field,
        "adj_factor_field": adj_factor_field,
    }
    return FactorBacktestResult(
        factor_values=factor_values,
        forward_returns=forward_returns,
        ic=ic_results,
        groups=group_results,
        ir=ir_dict,
        annualized_icir=annualized_icir,
        coverage_series=coverage_series,
        metrics=metrics,
        run_id=uuid.uuid4().hex,
        duration_ms=int((time.perf_counter() - start_ts) * 1000),
    )


def coverage_series_from_scores(
    factor_values: pd.DataFrame,
    close: pd.DataFrame | None = None,
    *,
    target_universe: pd.DataFrame | None = None,
) -> pd.Series:
    """Daily score coverage over target universe if available, else close/columns."""

    if factor_values.empty:
        return pd.Series(dtype=float, name="coverage")
    if close is None:
        universe_mask = pd.DataFrame(True, index=factor_values.index, columns=factor_values.columns)
    else:
        universe_mask = close.reindex(index=factor_values.index, columns=factor_values.columns).notna()

    membership = target_universe
    if membership is None:
        attr_membership = factor_values.attrs.get("symbol_membership")
        if isinstance(attr_membership, pd.DataFrame):
            membership = attr_membership
    if isinstance(membership, pd.DataFrame):
        membership = membership.reindex(
            index=factor_values.index,
            columns=factor_values.columns,
        ).fillna(False).astype(bool)
        universe_mask = universe_mask & membership

    denominator = universe_mask.sum(axis=1).astype(float)
    valid = (factor_values.notna() & universe_mask).sum(axis=1).astype(float)
    coverage = valid.divide(denominator).where(denominator > 0).fillna(0.0)
    coverage.name = "coverage"
    coverage.index.name = "date"
    return coverage.round(4)


def _safe_float(value: Any) -> float | None:
    try:
        f = float(value)
        if f != f:
            return None
        return f
    except (TypeError, ValueError):
        return None


__all__ = [
    "FactorBacktestResult",
    "StaggeredBacktestResult",
    "analyze_factor_scores",
    "coverage_series_from_scores",
    "build_staggered_backtest",
    "coverage_frame",
    "rank_ic_series",
]
