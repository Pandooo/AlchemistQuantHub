"""BaseFactor — CQ 风格 (jupyter notebook 形态) 兼容层

风格:
    class MyFactor(BaseFactor):
        factor_code = "MOM_20"
        dependencies = (Dependency("close", window=21),)
        def calc(self, data):
            return data["close"].pct_change(20).iloc[-1]

底层在 M1+ 编译为 DAG 执行 (见 quant_core.factor.convert.to_dag)。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FactorMetadata:
    factor_code: str
    factor_name: str
    author: str
    version: str
    category: str
    market: str
    frequency: str
    description: str


@dataclass(frozen=True)
class Dependency:
    field: str
    window: int = 1


@dataclass(frozen=True)
class FactorDefinition:
    dependencies: tuple[Dependency, ...]


class BaseFactor:
    factor_code: str = ""
    factor_name: str = ""
    author: str = ""
    version: str = ""
    category: str = ""
    market: str = ""
    frequency: str = ""
    description: str = ""
    dependencies: tuple[Dependency | str, ...] = ()

    @classmethod
    def metadata(cls) -> FactorMetadata:
        return FactorMetadata(
            factor_code=cls.factor_code,
            factor_name=cls.factor_name,
            author=cls.author,
            version=cls.version,
            category=cls.category,
            market=cls.market,
            frequency=cls.frequency,
            description=cls.description,
        )

    @classmethod
    def definition(cls) -> FactorDefinition:
        deps = cls.dependencies
        if isinstance(deps, str):
            deps = (deps,)
        normalized: list[Dependency] = []
        for item in deps:
            if isinstance(item, Dependency):
                normalized.append(item)
            else:
                normalized.append(Dependency(field=str(item), window=1))
        return FactorDefinition(dependencies=tuple(normalized))

    def calc(self, data: Any) -> Any:
        raise NotImplementedError(
            f"{self.__class__.__name__} 必须实现 calc(self, data)"
        )
