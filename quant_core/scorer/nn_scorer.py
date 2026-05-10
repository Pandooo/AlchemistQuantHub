"""NNScorer — 神经网络资产打分器 (深度因子合成)

依赖 ml extras: pip install -e .[ml] (torch)
M2 实现。
"""

from __future__ import annotations


class NNScorer:
    """M2 实现 (torch MLP 或 Transformer)"""

    def fit(self, *args, **kwargs):
        raise NotImplementedError("M2 实现 (torch)")

    def score(self, *args, **kwargs):
        raise NotImplementedError("M2 实现")
