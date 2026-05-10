"""CombineScorer — 多因子组合打分器 (加权 / 因子收益模型)"""

from __future__ import annotations


class CombineScorer:
    """支持: equal_weight / ic_weighted / risk_parity_weighted / fama_macbeth

    M1.2 实现。
    """

    def __init__(self, method: str = "equal_weight") -> None:
        self.method = method

    def combine(self, factors_dict, **kwargs):  # noqa: ANN001
        raise NotImplementedError("M1.2 实现")
