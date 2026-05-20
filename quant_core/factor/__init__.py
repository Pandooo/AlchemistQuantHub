"""quant_core.factor — Factor 注册 + 计算 + 回放 + 持久化脚手架 (BaseFactor 单一路径)

公开接口:
- 因子定义: BaseFactor (类属性元信息 + Dependency + FieldMeta + calc(data, *, data_meta=None))
- 执行: execute_factor (底层求值, 逐日回放), FactorRunner / FactorResult (标准计算器)
- 注册: FactorRegistry, FactorEntry, load_factor_class, load_factor_classes (多因子), load_factor_module
- 校验 + 模板: validate_factor, DEFAULT_TEMPLATE, render_default_template, MULTI_FACTOR_*
- 回放/缓存: ReplayCache (parquet, .data/cache/_replay/)
"""

from quant_core.factor.cache import (
    ReplayCache,
    ReplayCacheEntry,
)
from quant_core.factor.execute import execute_factor
from quant_core.factor.legacy import (
    BaseFactor,
    Dependency,
    FieldMeta,
    NEUTRALIZE_INDUSTRY_DEMEAN,
    NEUTRALIZE_SIZE_OLS,
    PostProcess,
    STANDARDIZE_RANK,
    STANDARDIZE_TS_RANK,
    WINSORIZE_3SIGMA,
)
from quant_core.factor.registry import (
    FactorEntry,
    FactorRegistry,
    load_factor_class,
    load_factor_classes,
    load_factor_module,
)
from quant_core.factor.runner import FactorResult, FactorRunner
from quant_core.factor.templates import (
    DEFAULT_TEMPLATE,
    MULTI_FACTOR_CLASS_TEMPLATE,
    MULTI_FACTOR_HEADER,
    render_default_template,
    render_multi_factor_template,
)
from quant_core.factor.ast_extractor import extract_single_factor_class
from quant_core.factor.standard_register import (
    normalize_standard_dependency_spec,
    rebuild_pipeline_registry,
    register_factor_to_pipeline,
)
from quant_core.factor.validators import validate_factor

__all__ = [
    # 因子定义
    "BaseFactor",
    "Dependency",
    "FieldMeta",
    "PostProcess",
    "WINSORIZE_3SIGMA",
    "NEUTRALIZE_INDUSTRY_DEMEAN",
    "NEUTRALIZE_SIZE_OLS",
    "STANDARDIZE_RANK",
    "STANDARDIZE_TS_RANK",
    # 求值 / 计算器
    "execute_factor",
    "FactorRunner",
    "FactorResult",
    # 注册器
    "FactorRegistry",
    "FactorEntry",
    "load_factor_class",
    "load_factor_classes",
    "load_factor_module",
    # 合规 + 模板
    "validate_factor",
    "DEFAULT_TEMPLATE",
    "render_default_template",
    "MULTI_FACTOR_HEADER",
    "MULTI_FACTOR_CLASS_TEMPLATE",
    "render_multi_factor_template",
    # cache
    "ReplayCache",
    "ReplayCacheEntry",
    # 标准化注册
    "normalize_standard_dependency_spec",
    "register_factor_to_pipeline",
    "rebuild_pipeline_registry",
    # AST 拆散
    "extract_single_factor_class",
]
