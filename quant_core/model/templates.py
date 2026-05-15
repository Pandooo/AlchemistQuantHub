"""DEFAULT_MODEL_TEMPLATE — model-construct skill 渲染 model.py 用 (类比 factor.templates).

格式化 placeholder 与 model-spec skill SPEC.md header 字段一一对齐.
"""

DEFAULT_MODEL_TEMPLATE = '''"""{model_name} — {description}

origin: {origin}
scorer_hint: {scorer_hint}
"""

from __future__ import annotations

import pandas as pd

from quant_core.model import BaseModel, ModelFactorDep


class {class_name}(BaseModel):
    model_code = "{model_code}"
    model_name = "{model_name}"
    author = "{author}"
    version = "{version}"
    category = "{category}"
    market = "{market}"
    frequency = "{frequency}"
    description = "{description}"
    origin = "{origin}"
    scorer_hint = "{scorer_hint}"

    # D1 业务语义 (model 入 standard 时强制非空)
    theme = "{theme}"
    sub_logic = "{sub_logic}"
    variable_classes = ()
    factor_structure = "{factor_structure}"

    factor_dependencies = (
        # 示例 — 替换成 SPEC.md §3 声明的实际 factor_code
        ModelFactorDep("MOM_20", normalize="rank"),
        ModelFactorDep("VOL_60", normalize="zscore"),
    )

    hyperparameters = {{
        # 训练后 model-train skill 回写; 默认全 1 等权
        "weights": {{}},
    }}

    def predict(
        self,
        factors: dict[str, pd.DataFrame],
        data=None,
    ) -> pd.DataFrame:
        weights = self.hyperparameters.get("weights") or {{}}
        if not weights:
            # 未训练 → 等权
            n = len(self.factor_dependencies)
            weights = {{dep.factor_code: 1.0 / n for dep in self.factor_dependencies}}
        first = next(iter(factors.values()))
        score = pd.DataFrame(0.0, index=first.index, columns=first.columns)
        for code, w in weights.items():
            if code in factors:
                score = score.add(factors[code].mul(w), fill_value=0.0)
        return score
'''


def render_default_template(**kwargs: str) -> str:
    """渲染默认 model.py 模板.

    必填: class_name / model_code / model_name / author / version / category /
          market / frequency / description / origin / scorer_hint /
          theme / sub_logic / factor_structure
    """
    defaults = {
        "origin": "factor_combo",
        "scorer_hint": "linear",
        "theme": "",
        "sub_logic": "",
        "factor_structure": "",
    }
    return DEFAULT_MODEL_TEMPLATE.format(**{**defaults, **kwargs})
