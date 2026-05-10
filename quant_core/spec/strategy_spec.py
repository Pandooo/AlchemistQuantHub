"""StrategySpec — 策略规约 schema (dataclass)

承载 strategy/research/<user>/<cat>/<name>/SPEC.md 的结构化版本。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class StrategySpec:
    name: str
    version: str
    factor_specs: list[str] = field(default_factory=list)  # 引用 factor/standard/<name>/v{N}/
    universe: str = ""  # hs300 / csi500 / csi1000 / custom:xxx
    rebal_freq: str = "1m"
    weight_method: str = "mv"  # mv / risk_parity / tracking_error / cvxpy_general / index_enhancement
    costs: dict[str, float] = field(default_factory=dict)
    anchor_navs: dict[str, float] = field(default_factory=dict)
    market: str = "cn_eq"
    description: str = ""
    lineage: dict[str, list[str]] = field(default_factory=dict)

    VALID_WEIGHT_METHODS = ("mv", "risk_parity", "tracking_error", "cvxpy_general", "index_enhancement")
    VALID_REBAL_FREQ = ("1d", "1w", "1m", "3m", "6m", "1y")

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.name:
            errors.append("StrategySpec.name 不能为空")
        if not self.version:
            errors.append("StrategySpec.version 不能为空")
        if not self.universe:
            errors.append("StrategySpec.universe 不能为空")
        if self.weight_method not in self.VALID_WEIGHT_METHODS:
            errors.append(
                f"StrategySpec.weight_method 必须是 {self.VALID_WEIGHT_METHODS}, 收到 {self.weight_method!r}"
            )
        if self.rebal_freq not in self.VALID_REBAL_FREQ:
            errors.append(
                f"StrategySpec.rebal_freq 必须是 {self.VALID_REBAL_FREQ}, 收到 {self.rebal_freq!r}"
            )
        if not isinstance(self.factor_specs, list):
            errors.append("StrategySpec.factor_specs 必须为 list")
        if not isinstance(self.costs, dict):
            errors.append("StrategySpec.costs 必须为 dict")
        if not isinstance(self.anchor_navs, dict):
            errors.append("StrategySpec.anchor_navs 必须为 dict")
        return errors
