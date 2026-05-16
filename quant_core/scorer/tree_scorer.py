"""TreeScorer — 树模型资产打分器.

接口与 LinearScorer 对齐 (fit / score / score_panel), 供 model-train --scorer tree 调用.

backend:
- "sklearn_gbr" (默认): sklearn.ensemble.GradientBoostingRegressor (常装, 无需 ml extras)
- "lightgbm": lightgbm.LGBMRegressor (需 ml extras: uv add lightgbm)
- "xgboost": xgboost.XGBRegressor (需 ml extras)

simplification (M2 起步): 不做每日横截面 OLS, 改全样本一次 fit + 全 panel predict.
后续 (M3+) 可扩展为 rolling fit 或每日截面 fit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class TreeScorer:
    backend: str = "sklearn_gbr"
    max_depth: int = 5
    n_estimators: int = 100
    learning_rate: float = 0.05
    random_state: int = 42

    _model: Any = field(default=None, init=False)
    _factor_names: list[str] = field(default_factory=list)
    _last_coef: Any = field(default=None, init=False)  # 占位, 让 run_train 一致访问

    def fit(self, factors: dict, returns) -> "TreeScorer":
        """全样本 (T*N) 拼成 (samples × K_factors) → 训练 1 棵树 / GBM.

        - factors: dict[name -> DataFrame T×N]
        - returns: DataFrame T×N (1 期收益, factor_t 对应的 t+1)
        """
        import pandas as pd
        import numpy as np
        names = list(factors.keys())
        self._factor_names = names

        # 把 factors / returns 展平为 (samples, K) 矩阵 + (samples,) 向量
        ret_flat = returns.shift(-1).stack(dropna=True)  # 用 shift(-1) 把 ret_{t+1} 归到 t
        feat_frames = []
        for n in names:
            feat_frames.append(factors[n].stack(dropna=False).rename(n))
        feat_df = pd.concat(feat_frames, axis=1)
        df = feat_df.join(ret_flat.rename("__y__"), how="inner").dropna()
        if len(df) < 20:
            raise ValueError(f"TreeScorer.fit: 训练样本太少 ({len(df)})")

        X = df[names].to_numpy()
        y = df["__y__"].to_numpy()

        self._model = _build_tree_estimator(self.backend, self)
        self._model.fit(X, y)
        # 用 feature_importances_ 充当伪 coef, 供 _last_coef 一致接口
        try:
            imps = self._model.feature_importances_
            self._last_coef = pd.Series(imps, index=names)
        except Exception:  # noqa: BLE001
            self._last_coef = pd.Series(np.zeros(len(names)), index=names)
        return self

    def score(self, factors_at_t: dict) -> Any:
        if self._model is None:
            raise RuntimeError("TreeScorer 未 fit")
        import pandas as pd
        names = self._factor_names
        X = pd.concat([factors_at_t[n] for n in names], axis=1, keys=names).to_numpy()
        return pd.Series(self._model.predict(X), index=factors_at_t[names[0]].index)

    def score_panel(self, factors: dict, *, coef_mode: str = "last"):
        """T×N 打分 — coef_mode 仅占位 (Tree 无线性系数 walk-forward 概念, 始终用 fit 后 model)."""
        if self._model is None:
            raise RuntimeError("TreeScorer 未 fit")
        import pandas as pd
        import numpy as np
        names = self._factor_names
        common_idx, common_cols = _intersect(factors, names)
        out = pd.DataFrame(np.nan, index=common_idx, columns=common_cols)
        for t in common_idx:
            row_frames = [factors[n].reindex(index=common_idx, columns=common_cols).loc[t] for n in names]
            X = pd.concat(row_frames, axis=1, keys=names)
            mask = X.notna().all(axis=1)
            if not mask.any():
                continue
            preds = self._model.predict(X[mask].to_numpy())
            out.loc[t, mask] = preds
        return out


def _build_tree_estimator(backend: str, cfg: TreeScorer):
    if backend == "sklearn_gbr":
        from sklearn.ensemble import GradientBoostingRegressor
        return GradientBoostingRegressor(
            max_depth=cfg.max_depth, n_estimators=cfg.n_estimators,
            learning_rate=cfg.learning_rate, random_state=cfg.random_state,
        )
    if backend == "lightgbm":
        import lightgbm as lgb
        return lgb.LGBMRegressor(
            max_depth=cfg.max_depth, n_estimators=cfg.n_estimators,
            learning_rate=cfg.learning_rate, random_state=cfg.random_state, verbose=-1,
        )
    if backend == "xgboost":
        import xgboost as xgb
        return xgb.XGBRegressor(
            max_depth=cfg.max_depth, n_estimators=cfg.n_estimators,
            learning_rate=cfg.learning_rate, random_state=cfg.random_state,
        )
    raise ValueError(f"未知 backend={backend!r}")


def _intersect(factors: dict, names: list[str]):
    common_idx = None
    common_cols = None
    for n in names:
        df = factors[n]
        common_idx = df.index if common_idx is None else common_idx.intersection(df.index)
        common_cols = df.columns if common_cols is None else common_cols.intersection(df.columns)
    return common_idx, common_cols
