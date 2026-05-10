"""协方差模型 (sample / Ledoit-Wolf shrinkage / factor model 简化版)。"""

from __future__ import annotations

from enum import Enum

import numpy as np
import pandas as pd
from sklearn.covariance import LedoitWolf


class CovModel(str, Enum):
    SAMPLE = "sample"
    LEDOIT_WOLF = "ledoit_wolf"
    FACTOR_MODEL = "factor_model"


def sample_cov(returns: pd.DataFrame, *, ddof: int = 1) -> pd.DataFrame:
    """样本协方差 (date × symbol returns → symbol × symbol)。"""
    return returns.cov(ddof=ddof)


def ledoit_wolf_shrinkage(returns: pd.DataFrame) -> pd.DataFrame:
    """Ledoit-Wolf 收缩到对角矩阵。"""
    arr = returns.dropna(how="any")
    if len(arr) < 2:
        raise ValueError("ledoit_wolf 需要至少 2 行有效观测")
    lw = LedoitWolf().fit(arr.to_numpy())
    return pd.DataFrame(lw.covariance_, index=arr.columns, columns=arr.columns)


def factor_model_cov(
    exposures: pd.DataFrame,
    factor_cov: pd.DataFrame,
    specific_var: pd.Series | float = 0.0,
) -> pd.DataFrame:
    """简化因子协方差: cov = B Σ_f Bᵀ + diag(D)。

    Args:
        exposures: symbol × factor 暴露
        factor_cov: factor × factor 因子协方差
        specific_var: symbol → 残差方差 (Series 或 标量)
    """
    factor_cov = factor_cov.reindex(index=exposures.columns, columns=exposures.columns)
    common = exposures.dot(factor_cov).dot(exposures.T)
    if isinstance(specific_var, pd.Series):
        diag = np.diag(specific_var.reindex(exposures.index).fillna(0.0).to_numpy())
    else:
        diag = np.eye(len(exposures.index)) * float(specific_var)
    diag_df = pd.DataFrame(diag, index=exposures.index, columns=exposures.index)
    return common + diag_df


def resolve_cov(returns: pd.DataFrame, model: CovModel | str) -> pd.DataFrame:
    """按 CovModel 路由到具体函数 (factor_model 不通过此函数, 直接调 factor_model_cov)。"""
    name = CovModel(model) if not isinstance(model, CovModel) else model
    if name == CovModel.SAMPLE:
        return sample_cov(returns)
    if name == CovModel.LEDOIT_WOLF:
        return ledoit_wolf_shrinkage(returns)
    if name == CovModel.FACTOR_MODEL:
        raise ValueError(
            "factor_model 协方差请直接调用 factor_model_cov(exposures, factor_cov, specific_var)"
        )
    raise ValueError(f"未知 CovModel: {name}")
