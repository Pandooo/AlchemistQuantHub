"""Barra 风格归因

每日横截面加权最小二乘 (WLS): r_i = α + Σ_k f_k × β_ik + ε_i
- f_k: 因子收益 (待估)
- β_ik: 资产 i 在因子 k 的暴露 (输入)
- ε_i: 资产特质收益

输出: 因子收益时序 + 残差 + R²。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import statsmodels.api as sm


DEFAULT_BARRA_FACTORS = (
    "size",
    "value",
    "momentum",
    "volatility",
    "growth",
    "profitability",
    "leverage",
    "liquidity",
    "beta",
    "nonlinear_size",
)


@dataclass
class BarraResult:
    factor_returns: pd.DataFrame  # date × factor
    residuals: pd.DataFrame  # date × symbol
    r_squared: pd.Series  # date → R²
    factors: list[str] = field(default_factory=list)


class BarraStyle:
    """Barra 风格归因器。"""

    def __init__(self, factors: list[str] | None = None) -> None:
        self.factors = list(factors) if factors else list(DEFAULT_BARRA_FACTORS)

    def attribute(
        self,
        returns: pd.DataFrame,
        exposures: dict[str, pd.DataFrame],
        weights: pd.DataFrame | None = None,
    ) -> BarraResult:
        """
        Args:
            returns: date × symbol 单期收益
            exposures: dict[factor_name -> DataFrame(date × symbol)]
            weights: date × symbol 回归权重 (默认等权)
        """
        all_dates = returns.index
        all_symbols = returns.columns
        factor_names = [f for f in self.factors if f in exposures]
        if not factor_names:
            raise ValueError("exposures 必须包含至少一个声明的 factor")

        f_returns: list[list[float]] = []
        residuals_rows: list[pd.Series] = []
        r2_list: list[float] = []
        date_index: list = []
        for date in all_dates:
            y = returns.loc[date]
            X_cols = []
            for fname in factor_names:
                exp_df = exposures[fname]
                if date in exp_df.index:
                    X_cols.append(exp_df.loc[date].rename(fname))
                else:
                    X_cols.append(pd.Series(np.nan, index=all_symbols, name=fname))
            X = pd.concat(X_cols, axis=1)
            mask = X.notna().all(axis=1) & y.notna()
            if mask.sum() < len(factor_names) + 2:
                f_returns.append([float("nan")] * len(factor_names))
                residuals_rows.append(pd.Series(np.nan, index=all_symbols))
                r2_list.append(float("nan"))
                date_index.append(date)
                continue
            X_arr = sm.add_constant(X[mask].to_numpy())
            y_arr = y[mask].to_numpy()
            try:
                if weights is not None and date in weights.index:
                    w_arr = weights.loc[date][mask].to_numpy()
                    if (w_arr > 0).all():
                        model = sm.WLS(y_arr, X_arr, weights=w_arr).fit()
                    else:
                        model = sm.OLS(y_arr, X_arr).fit()
                else:
                    model = sm.OLS(y_arr, X_arr).fit()
                # params[0] = intercept; params[1:] = factor returns
                f_returns.append(list(model.params[1:]))
                resid_series = pd.Series(np.nan, index=all_symbols)
                resid_series[mask] = model.resid
                residuals_rows.append(resid_series)
                r2_list.append(float(model.rsquared))
            except Exception:  # noqa: BLE001
                f_returns.append([float("nan")] * len(factor_names))
                residuals_rows.append(pd.Series(np.nan, index=all_symbols))
                r2_list.append(float("nan"))
            date_index.append(date)

        factor_returns_df = pd.DataFrame(
            f_returns, index=pd.Index(date_index, name="date"), columns=factor_names
        )
        residuals_df = pd.DataFrame(residuals_rows, index=pd.Index(date_index, name="date"))
        r2_series = pd.Series(r2_list, index=pd.Index(date_index, name="date"), name="r_squared")
        return BarraResult(
            factor_returns=factor_returns_df,
            residuals=residuals_df,
            r_squared=r2_series,
            factors=factor_names,
        )
