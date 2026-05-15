"""quant_core.search.space — D4 搜索空间定义.

将 D3 算子参数化层 (parameter_index) + D1 业务语义层 (semantics_signature)
合成可枚举的"搜索点集合", 供 algorithms (grid / random / bayesian) 消费.

入口契约:
    space = SearchSpace.from_catalog(operators=["MA", "STD_TS"])
    for point in GridSearch().iterate(space):
        # point.params = {"MA": {"n": 5}, "STD_TS": {"n": 60}}
        ...

semantics_filter 形态与 BaseFactor.semantics_signature() 对齐:
    (theme, sub_logic, frozenset(variable_classes), factor_structure)
任一维空 → 不约束; variable_classes 用子集匹配 (filter ⊂ signature 即接受).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml

DEFAULT_CATALOG_PATH = Path("quant_core/factor/ops/catalog.yaml")


@dataclass(frozen=True)
class ParameterAxis:
    """单算子单参数的搜索轴 (来自 catalog.yaml#parameter_index 单元)."""

    operator: str
    param: str
    values: tuple[Any, ...]
    default: Any
    type_hint: str = "int"
    rationale: str = ""

    def __post_init__(self) -> None:
        if not self.values:
            raise ValueError(
                f"ParameterAxis {self.operator}.{self.param}: values 不能为空 "
                f"(catalog.yaml 中 search_bounds 为空列表则该参数不应进入搜索空间)"
            )


@dataclass(frozen=True)
class SearchPoint:
    """搜索空间中的一个具体取值组合.

    params: {operator_name: {param_name: value, ...}, ...}
    """

    params: dict[str, dict[str, Any]]

    def get(self, operator: str, param: str, default: Any = None) -> Any:
        return self.params.get(operator, {}).get(param, default)

    def to_signature(self) -> str:
        """稳定化字符串签名, 供日志 / 缓存键使用 (按算子名 + 参数名字典序)."""
        parts: list[str] = []
        for op in sorted(self.params):
            for p in sorted(self.params[op]):
                parts.append(f"{op}.{p}={self.params[op][p]}")
        return "|".join(parts)


_EMPTY_SEMANTICS: tuple[str, str, frozenset[str], str] = ("", "", frozenset(), "")


@dataclass
class SearchSpace:
    """搜索空间 = 一组算子参数轴 + 可选语义过滤.

    semantics_filter: 4-tuple, 默认全空 (不过滤). D5 ModelSearchRunner 联动 factor pool 时
    用本字段判断 BaseFactor.semantics_signature() 是否命中.
    """

    axes: tuple[ParameterAxis, ...]
    semantics_filter: tuple[str, str, frozenset[str], str] = field(
        default_factory=lambda: _EMPTY_SEMANTICS
    )

    @classmethod
    def from_catalog(
        cls,
        operators: Iterable[str],
        catalog_path: str | Path = DEFAULT_CATALOG_PATH,
        semantics_filter: tuple[str, str, frozenset[str], str] | None = None,
    ) -> "SearchSpace":
        """从 catalog.yaml#parameter_index 加载指定算子的搜索轴.

        - 算子未在 parameter_index 声明 → ValueError (引导跑 D3 build_parameter_index.py --update)
        - 算子声明为 {} (如 CSRANK 显式无参数) → 跳过, 不产生轴
        - 多参数算子 → 每个参数独立成 ParameterAxis
        """
        path = Path(catalog_path)
        if not path.exists():
            raise FileNotFoundError(f"catalog.yaml not found: {path}")
        with path.open(encoding="utf-8") as f:
            catalog = yaml.safe_load(f) or {}
        param_idx = catalog.get("parameter_index") or {}
        if not param_idx:
            raise ValueError(
                f"catalog.yaml schema_version={catalog.get('schema_version')!r} "
                f"无 parameter_index 顶层节; 需先跑 "
                f"agent/skills/factor/ops/scripts/build_parameter_index.py --update"
            )
        axes: list[ParameterAxis] = []
        missing: list[str] = []
        for op in operators:
            if op not in param_idx:
                missing.append(op)
                continue
            op_meta = param_idx[op] or {}
            for param_name, param_meta in op_meta.items():
                bounds = param_meta.get("search_bounds") or ()
                axes.append(
                    ParameterAxis(
                        operator=op,
                        param=param_name,
                        values=tuple(bounds),
                        default=param_meta.get("default"),
                        type_hint=param_meta.get("type", "int"),
                        rationale=param_meta.get("rationale", ""),
                    )
                )
        if missing:
            raise ValueError(
                f"算子 {missing} 未在 catalog.yaml#parameter_index 声明; "
                f"请在 quant_core/factor/ops/operators/<NAME>.md 内补 yaml block, "
                f"然后跑 build_parameter_index.py --update"
            )
        return cls(
            axes=tuple(axes),
            semantics_filter=semantics_filter or _EMPTY_SEMANTICS,
        )

    def cardinality(self) -> int:
        """搜索空间笛卡尔积大小; 空 axes → 1 (空 SearchPoint, 与 GridSearch 行为一致)."""
        n = 1
        for axis in self.axes:
            n *= len(axis.values)
        return n

    def matches_semantics(
        self, signature: tuple[str, str, frozenset[str], str]
    ) -> bool:
        """判断给定因子 semantics_signature 是否被本空间的 semantics_filter 接受.

        每一维: filter 为空 → 不约束; 非空 → 必须相等. variable_classes 用子集匹配
        (filter ⊆ signature 即接受, 因为信号侧通常列举更多变量类).
        """
        f_theme, f_sub, f_vars, f_struct = self.semantics_filter
        s_theme, s_sub, s_vars, s_struct = signature
        if f_theme and f_theme != s_theme:
            return False
        if f_sub and f_sub != s_sub:
            return False
        if f_vars and not f_vars.issubset(s_vars):
            return False
        if f_struct and f_struct != s_struct:
            return False
        return True
