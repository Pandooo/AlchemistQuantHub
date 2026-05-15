"""BaseModel — AQH model 唯一声明范式 (M2 D5 起步切片, beta).

风格:
    class MyModel(BaseModel):
        model_code = "EQ_MULTI_LINEAR_V1"
        factor_dependencies = (
            ModelFactorDep("MOM_20", normalize="rank"),
            ModelFactorDep("VOL_60", normalize="zscore"),
        )
        scorer_hint = "linear"

        def predict(self, factors, data=None):
            return 0.6 * factors["MOM_20"] - 0.4 * factors["VOL_60"]

求值由 quant_core.model.runner.ModelRunner 处理 (类比 FactorRunner).

P1: model.py 内只声明 + 实现 predict, **不在 model.py 内做训练**. 训练参数估计
由 model-train skill 编排, 训完回写 hyperparameters 类属性, 再由 predict 消费.

beta — 接口未稳定, 详见 model/README.md "已知耦合问题".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    # 仅类型注解, 运行时不触发 quant_core.factor package init (避免 pandas 链路).
    # 用户 model.py 实际声明 matrix_dependencies 时再 from quant_core.factor.legacy import Dependency.
    from quant_core.factor.legacy import Dependency


@dataclass(frozen=True)
class ModelFactorDep:
    """model 对单个 factor (来自 factor pool) 的依赖声明."""

    factor_code: str
    factor_version: str = ""  # 空 = 取 standard 库最新; standard 入库时强制非空
    normalize: str = "zscore"  # zscore | rank | raw

    def __post_init__(self) -> None:
        if self.normalize not in ("zscore", "rank", "raw"):
            raise ValueError(
                f"ModelFactorDep {self.factor_code}: normalize 仅支持 "
                f"zscore/rank/raw, 收到 {self.normalize!r}"
            )


@dataclass(frozen=True)
class ModelMetadata:
    model_code: str
    model_name: str
    author: str
    version: str
    category: str
    market: str
    frequency: str
    description: str
    origin: str = "factor_combo"  # factor_combo | hybrid (含 raw matrix 直接消费)
    scorer_hint: str = "custom"   # 提示 scorer 类型: linear/tree/nn/combine/custom
    # D1 业务语义 (model 在 standard 入库时强制非空, 与 factor schema 1.1.0+ 同步)
    theme: str = ""
    sub_logic: str = ""
    variable_classes: tuple[str, ...] = ()
    factor_structure: str = ""


class BaseModel:
    """AQH model 单一声明范式 (类比 BaseFactor).

    model = 因子集 + 打分组合规则 (predict). 不在 model.py 内做训练.
    """

    model_code: str = ""
    model_name: str = ""
    author: str = ""
    version: str = ""
    category: str = ""
    market: str = ""
    frequency: str = ""  # daily | weekly | monthly
    description: str = ""
    origin: str = "factor_combo"
    scorer_hint: str = "custom"

    # D1 语义
    theme: str = ""
    sub_logic: str = ""
    variable_classes: tuple[str, ...] = ()
    factor_structure: str = ""

    # 因子依赖 (强制 — model 至少消费 1 个 factor)
    factor_dependencies: tuple[ModelFactorDep, ...] = ()
    # raw matrix 依赖 (可选, hybrid model 用; 复用 quant_core.factor.legacy.Dependency)
    matrix_dependencies: tuple[Dependency, ...] = ()

    # 训练超参 (子类覆盖; model-train skill 训完回写)
    hyperparameters: dict[str, Any] = {}

    @classmethod
    def metadata(cls) -> ModelMetadata:
        return ModelMetadata(
            model_code=cls.model_code,
            model_name=cls.model_name,
            author=cls.author,
            version=cls.version,
            category=cls.category,
            market=cls.market,
            frequency=cls.frequency,
            description=cls.description,
            origin=cls.origin,
            scorer_hint=cls.scorer_hint,
            theme=cls.theme,
            sub_logic=cls.sub_logic,
            variable_classes=tuple(cls.variable_classes),
            factor_structure=cls.factor_structure,
        )

    @classmethod
    def semantics_signature(cls) -> tuple[str, str, frozenset[str], str]:
        """与 BaseFactor.semantics_signature() 形态一致, 供 D6 model-evaluate 按主题取 peer."""
        return (
            cls.theme,
            cls.sub_logic,
            frozenset(cls.variable_classes),
            cls.factor_structure,
        )

    @classmethod
    def factor_codes(cls) -> tuple[str, ...]:
        return tuple(dep.factor_code for dep in cls.factor_dependencies)

    def predict(
        self,
        factors: dict[str, Any],
        data: dict[str, Any] | None = None,
    ) -> Any:
        """子类必实现.

        factors: {factor_code: pd.DataFrame T×N (已按 normalize 规则归一化)}
        data: {matrix_name: pd.DataFrame} (matrix_dependencies 提供, hybrid model 用)
        return: pd.DataFrame T×N score
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} 必须实现 predict(self, factors, data=None)"
        )
