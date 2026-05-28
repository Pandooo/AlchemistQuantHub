"""quant_core.factor — Factor 注册 + 计算 + 持久化脚手架 (BaseFactor 单一路径)

公开接口:
- 因子定义: BaseFactor (类属性元信息 + Dependency + Mask + FieldMeta + calc(data, *, data_meta=None))
- 执行: execute_factor (底层求值, 逐日回放; 自动在 calc 前注入 Mask), FactorRunner / FactorScoreResult (score 计算器)
- 因子类发现: FactorClassRegistry, FactorRegistry(兼容别名), FactorEntry, load_factor_class, load_factor_classes (多因子), load_factor_module
- 校验 + 模板: validate_factor, DEFAULT_TEMPLATE, render_default_template, MULTI_FACTOR_*
"""

from quant_core.factor.execute import execute_factor
from quant_core.factor.base import (
    BaseFactor,
    Dependency,
    FieldMeta,
    Mask,
    MODEL_UNIVERSE_FIELD,
    NEUTRALIZE_INDUSTRY_DEMEAN,
    NEUTRALIZE_SIZE_OLS,
    PostProcess,
    STANDARDIZE_RANK,
    STANDARDIZE_TS_RANK,
    WINSORIZE_3SIGMA,
)
from quant_core.factor.factor_class_registry import (
    FactorEntry,
    FactorClassRegistry,
    FactorRegistry,
    load_factor_class,
    load_factor_classes,
    load_factor_module,
)
from quant_core.factor.leakage_audit import (
    LeakageAuditReport,
    LeakageFinding,
    audit_factor_artifacts,
    audit_factor_timing,
)
from quant_core.factor.low_frequency_backtest import (
    LowFrequencyBacktestResult,
    benchmark_returns_from_valid_scores,
    compute_low_frequency_backtest,
)
from quant_core.factor.backtest import (
    FactorBacktestResult,
    StaggeredBacktestResult,
    analyze_factor_scores,
    build_staggered_backtest,
    coverage_frame,
    coverage_series_from_scores,
    rank_ic_series,
)
from quant_core.factor.runner import (
    FactorResult,
    FactorRunner,
    FactorScoreResult,
    FactorUniverseContext,
    infer_standard_factor_universe,
    load_target_universe_frame,
    universe_matrix_name,
)
from quant_core.factor.templates import (
    DEFAULT_TEMPLATE,
    MULTI_FACTOR_CLASS_TEMPLATE,
    MULTI_FACTOR_HEADER,
    render_default_template,
    render_multi_factor_template,
)
from quant_core.factor.ast_extractor import extract_single_factor_class
from quant_core.factor.meta_sync import (
    META_KEYS,
    RelocationPlan,
    check_factor_code_available,
    detect_relocation,
    execute_relocation,
    extract_meta,
    plan_relocation,
    rewrite_class_attrs,
    sync_meta,
)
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
    "Mask",
    "MODEL_UNIVERSE_FIELD",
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
    "FactorScoreResult",
    # 标准低频评估 / 前视审计
    "FactorBacktestResult",
    "analyze_factor_scores",
    "coverage_series_from_scores",
    "LowFrequencyBacktestResult",
    "benchmark_returns_from_valid_scores",
    "compute_low_frequency_backtest",
    "StaggeredBacktestResult",
    "build_staggered_backtest",
    "coverage_frame",
    "rank_ic_series",
    "FactorUniverseContext",
    "infer_standard_factor_universe",
    "load_target_universe_frame",
    "universe_matrix_name",
    "LeakageFinding",
    "LeakageAuditReport",
    "audit_factor_timing",
    "audit_factor_artifacts",
    # 注册器
    "FactorClassRegistry",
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
    # 标准化注册
    "normalize_standard_dependency_spec",
    "register_factor_to_pipeline",
    "rebuild_pipeline_registry",
    # AST 拆散
    "extract_single_factor_class",
    # 元数据同步 (Web/CLI 共用)
    "META_KEYS",
    "RelocationPlan",
    "check_factor_code_available",
    "detect_relocation",
    "execute_relocation",
    "extract_meta",
    "plan_relocation",
    "rewrite_class_attrs",
    "sync_meta",
]
