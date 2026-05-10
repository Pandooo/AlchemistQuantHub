"""index_enhancement_optimizer — 指数增强 (alpha + 跟踪误差控制)

max  α^T (w - w_b) - λ * (w-w_b)^T Σ (w-w_b)
s.t. Σw = 1, l ≤ w ≤ u, |w_i - w_b_i| ≤ Δ, 行业/风格中性 (可选)
"""

from __future__ import annotations

import cvxpy as cvx
import numpy as np
import pandas as pd

from quant_core.optimizer.bounds import Bounds
from quant_core.optimizer.constraints import (
    BenchmarkDeviationConstraint,
    Constraint,
    ConstraintContext,
    FullyInvestedConstraint,
    IndustryNeutralConstraint,
    LongOnlyConstraint,
    StyleNeutralConstraint,
)
from quant_core.optimizer.mv_optimizer import OptimizerInfeasibleError


def index_enhancement_optimize(
    alpha: pd.Series,
    sigma: pd.DataFrame,
    benchmark_weights: pd.Series,
    *,
    te_lambda: float = 1.0,
    bounds: Bounds | None = None,
    extra_constraints: list[Constraint] | None = None,
    industry_map: pd.Series | None = None,
    industry_deviation: float | None = 0.0,
    style_exposures: pd.DataFrame | None = None,
    style_deviation: float | None = 0.0,
    asset_deviation: float | None = 0.05,
    prev_weights: pd.Series | None = None,
    long_only: bool = True,
    fully_invested: bool = True,
    solver: str = "CLARABEL",
) -> pd.Series:
    """指数增强组合优化, 返回 Series(symbol -> weight)。"""
    bounds = bounds or Bounds()
    bounds.assert_valid()
    symbols = list(alpha.index)
    n = len(symbols)
    sigma_vals = sigma.reindex(index=symbols, columns=symbols).to_numpy()
    bench_vals = benchmark_weights.reindex(symbols).fillna(0.0).to_numpy()
    alpha_vals = alpha.to_numpy()

    w = cvx.Variable(n)
    diff = w - bench_vals
    objective = cvx.Maximize(alpha_vals @ diff - te_lambda * cvx.quad_form(diff, cvx.psd_wrap(sigma_vals)))

    cons: list = []
    if long_only:
        cons.extend(LongOnlyConstraint().to_cvxpy(w, ConstraintContext(symbols=symbols)))
    if fully_invested:
        cons.extend(FullyInvestedConstraint().to_cvxpy(w, ConstraintContext(symbols=symbols)))
    cons.append(w >= bounds.lower)
    cons.append(w <= bounds.upper)

    ctx = ConstraintContext(
        symbols=symbols,
        benchmark_weights=benchmark_weights,
        industry_map=industry_map,
        style_exposures=style_exposures,
        prev_weights=prev_weights,
    )
    if industry_map is not None and industry_deviation is not None:
        cons.extend(IndustryNeutralConstraint(deviation=industry_deviation).to_cvxpy(w, ctx))
    if style_exposures is not None and style_deviation is not None:
        cons.extend(StyleNeutralConstraint(deviation=style_deviation).to_cvxpy(w, ctx))
    if asset_deviation is not None:
        cons.extend(BenchmarkDeviationConstraint(max_deviation=asset_deviation).to_cvxpy(w, ctx))
    if extra_constraints:
        for c in extra_constraints:
            cons.extend(c.to_cvxpy(w, ctx))

    problem = cvx.Problem(objective, cons)
    try:
        problem.solve(solver=solver)
    except cvx.SolverError as exc:  # noqa: BLE001
        raise OptimizerInfeasibleError(f"index_enh 求解器失败: {exc}") from exc
    if problem.status not in ("optimal", "optimal_inaccurate"):
        raise OptimizerInfeasibleError(f"index_enh infeasible: status={problem.status}")
    return pd.Series(np.asarray(w.value, dtype=float), index=symbols, name="index_enhancement_weights")
