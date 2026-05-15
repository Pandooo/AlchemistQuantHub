"""example_linear_combo — D5 端到端示例 model (不入 standard).

origin: factor_combo
scorer_hint: linear

由 model-construct skill 渲染并据 SPEC §3 改写 factor_dependencies + predict.
"""

from __future__ import annotations

from quant_core.model import BaseModel, ModelFactorDep


class ExampleLinearCombo(BaseModel):
    model_code = "EXAMPLE_LINEAR_COMBO"
    model_name = "示例线性组合 model"
    author = "panyue"
    version = "0.1.0"
    category = "equity_alpha"
    market = "cn_eq"
    frequency = "daily"
    description = "D5 端到端示例 — MOM_20 + (-VOL_60) 等权 linear"
    origin = "factor_combo"
    scorer_hint = "linear"

    # D1 业务语义
    theme = "momentum_x_volatility"
    sub_logic = "cross_factor_combo"
    variable_classes = ("price",)
    factor_structure = "linear"

    factor_dependencies = (
        ModelFactorDep("MOM_20", normalize="rank"),
        ModelFactorDep("VOL_60", normalize="zscore"),
    )

    hyperparameters = {
        # 训练后 model-train skill 回写; 默认初值与 SPEC §3 一致
        "weights": {"MOM_20": 0.5, "VOL_60": -0.5},
    }

    def predict(self, factors, data=None):
        """score = 0.5 * rank(MOM_20) - 0.5 * zscore(VOL_60).

        factors: {factor_code: pd.DataFrame T×N (已归一化)}
        return: pd.DataFrame T×N score (与 factors[<any>] 同 shape)
        """
        weights = self.hyperparameters.get("weights") or {}
        if not factors:
            return None
        first = next(iter(factors.values()))
        # 用 .iloc[:0] 拿到空 frame 的索引/列结构, 再 add (避免 import pandas)
        score = first * 0.0
        for code, w in weights.items():
            if code in factors:
                score = score.add(factors[code].mul(w), fill_value=0.0)
        return score
