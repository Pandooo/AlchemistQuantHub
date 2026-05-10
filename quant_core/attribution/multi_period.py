"""多期归因 — Carino 链式 smoothing

闭包性: Σ_t (各分量 × β_t) ≈ 累积主动收益, 容差 1bps。

Carino 系数:
  R_p = Π(1 + r_p_t) - 1; R_b = Π(1 + r_b_t) - 1
  k_t = ln(1 + r_p_t) - ln(1 + r_b_t)         (主动几何贡献)
  K = ln(1 + R_p) - ln(1 + R_b)
  β_t = k_t / (R_p - R_b)  if R_p ≠ R_b else (1 + r_b_t) / (1 + R_b)
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def carino_smoothing(
    period_results: list[dict],
    *,
    alpha_total: float | None = None,
) -> dict:
    """
    Args:
        period_results: list of dicts, each containing:
            'date', 'r_p', 'r_b', 'allocation', 'selection', 'interaction' (单期分量)
        alpha_total: 已知累积超额 (None 时由各期 r_p, r_b 计算)
    Returns:
        {'allocation', 'selection', 'interaction', 'residual', 'beta_series', 'closure_residual'}
    """
    if not period_results:
        return {
            "allocation": 0.0,
            "selection": 0.0,
            "interaction": 0.0,
            "residual": 0.0,
            "beta_series": pd.Series(dtype=float),
            "closure_residual": 0.0,
        }
    rp_list = [float(r["r_p"]) for r in period_results]
    rb_list = [float(r["r_b"]) for r in period_results]
    R_p = float(np.prod(1 + np.asarray(rp_list)) - 1)
    R_b = float(np.prod(1 + np.asarray(rb_list)) - 1)
    if alpha_total is None:
        alpha_total = R_p - R_b

    if abs(R_p - R_b) < 1e-12:
        # 退化: β_t = (1 + r_b_t) / (1 + R_b)
        denom = 1 + R_b
        betas = [(1 + rb) / denom if abs(denom) > 1e-12 else 1.0 for rb in rb_list]
    else:
        K = math.log(1 + R_p) - math.log(1 + R_b)
        betas = []
        for rp_t, rb_t in zip(rp_list, rb_list):
            k_t = math.log(1 + rp_t) - math.log(1 + rb_t)
            # Carino: β_t = k_t / K * (R_p - R_b) / (r_p_t - r_b_t)
            if abs(rp_t - rb_t) < 1e-12:
                betas.append(1.0)
            else:
                betas.append((k_t / K) * (R_p - R_b) / (rp_t - rb_t))

    alloc_smooth = sum(r["allocation"] * b for r, b in zip(period_results, betas))
    selec_smooth = sum(r["selection"] * b for r, b in zip(period_results, betas))
    inter_smooth = sum(r["interaction"] * b for r, b in zip(period_results, betas))
    sum_components = alloc_smooth + selec_smooth + inter_smooth
    residual = alpha_total - sum_components
    closure = abs(alpha_total - sum_components)
    dates = [r.get("date", i) for i, r in enumerate(period_results)]
    return {
        "allocation": float(alloc_smooth),
        "selection": float(selec_smooth),
        "interaction": float(inter_smooth),
        "residual": float(residual),
        "beta_series": pd.Series(betas, index=pd.Index(dates, name="date"), name="carino_beta"),
        "closure_residual": float(closure),
        "alpha_total": float(alpha_total),
    }


def multi_period_attribution(
    period_results: list[dict],
    *,
    alpha_total: float | None = None,
) -> dict:
    """对外公开入口 (默认 Carino)。"""
    return carino_smoothing(period_results, alpha_total=alpha_total)
