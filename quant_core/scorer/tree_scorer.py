"""TreeScorer — 树模型资产打分器 (XGBoost / LightGBM)

依赖 ml extras: pip install -e .[ml]
M2 实现。
"""

from __future__ import annotations


class TreeScorer:
    """M2 实现 (lightgbm / xgboost)"""

    def __init__(self, backend: str = "lightgbm") -> None:
        self.backend = backend

    def fit(self, *args, **kwargs):
        raise NotImplementedError("M2 实现")

    def score(self, *args, **kwargs):
        raise NotImplementedError("M2 实现")
