"""CombineScorer — 多因子加权组合打分器.

method:
- "equal_weight" (默认): 每个 factor 1/N 等权
- "ic_weighted": 用训练窗 IC 加权 (IC 越高权重越大, 正负保留)
- "absolute_ic_weighted": 用 |IC| 加权 (忽略方向, 用 IC sign 控制)
- "risk_parity_weighted": 用 factor 自身波动率倒数加权 (简化版风险平价)

接口与 LinearScorer 对齐 (fit / score / score_panel). 不做线性回归 fit, 估出 weights 后
panel 加权.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class CombineScorer:
    method: str = "equal_weight"

    _factor_names: list[str] = field(default_factory=list)
    _last_coef: Any = field(default=None, init=False)  # pd.Series

    def fit(self, factors: dict, returns) -> "CombineScorer":
        import pandas as pd
        import numpy as np
        names = list(factors.keys())
        self._factor_names = names
        n = len(names)
        weights = pd.Series(np.zeros(n), index=names)

        if self.method == "equal_weight":
            weights[:] = 1.0 / n
        elif self.method in ("ic_weighted", "absolute_ic_weighted"):
            from quant_core.scorer.ic_scorer import ic_score
            ic_vals: dict[str, float] = {}
            for code in names:
                try:
                    payload = ic_score(factors[code], returns, periods=(1,))
                    ic_vals[code] = float(payload[1]["ic_mean"])
                except Exception:  # noqa: BLE001
                    ic_vals[code] = 0.0
            if self.method == "ic_weighted":
                values = pd.Series(ic_vals)
            else:
                values = pd.Series({k: abs(v) for k, v in ic_vals.items()})
            denom = float(values.abs().sum()) or 1.0
            weights = values / denom
        elif self.method == "risk_parity_weighted":
            inv_vol: dict[str, float] = {}
            for code in names:
                std = float(factors[code].std(axis=1, ddof=0).mean()) or 1e-6
                inv_vol[code] = 1.0 / std
            values = pd.Series(inv_vol)
            weights = values / float(values.sum())
        else:
            raise ValueError(f"未知 method={self.method!r}")

        self._last_coef = weights
        return self

    def score(self, factors_at_t: dict):
        if self._last_coef is None:
            raise RuntimeError("CombineScorer 未 fit")
        import pandas as pd
        names = self._factor_names
        X = pd.concat([factors_at_t[n] for n in names], axis=1, keys=names)
        return X.dot(self._last_coef.reindex(names).fillna(0))

    def score_panel(self, factors: dict, *, coef_mode: str = "last"):
        if self._last_coef is None:
            raise RuntimeError("CombineScorer 未 fit")
        import pandas as pd
        names = self._factor_names
        common_idx = None
        common_cols = None
        for n in names:
            df = factors[n]
            common_idx = df.index if common_idx is None else common_idx.intersection(df.index)
            common_cols = df.columns if common_cols is None else common_cols.intersection(df.columns)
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

    # 兼容老 API (M1.2 旧签名)
    def combine(self, factors_dict, **kwargs):
        if not self._factor_names:
            raise RuntimeError("CombineScorer.combine: 请先用 fit(factors, returns) 估 weights")
        return self.score_panel(factors_dict)
