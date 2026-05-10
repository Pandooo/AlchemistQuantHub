"""risk_parity_optimizer — Equal Risk Contribution (ERC)

Maillard 迭代法: w_i ← (1/N) / σ_i 然后归一; 多轮迭代到风险贡献相等。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from quant_core.optimizer.bounds import Bounds


def _risk_contributions(weights: np.ndarray, sigma: np.ndarray) -> np.ndarray:
    portfolio_var = float(weights @ sigma @ weights)
    if portfolio_var <= 0:
        return np.zeros_like(weights)
    marginal = sigma @ weights
    return weights * marginal / np.sqrt(portfolio_var)


def _erc_objective(weights: np.ndarray, sigma: np.ndarray) -> float:
    rc = _risk_contributions(weights, sigma)
    target = rc.mean()
    return float(((rc - target) ** 2).sum())


def risk_parity_optimize(
    sigma: pd.DataFrame,
    *,
    bounds: Bounds | None = None,
    long_only: bool = True,
    fully_invested: bool = True,
    max_iter: int = 500,
) -> pd.Series:
    """Equal Risk Contribution; SLSQP 数值优化。"""
    bounds = bounds or Bounds()
    bounds.assert_valid()
    symbols = list(sigma.columns)
    n = len(symbols)
    sigma_vals = sigma.reindex(index=symbols, columns=symbols).to_numpy()
    x0 = np.ones(n) / n
    cons = []
    if fully_invested:
        cons.append({"type": "eq", "fun": lambda w: float(np.sum(w)) - 1.0})
    bnds = [
        (
            max(bounds.lower, 0.0) if long_only else bounds.lower,
            min(bounds.upper, 1.0) if fully_invested else bounds.upper,
        )
        for _ in range(n)
    ]
    res = minimize(
        _erc_objective,
        x0,
        args=(sigma_vals,),
        method="SLSQP",
        bounds=bnds,
        constraints=cons,
        options={"maxiter": max_iter, "ftol": 1e-10},
    )
    if not res.success and res.fun > 1e-4:
        # 没收敛但相对误差小, 仍接受; 否则回退到 1/σ 等权
        diag = np.sqrt(np.diag(sigma_vals))
        diag = np.where(diag > 0, diag, 1.0)
        w = (1.0 / diag) / (1.0 / diag).sum()
        return pd.Series(w, index=symbols, name="risk_parity_weights")
    return pd.Series(res.x, index=symbols, name="risk_parity_weights")
