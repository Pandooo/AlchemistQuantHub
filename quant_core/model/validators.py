"""validate_model — model.py 静态合规校验 (类比 validate_factor).

校验返回 (is_valid: bool, errors: list[str]).

FAIL 级 (M2 D5 起步, 阻塞 standard 入库):
- 8 个 metadata 字段非空 (model_code/model_name/author/version/category/market/frequency/description)
- factor_dependencies 至少 1 个 (model 必须依赖至少 1 个 factor)
- predict 已重载 (非 BaseModel.predict 默认实现)

WARN 级 (M2 D5 不阻塞, schema 1.1.0+ 升 FAIL):
- D1 语义 4 字段 (theme/sub_logic/variable_classes/factor_structure) 全空
- hyperparameters 为空 dict (允许, 但提醒训练 skill 应回写)
"""

from __future__ import annotations

from quant_core.model.legacy import BaseModel

REQUIRED_METADATA_FIELDS = (
    "model_code",
    "model_name",
    "author",
    "version",
    "category",
    "market",
    "frequency",
    "description",
)


def validate_model(model_class: type[BaseModel]) -> tuple[bool, list[str]]:
    errors: list[str] = []
    cls_name = model_class.__name__

    for field in REQUIRED_METADATA_FIELDS:
        if not getattr(model_class, field, ""):
            errors.append(f"{cls_name}.{field} 必填")

    if not model_class.factor_dependencies:
        errors.append(
            f"{cls_name}.factor_dependencies 至少声明 1 个 ModelFactorDep "
            f"(model 是因子组合层, 必须依赖 factor)"
        )

    if model_class.predict is BaseModel.predict:
        errors.append(f"{cls_name}.predict 必须重载 (BaseModel.predict 是抽象签名)")

    if not isinstance(model_class.factor_dependencies, tuple):
        errors.append(
            f"{cls_name}.factor_dependencies 必须是 tuple, "
            f"收到 {type(model_class.factor_dependencies).__name__}"
        )

    return (not errors), errors


def validate_model_warnings(model_class: type[BaseModel]) -> list[str]:
    """WARN 级 — 不阻塞, 仅提示."""
    warnings: list[str] = []
    cls_name = model_class.__name__
    sig = (
        model_class.theme,
        model_class.sub_logic,
        tuple(model_class.variable_classes),
        model_class.factor_structure,
    )
    if not any(sig):
        warnings.append(
            f"{cls_name}: D1 语义 4 字段全空 (theme/sub_logic/variable_classes/"
            f"factor_structure), schema 1.1.0+ 升级时将转 FAIL — 建议入 standard 前补齐"
        )
    if not model_class.hyperparameters:
        warnings.append(
            f"{cls_name}: hyperparameters 为空 dict — 若 model-train 已跑过, "
            f"建议把训练参数回写至 hyperparameters 类属性, 保证 predict 可复算"
        )
    return warnings
