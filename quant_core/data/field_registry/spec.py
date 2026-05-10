"""DataFieldSpec — 单字段语义。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    import pandas as pd


@dataclass(frozen=True)
class DataFieldSpec:
    code: str
    name: str
    category: str
    unit: str
    frequency: str
    shape: str
    definition: str
    notes: str
    # AQH 增量: matrix 名映射 (CQ 字段 code → AQH matrix 命名规范)
    matrix_name: str = ""
    # M1.5a-10: 同字段的替代源 matrix (如 close 主选 gild_..., 备选 tushare_..., wind_...)
    alternative_matrix_names: tuple[str, ...] = ()
    # 推荐主选 (默认 = matrix_name; 用于业务降级路由)
    primary_matrix_name: str = ""
    load_matrix: Callable[[object], "pd.DataFrame"] | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        if not self.primary_matrix_name and self.matrix_name:
            object.__setattr__(self, "primary_matrix_name", self.matrix_name)

    @property
    def all_matrix_names(self) -> tuple[str, ...]:
        """主选 + 替代列表 (去重保序)。"""
        primary = self.primary_matrix_name or self.matrix_name
        seen: dict[str, None] = {}
        if primary:
            seen[primary] = None
        for alt in self.alternative_matrix_names:
            seen[alt] = None
        return tuple(seen)

    def resolve(self, prefer_source: str | None = None) -> str:
        """按 prefer_source 路由到合适 matrix; 默认返主选。"""
        if prefer_source:
            for name in self.all_matrix_names:
                if name.startswith(f"{prefer_source}_"):
                    return name
        return self.primary_matrix_name or self.matrix_name

    def to_catalog_entry(self) -> dict:
        return {
            "code": self.code,
            "name": self.name,
            "category": self.category,
            "frequency": self.frequency,
            "shape": self.shape,
            "unit": self.unit,
            "definition": self.definition,
            "notes": self.notes,
            "matrix_name": self.matrix_name,
            "primary_matrix_name": self.primary_matrix_name,
            "alternative_matrix_names": list(self.alternative_matrix_names),
        }
