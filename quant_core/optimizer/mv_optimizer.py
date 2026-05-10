"""mv_optimizer — 经典 Markowitz 均值方差优化。

max  μᵀw - 0.5 * λ * wᵀΣw
s.t. Σ w = 1, l ≤ w ≤ u, [extra constraints]
"""

from __future__ import annotations

import cvxpy as cvx
import numpy as np
import pandas as pd

from quant_core.optimizer.bounds import Bounds
from quant_core.optimizer.constraints import (
    Constraint,
    ConstraintContext,
    FullyInvestedConstraint,
    LongOnlyConstraint,
)


class OptimizerInfeasibleError(RuntimeError):
    pass


def mv_optimize(
    mu: pd.Series,
    sigma: pd.DataFrame,
    *,
    bounds: Bounds | None = None,
    constraints: list[Constraint] | None = None,
    risk_aversion: float = 1.0,
    benchmark_weights: pd.Series | None = None,
    industry_map: pd.Series | None = None,
    style_exposures: pd.DataFrame | None = None,
    prev_weights: pd.Series | None = None,
    long_only: bool = True,
    fully_invested: bool = True,
    solver: str = "CLARABEL",
) -> pd.Series:
    """均值方差优化, 返回 Series(symbol -> weight)。"""
    bounds = bounds or Bounds()
    bounds.assert_valid()
    symbols = list(mu.index)
    n = len(symbols)
    sigma_vals = sigma.reindex(index=symbols, columns=symbols).to_numpy()
    mu_vals = mu.to_numpy()

    w = cvx.Variable(n)
    objective = cvx.Maximize(mu_vals @ w - 0.5 * risk_aversion * cvx.quad_form(w, cvx.psd_wrap(sigma_vals)))

    cons: list = []
    if long_only:
        cons.extend(LongOnlyConstraint().to_cvxpy(w, ConstraintContext(symbols=symbols)))
    if fully_invested:
        cons.extend(FullyInvestedConstraint().to_cvxpy(w, ConstraintContext(symbols=symbols)))
    # bounds 全局
    cons.append(w >= bounds.lower)
    cons.append(w <= bounds.upper)
    # bounds 单资产
    for i, sym in enumerate(symbols):
        if sym in bounds.per_asset_lower:
            cons.append(w[i] >= bounds.per_asset_lower[sym])
        if sym in bounds.per_asset_upper:
            cons.append(w[i] <= bounds.per_asset_upper[sym])
    # 自定义约束
    if constraints:
        ctx = ConstraintContext(
            symbols=symbols,
            benchmark_weights=benchmark_weights,
            industry_map=industry_map,
            style_exposures=style_exposures,
            prev_weights=prev_weights,
        )
        for c in constraints:
            cons.extend(c.to_cvxpy(w, ctx))

    problem = cvx.Problem(objective, cons)
    try:
        problem.solve(solver=solver)
    except cvx.SolverError as exc:  # noqa: BLE001
        raise OptimizerInfeasibleError(f"MV 求解器失败: {exc}") from exc
    if problem.status not in ("optimal", "optimal_inaccurate"):
        raise OptimizerInfeasibleError(f"MV 求解 infeasible: status={problem.status}")
    return pd.Series(np.asarray(w.value, dtype=float), index=symbols, name="mv_weights")
