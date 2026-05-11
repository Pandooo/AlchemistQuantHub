"""portfolio_optimize — 路由到具体优化引擎。

支持 engine: mv / risk_parity / tracking_error / cvxpy_general / index_enhancement
"""

from __future__ import annotations

from typing import Any, Callable

import cvxpy as cvx
import pandas as pd

from quant_core.optimizer.bounds import Bounds
from quant_core.optimizer.constraints import Constraint
from quant_core.optimizer.cvxpy_general_optimizer import cvxpy_general_optimize
from quant_core.optimizer.index_enhancement_optimizer import index_enhancement_optimize
from quant_core.optimizer.mv_optimizer import mv_optimize
from quant_core.optimizer.risk_parity_optimizer import risk_parity_optimize
from quant_core.optimizer.tracking_error_optimizer import tracking_error_optimize


def portfolio_optimize(
    engine: str,
    *,
    symbols: list[str] | None = None,
    mu: pd.Series | None = None,
    sigma: pd.DataFrame | None = None,
    alpha: pd.Series | None = None,
    benchmark_weights: pd.Series | None = None,
    objective_builder: Callable[[cvx.Variable], cvx.Expression] | None = None,
    bounds: Bounds | None = None,
    constraints: list[Constraint] | None = None,
    industry_map: pd.Series | None = None,
    style_exposures: pd.DataFrame | None = None,
    prev_weights: pd.Series | None = None,
    **engine_kwargs: Any,
) -> pd.Series:
    """路由到具体引擎; 返回 weights。"""
    if engine == "mv":
        if mu is None or sigma is None:
            raise ValueError("engine=mv 需要 mu + sigma")
        return mv_optimize(
            mu=mu, sigma=sigma, bounds=bounds, constraints=constraints,
            benchmark_weights=benchmark_weights,
            industry_map=industry_map, style_exposures=style_exposures,
            prev_weights=prev_weights, **engine_kwargs,
        )
    if engine == "risk_parity":
        if sigma is None:
            raise ValueError("engine=risk_parity 需要 sigma")
        return risk_parity_optimize(sigma=sigma, bounds=bounds, **engine_kwargs)
    if engine == "tracking_error":
        if sigma is None or benchmark_weights is None:
            raise ValueError("engine=tracking_error 需要 sigma + benchmark_weights")
        return tracking_error_optimize(
            sigma=sigma, benchmark_weights=benchmark_weights,
            bounds=bounds, constraints=constraints,
            industry_map=industry_map, style_exposures=style_exposures,
            prev_weights=prev_weights, **engine_kwargs,
        )
    if engine == "cvxpy_general":
        if symbols is None or objective_builder is None:
            raise ValueError("engine=cvxpy_general 需要 symbols + objective_builder")
        return cvxpy_general_optimize(
            symbols=symbols, objective_builder=objective_builder,
            bounds=bounds, constraints=constraints,
            benchmark_weights=benchmark_weights,
            industry_map=industry_map, style_exposures=style_exposures,
            prev_weights=prev_weights, **engine_kwargs,
        )
    if engine == "index_enhancement":
        if alpha is None or sigma is None or benchmark_weights is None:
            raise ValueError("engine=index_enhancement 需要 alpha + sigma + benchmark_weights")
        return index_enhancement_optimize(
            alpha=alpha, sigma=sigma, benchmark_weights=benchmark_weights,
            bounds=bounds,
            industry_map=industry_map, style_exposures=style_exposures,
            prev_weights=prev_weights, **engine_kwargs,
        )
    raise ValueError(f"未知 engine: {engine!r}")
