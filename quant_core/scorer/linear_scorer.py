"""LinearScorer — 横截面线性回归资产打分器 (多因子合成)

输入多个因子值 + 未来收益; 每日横截面 OLS 回归得到因子系数, 用最新系数对资产打分。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, Ridge

from quant_core.data.adapter.event_state import sparse_observation_asof_to_calendar


@dataclass
class LinearScorer:
    """横截面线性回归打分器。

    fit(factors, returns):
        factors: dict[name -> DataFrame(date×symbol)]
        returns: DataFrame(date×symbol), 已经是 t 时刻预测的 t+1 收益
    score(factors_at_t):
        返回 Series(symbol -> score) — 用最新一组系数加权
    """

    use_ridge_on_collinear: bool = True
    ridge_alpha: float = 1e-6
    coef_history: pd.DataFrame = field(default_factory=lambda: pd.DataFrame())
    _factor_names: list[str] = field(default_factory=list)
    _last_coef: pd.Series | None = None

    def fit(
        self,
        factors: dict[str, pd.DataFrame],
        returns: pd.DataFrame,
    ) -> "LinearScorer":
        names = list(factors.keys())
        self._factor_names = names
        common_index = returns.index
        for df in factors.values():
            common_index = common_index.intersection(df.index)
        coefs: list[list[float]] = []
        date_list: list = []
        for date in common_index:
            x_cols = [factors[n].loc[date] for n in names]
            x_mat = pd.concat(x_cols, axis=1, keys=names)
            y_vec = returns.loc[date]
            mask = x_mat.notna().all(axis=1) & y_vec.notna()
            if mask.sum() < max(len(names) + 2, 5):
                coefs.append([float("nan")] * len(names))
                date_list.append(date)
                continue
            x_arr = x_mat[mask].to_numpy()
            y_arr = y_vec[mask].to_numpy()
            try:
                model = LinearRegression().fit(x_arr, y_arr)
                # 多重共线性 fallback: rank deficient → ridge
                if self.use_ridge_on_collinear:
                    rank = np.linalg.matrix_rank(x_arr)
                    if rank < x_arr.shape[1]:
                        model = Ridge(alpha=self.ridge_alpha).fit(x_arr, y_arr)
                coefs.append(list(model.coef_))
            except Exception:  # noqa: BLE001
                coefs.append([float("nan")] * len(names))
            date_list.append(date)
        self.coef_history = pd.DataFrame(coefs, index=pd.Index(date_list, name="date"), columns=names)
        if len(self.coef_history.dropna(how="all")):
            self._last_coef = self.coef_history.dropna(how="all").iloc[-1]
        return self

    def score(self, factors_at_t: dict[str, pd.Series]) -> pd.Series:
        if self._last_coef is None:
            raise RuntimeError("LinearScorer 未 fit, 无法 score")
        names = self._factor_names
        x = pd.concat([factors_at_t[n] for n in names], axis=1, keys=names)
        return x.dot(self._last_coef.reindex(names).fillna(0))

    def score_panel(
        self,
        factors: dict[str, pd.DataFrame],
        *,
        coef_mode: str = "last",
    ) -> pd.DataFrame:
        """T×N 面板打分, 供因子打分 / 评估卡片复用.

        coef_mode:
        - "last": 用 self._last_coef (训练后最新一组 coef) 静态打分
        - "walk_forward": 每日 t 用 coef_history.shift(1)[t] (t 前一日 coef) 打分,
          避免未来信息 (推荐评估窗使用)

        返回 T×N DataFrame, index = factors 各值共同 index, columns 共同 columns.
        """
        if self._last_coef is None:
            raise RuntimeError("LinearScorer 未 fit, 无法 score_panel")
        names = self._factor_names
        common_idx: pd.Index | None = None
        common_cols: pd.Index | None = None
        for n in names:
            df = factors[n]
            common_idx = df.index if common_idx is None else common_idx.intersection(df.index)
            common_cols = df.columns if common_cols is None else common_cols.intersection(df.columns)
        common_idx = common_idx if common_idx is not None else pd.Index([])
        common_cols = common_cols if common_cols is not None else pd.Index([])

        if coef_mode == "last":
            coef = self._last_coef.reindex(names).fillna(0.0)
            score = pd.DataFrame(0.0, index=common_idx, columns=common_cols)
            for n in names:
                c = float(coef[n])
                if c == 0.0:
                    continue
                score = score.add(
                    factors[n].reindex(index=common_idx, columns=common_cols) * c,
                    fill_value=0.0,
                )
            return score

        if coef_mode == "walk_forward":
            coef_lag = sparse_observation_asof_to_calendar(
                self.coef_history.shift(1),
                common_idx,
            )
            score = pd.DataFrame(0.0, index=common_idx, columns=common_cols)
            for n in names:
                if n not in coef_lag.columns:
                    continue
                weighted = factors[n].reindex(index=common_idx, columns=common_cols).mul(
                    coef_lag[n].fillna(0.0), axis=0
                )
                score = score.add(weighted, fill_value=0.0)
            return score

        raise ValueError(f"coef_mode={coef_mode!r} 不支持, 用 'last' 或 'walk_forward'")
