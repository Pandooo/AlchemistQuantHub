"""权重边界 (Bounds dataclass)。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping


@dataclass
class Bounds:
    """权重边界声明。

    lower / upper: 全局上下限 (默认 long-only [0, 1])
    per_asset_lower / per_asset_upper: 单资产覆盖 (symbol -> bound)
    by_industry: {industry -> (lower, upper)} 行业总权重上下限
    by_style: {style -> (lower, upper)} 风格暴露上下限
    """

    lower: float = 0.0
    upper: float = 1.0
    per_asset_lower: Mapping[str, float] = field(default_factory=dict)
    per_asset_upper: Mapping[str, float] = field(default_factory=dict)
    by_industry: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    by_style: Mapping[str, tuple[float, float]] = field(default_factory=dict)

    def assert_valid(self) -> None:
        if self.lower > self.upper:
            raise ValueError(f"Bounds: lower {self.lower} > upper {self.upper}")
        for sym, lo in self.per_asset_lower.items():
            up = self.per_asset_upper.get(sym, self.upper)
            if lo > up:
                raise ValueError(f"Bounds: 单资产 {sym} lower {lo} > upper {up}")
        for ind, (lo, up) in self.by_industry.items():
            if lo > up:
                raise ValueError(f"Bounds: 行业 {ind} lower {lo} > upper {up}")
