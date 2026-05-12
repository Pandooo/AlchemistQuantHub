"""BaseFactor — AQH 唯一因子声明范式 (命令式, class-based 继承)

风格:
    class MyFactor(BaseFactor):
        factor_code = "MOM_20"
        dependencies = (Dependency("close", window=21),)
        def calc(self, data):
            return data["close"].pct_change(20).iloc[-1]

求值由 quant_core.factor.execute.execute_factor 处理 (逐日回放 + frequency 语义).
DAG 路径已于 1.0.0a8 移除, 算子表达需求改为在 calc 内手写 pandas / 参考 ops/operators/*.md 公式 (P8).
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
    # ★ PIT 重采样配套 matrix 名 (None=日频 matrix, 直接消费;
    #   非空=季度/年度 matrix, FactorRunner 调 pit_resampler.asof_resample_to_daily
    #   按公告日 backward merge_asof 重采样到目标日历再传入 calc).
    # 典型: Dependency("gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners", window=21,
    #       pit_anchor="gild_cn_eq_stock_fininfo_is_q_infopubldate_days")
    pit_anchor: str | None = None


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
