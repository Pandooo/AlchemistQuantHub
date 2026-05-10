"""cvxpy_general_optimizer — 用户自定义凸优化框架

让用户传入 cvxpy.Expression 作为目标函数, 我们处理标准约束 + bounds + RunRecord。
"""

from __future__ import annotations

from typing import Callable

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
from quant_core.optimizer.mv_optimizer import OptimizerInfeasibleError


def cvxpy_general_optimize(
    symbols: list[str],
    objective_builder: Callable[[cvx.Variable], cvx.Expression],
    *,
    is_minimize: bool = False,
    bounds: Bounds | None = None,
    constraints: list[Constraint] | None = None,
    benchmark_weights: pd.Series | None = None,
    industry_map: pd.Series | None = None,
    style_exposures: pd.DataFrame | None = None,
    prev_weights: pd.Series | None = None,
    long_only: bool = True,
    fully_invested: bool = True,
    solver: str = "CLARABEL",
) -> pd.Series:
    """通用凸优化。

    Args:
        symbols: 资产列表
        objective_builder: 接收 cvxpy 变量 (n,), 返回 cvxpy.Expression (目标函数)
        is_minimize: True = Minimize, False = Maximize (默认 Maximize)
        bounds / constraints / benchmark_weights / ...: 与其他 optimizer 一致
    """
    bounds = bounds or Bounds()
    bounds.assert_valid()
    n = len(symbols)
    w = cvx.Variable(n)
    expr = objective_builder(w)
    objective = cvx.Minimize(expr) if is_minimize else cvx.Maximize(expr)

    cons: list = []
    if long_only:
        cons.extend(LongOnlyConstraint().to_cvxpy(w, ConstraintContext(symbols=symbols)))
    if fully_invested:
        cons.extend(FullyInvestedConstraint().to_cvxpy(w, ConstraintContext(symbols=symbols)))
    cons.append(w >= bounds.lower)
    cons.append(w <= bounds.upper)
    for i, sym in enumerate(symbols):
        if sym in bounds.per_asset_lower:
            cons.append(w[i] >= bounds.per_asset_lower[sym])
        if sym in bounds.per_asset_upper:
            cons.append(w[i] <= bounds.per_asset_upper[sym])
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
        raise OptimizerInfeasibleError(f"cvxpy_general 求解器失败: {exc}") from exc
    if problem.status not in ("optimal", "optimal_inaccurate"):
        raise OptimizerInfeasibleError(f"cvxpy_general infeasible: status={problem.status}")
    return pd.Series(np.asarray(w.value, dtype=float), index=symbols, name="cvxpy_general_weights")
