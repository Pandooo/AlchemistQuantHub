"""FactorSpec — 因子规约 schema (dataclass)

承载 factor/research/<user>/<name>/SPEC.md 的结构化版本: 公式 / 字段依赖 / 评估锚点 / IC 阈值 / 数据源 / 来源用户。
validate() 返回 error 列表 (空 = 通过), 用于 standardize 前的硬门槛。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FactorSpec:
    name: str
    version: str
    formula_md_path: str  # 指向 quant_core/factor/ops/operators/<op>.md 或 factor/research/.../SPEC.md
    fields_required: list[str] = field(default_factory=list)
    anchor_dates: list[str] = field(default_factory=list)
    ic_threshold: float = 0.0
    source_user: str = ""
    market: str = "cn_eq"
    frequency: str = "1d"
    description: str = ""
    lineage: dict[str, list[str]] = field(default_factory=dict)

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.name:
            errors.append("FactorSpec.name 不能为空")
        if not self.version:
            errors.append("FactorSpec.version 不能为空")
        if not self.formula_md_path:
            errors.append("FactorSpec.formula_md_path 不能为空")
        if not isinstance(self.fields_required, list) or not self.fields_required:
            errors.append("FactorSpec.fields_required 必须为非空 list")
        if not isinstance(self.anchor_dates, list):
            errors.append("FactorSpec.anchor_dates 必须为 list")
        if not isinstance(self.ic_threshold, (int, float)):
            errors.append("FactorSpec.ic_threshold 必须为数值")
        if self.ic_threshold < -1.0 or self.ic_threshold > 1.0:
            errors.append("FactorSpec.ic_threshold 应在 [-1, 1] 范围")
        if not self.source_user:
            errors.append("FactorSpec.source_user 不能为空")
        return errors
