"""
Kuramoto Synchronization Factors (2 sub-factors)
SPEC: factor/research/panyue/kuramoto_sync/SPEC.md (v0.1.0)
Paper: arXiv:2510.22597 — Cluster-Mediated Synchronization Dynamics
       in Globally Coupled Oscillators with Inertia

KuramotoSyncCos:    cos(phi_i - Phi)  averaged over L_AVG days
KuramotoSyncEnergy: -R * cos(phi_i - Phi)  averaged over L_AVG days
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.signal import hilbert

from quant_core.factor import BaseFactor, Dependency, Mask, PostProcess
from quant_core.factor import WINSORIZE_3SIGMA, STANDARDIZE_RANK

F_CLOSE = "gild_cn_eq_stock_quote_1d_close_price"
F_ADJ = "gild_cn_eq_stock_quote_1d_adj_factor"

W_HILBERT = 60
L_AVG = 20
WINDOW = W_HILBERT + L_AVG + 5

COMMON_DEPS = (
    Dependency(F_CLOSE, window=WINDOW),
    Dependency(F_ADJ, window=WINDOW),
)

COMMON_POST = (
    WINSORIZE_3SIGMA,
    STANDARDIZE_RANK,
)

MIN_VALID_RATIO = 0.8
MIN_CROSS_SECTION = 30


def _compute_phases_and_order(log_ret_window: np.ndarray):
    """Hilbert transform on (W_HILBERT, N_stocks), return phases, R, Phi."""
    n_days, n_stocks = log_ret_window.shape

    valid_mask = np.isfinite(log_ret_window).sum(axis=0) >= n_days * MIN_VALID_RATIO
    cleaned = np.where(np.isfinite(log_ret_window), log_ret_window, 0.0)

    phases = np.full(n_stocks, np.nan)
    analytic = hilbert(cleaned, axis=0)
    raw_phases = np.angle(analytic[-1, :])
    phases[valid_mask] = raw_phases[valid_mask]

    valid_phases = phases[np.isfinite(phases)]
    if len(valid_phases) < MIN_CROSS_SECTION:
        return phases, np.nan, np.nan

    Z = np.mean(np.exp(1j * valid_phases))
    R = float(np.abs(Z))
    Phi = float(np.angle(Z))
    return phases, R, Phi


def _rolling_sync(log_ret: pd.DataFrame, mode: str) -> pd.Series:
    """Compute L_AVG-day averaged sync factor for all stocks.

    mode: 'cos' for Factor A, 'energy' for Factor B.
    """
    arr = log_ret.values
    n_total, n_stocks = arr.shape
    n_needed = W_HILBERT + L_AVG - 1

    if n_total < n_needed:
        return pd.Series(np.nan, index=log_ret.columns)

    tail = arr[-(n_needed):]
    daily_values = np.full((L_AVG, n_stocks), np.nan)

    for d in range(L_AVG):
        window = tail[d : d + W_HILBERT]
        phases, R, Phi = _compute_phases_and_order(window)
        if np.isnan(R):
            continue
        cos_dev = np.cos(phases - Phi)
        if mode == "cos":
            daily_values[d] = cos_dev
        else:
            daily_values[d] = -R * cos_dev

    factor_val = np.nanmean(daily_values, axis=0)
    return pd.Series(factor_val, index=log_ret.columns)


class KuramotoSyncCos(BaseFactor):
    factor_code = "KURAMOTO_SYNC_COS"
    factor_name = "Kuramoto截面相位同步因子"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = (
        "Kuramoto序参量截面相位对齐余弦: "
        "cos(phi_i - Phi) averaged over 20 days, "
        "度量个股与市场共识方向的一致性"
    )
    origin = "self_built"

    dependencies = COMMON_DEPS
    masks = ()
    post_processing = COMMON_POST

    def calc(self, data):
        close = data[F_CLOSE]
        adj = data[F_ADJ]
        close_adj = close * adj
        log_ret = np.log(close_adj).diff().iloc[1:]
        return _rolling_sync(log_ret, mode="cos")


class KuramotoSyncEnergy(BaseFactor):
    factor_code = "KURAMOTO_SYNC_ENERGY"
    factor_name = "Kuramoto截面同步势能因子"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = (
        "Kuramoto势能: -R * cos(phi_i - Phi) averaged over 20 days, "
        "融合市场同步度R的截面势能信号"
    )
    origin = "self_built"

    dependencies = COMMON_DEPS
    masks = ()
    post_processing = COMMON_POST

    def calc(self, data):
        close = data[F_CLOSE]
        adj = data[F_ADJ]
        close_adj = close * adj
        log_ret = np.log(close_adj).diff().iloc[1:]
        return _rolling_sync(log_ret, mode="energy")
