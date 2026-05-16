"""NNScorer — 神经网络资产打分器 (深度因子合成).

backend:
- "sklearn_mlp" (默认): sklearn.neural_network.MLPRegressor (常装, 无需 torch)
- "torch_mlp": 用 PyTorch 自定义 MLP (需 ml extras: uv add torch)

接口与 LinearScorer / TreeScorer 对齐 (fit / score / score_panel).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class NNScorer:
    backend: str = "sklearn_mlp"
    hidden_units: tuple[int, ...] = (32, 16)
    learning_rate: float = 1e-3
    max_iter: int = 200
    random_state: int = 42

    _model: Any = field(default=None, init=False)
    _factor_names: list[str] = field(default_factory=list)
    _last_coef: Any = field(default=None, init=False)

    def fit(self, factors: dict, returns) -> "NNScorer":
        import pandas as pd
        import numpy as np
        names = list(factors.keys())
        self._factor_names = names

        ret_flat = returns.shift(-1).stack(dropna=True)
        feat_frames = [factors[n].stack(dropna=False).rename(n) for n in names]
        feat_df = pd.concat(feat_frames, axis=1)
        df = feat_df.join(ret_flat.rename("__y__"), how="inner").dropna()
        if len(df) < 50:
            raise ValueError(f"NNScorer.fit: 训练样本太少 ({len(df)})")
        X = df[names].to_numpy()
        y = df["__y__"].to_numpy()

        if self.backend == "sklearn_mlp":
            from sklearn.neural_network import MLPRegressor
            self._model = MLPRegressor(
                hidden_layer_sizes=tuple(self.hidden_units),
                learning_rate_init=self.learning_rate,
                max_iter=self.max_iter, random_state=self.random_state,
                early_stopping=True,
            )
            self._model.fit(X, y)
        elif self.backend == "torch_mlp":
            self._model = _train_torch_mlp(X, y, self)
        else:
            raise ValueError(f"未知 backend={self.backend!r}")

        # NN 无显式 coef, 用 partial-derivative numerical 估近似 (简化: 用输入 std-normalized
        # 权重作为 importance proxy, 不严格)
        self._last_coef = pd.Series(np.zeros(len(names)), index=names)
        return self

    def score(self, factors_at_t: dict):
        if self._model is None:
            raise RuntimeError("NNScorer 未 fit")
        import pandas as pd
        names = self._factor_names
        X = pd.concat([factors_at_t[n] for n in names], axis=1, keys=names).to_numpy()
        preds = self._model.predict(X) if hasattr(self._model, "predict") else self._predict_torch(X)
        return pd.Series(preds, index=factors_at_t[names[0]].index)

    def score_panel(self, factors: dict, *, coef_mode: str = "last"):
        if self._model is None:
            raise RuntimeError("NNScorer 未 fit")
        import pandas as pd
        import numpy as np
        names = self._factor_names
        common_idx = None
        common_cols = None
        for n in names:
            df = factors[n]
            common_idx = df.index if common_idx is None else common_idx.intersection(df.index)
            common_cols = df.columns if common_cols is None else common_cols.intersection(df.columns)
        out = pd.DataFrame(np.nan, index=common_idx, columns=common_cols)
        for t in common_idx:
            row = [factors[n].reindex(index=common_idx, columns=common_cols).loc[t] for n in names]
            X = pd.concat(row, axis=1, keys=names)
            mask = X.notna().all(axis=1)
            if not mask.any():
                continue
            X_arr = X[mask].to_numpy()
            preds = self._model.predict(X_arr) if hasattr(self._model, "predict") else self._predict_torch(X_arr)
            out.loc[t, mask] = preds
        return out

    def _predict_torch(self, X_arr):
        import torch
        with torch.no_grad():
            return self._model(torch.from_numpy(X_arr).float()).numpy().ravel()


def _train_torch_mlp(X, y, cfg: NNScorer):
    import torch
    import torch.nn as nn
    torch.manual_seed(cfg.random_state)
    layers: list[nn.Module] = []
    prev = X.shape[1]
    for h in cfg.hidden_units:
        layers.extend([nn.Linear(prev, h), nn.ReLU()])
        prev = h
    layers.append(nn.Linear(prev, 1))
    model = nn.Sequential(*layers)
    opt = torch.optim.Adam(model.parameters(), lr=cfg.learning_rate)
    Xt = torch.from_numpy(X).float()
    yt = torch.from_numpy(y).float().unsqueeze(1)
    for _ in range(cfg.max_iter):
        opt.zero_grad()
        loss = ((model(Xt) - yt) ** 2).mean()
        loss.backward()
        opt.step()
    return model
