"""quant_core.factor — Factor 注册 + 计算 + 持久化脚手架 (BaseFactor 单一路径)

公开接口:
- 因子定义: BaseFactor (类属性元信息 + Dependency + Mask + FieldMeta + calc(data, *, data_meta=None) + optional handle_artifacts)
- function 形态: factor_def 装饰器 (纯函数 → 动态生成 BaseFactor 子类, 单一执行路径)
- 执行: execute_factor (底层求值, 逐日回放; 自动在 calc 前注入 Mask), FactorRunner / FactorScoreResult (score 计算器)
- 因子类发现: FactorClassRegistry, FactorEntry, load_factor_class, load_factor_classes (多因子), load_factor_module
- 校验 + 模板: validate_factor, DEFAULT_TEMPLATE, render_default_template, MULTI_FACTOR_*
"""

from quant_core.factor.execute import execute_factor
from quant_core.factor.base import (
    BaseFactor,
    Dependency,
    FactorArtifactRequest,
    FactorArtifactResponse,
    FieldMeta,
    MAD_WINSORIZE_3SIGMA,
    Mask,
    MODEL_UNIVERSE_FIELD,
    NEUTRALIZE_INDUSTRY_DEMEAN,
    NEUTRALIZE_INDUSTRY_GROUP_ZSCORE,
    NEUTRALIZE_SIZE_OLS,
    PostProcess,
    STANDARDIZE_RANK,
    STANDARDIZE_TS_RANK,
    STANDARDIZE_ZSCORE,
    WINSORIZE_3SIGMA,
    parse_factor_artifact_commands,
)
from quant_core.factor.factor_class_registry import (
    FactorEntry,
    FactorClassRegistry,
    load_factor_class,
    load_factor_classes,
    load_factor_module,
)
from quant_core.factor.functional import factor_def
from quant_core.factor.leakage_audit import (
    LeakageAuditReport,
    LeakageFinding,
    audit_factor_artifacts,
    audit_factor_timing,
)
from quant_core.factor.backtest import (
    DEFAULT_BENCHMARK_NAME,
    DEFAULT_RQ_ADJ_FACTOR_FIELD,
    DEFAULT_RQ_CLOSE_FIELD,
    DEFAULT_RQ_SIZE_FIELD,
    DEFAULT_LONG_METHODS,
    DEFAULT_LABEL_WINDOWS,
    FactorBacktestResult,
    FactorScoreBacktestOutput,
    FactorScoreBacktestParams,
    INDUSTRY_SCHEME_FIELD_ALIASES,
    SCORE_BACKTEST_OUTPUT_ITEMS,
    StaggeredBacktestResult,
    analyze_factor_scores,
    build_staggered_backtest,
    compute_forward_returns,
    compute_single_period_return,
    coverage_frame,
    coverage_series_from_scores,
    rank_ic_series,
    normalize_score_backtest_output_items,
    run_score_backtest,
    score_backtest_outputs_require_price,
    score_backtest_standard_output_files,
)
from quant_core.factor.charts import render_score_backtest_charts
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
    FUNCTION_FACTOR_TEMPLATE,
    MULTI_FACTOR_CLASS_TEMPLATE,
    MULTI_FACTOR_HEADER,
    render_default_template,
    render_function_factor_template,
    render_multi_factor_template,
)
from quant_core.factor.ast_extractor import extract_single_factor_class
from quant_core.factor.dep_scan import (
    ResearchDepScan,
    expand_brace_names,
    scan_research_deps,
    scan_research_deps_detailed,
)
from quant_core.factor.meta_sync import (
    META_KEYS,
    RelocationPlan,
    check_factor_code_available,
    detect_relocation,
    execute_relocation,
    extract_meta,
    plan_relocation,
    rewrite_class_attrs,
    rewrite_factor_def_kwargs,
    rewrite_meta_attrs,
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
    "factor_def",
    "FactorArtifactRequest",
    "FactorArtifactResponse",
    "FieldMeta",
    "MAD_WINSORIZE_3SIGMA",
    "Mask",
    "MODEL_UNIVERSE_FIELD",
    "PostProcess",
    "WINSORIZE_3SIGMA",
    "NEUTRALIZE_INDUSTRY_DEMEAN",
    "NEUTRALIZE_INDUSTRY_GROUP_ZSCORE",
    "NEUTRALIZE_SIZE_OLS",
    "STANDARDIZE_ZSCORE",
    "STANDARDIZE_RANK",
    "STANDARDIZE_TS_RANK",
    "parse_factor_artifact_commands",
    # 求值 / 计算器
    "execute_factor",
    "FactorRunner",
    "FactorResult",
    "FactorScoreResult",
    # 标准低频评估 / 前视审计
    "FactorBacktestResult",
    "FactorScoreBacktestOutput",
    "FactorScoreBacktestParams",
    "DEFAULT_BENCHMARK_NAME",
    "DEFAULT_RQ_CLOSE_FIELD",
    "DEFAULT_RQ_ADJ_FACTOR_FIELD",
    "DEFAULT_RQ_SIZE_FIELD",
    "DEFAULT_LONG_METHODS",
    "DEFAULT_LABEL_WINDOWS",
    "SCORE_BACKTEST_OUTPUT_ITEMS",
    "INDUSTRY_SCHEME_FIELD_ALIASES",
    "analyze_factor_scores",
    "run_score_backtest",
    "normalize_score_backtest_output_items",
    "score_backtest_outputs_require_price",
    "score_backtest_standard_output_files",
    "render_score_backtest_charts",
    "coverage_series_from_scores",
    "compute_forward_returns",
    "compute_single_period_return",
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
    "FactorEntry",
    "load_factor_class",
    "load_factor_classes",
    "load_factor_module",
    # 合规 + 模板
    "validate_factor",
    "DEFAULT_TEMPLATE",
    "FUNCTION_FACTOR_TEMPLATE",
    "render_default_template",
    "render_function_factor_template",
    "MULTI_FACTOR_HEADER",
    "MULTI_FACTOR_CLASS_TEMPLATE",
    "render_multi_factor_template",
    # 标准化注册
    "normalize_standard_dependency_spec",
    "register_factor_to_pipeline",
    "rebuild_pipeline_registry",
    # AST 拆散
    "extract_single_factor_class",
    # research 依赖发现 (compute 云打包 + handoff 研究交付共用)
    "ResearchDepScan",
    "expand_brace_names",
    "scan_research_deps",
    "scan_research_deps_detailed",
    # 元数据同步 (Web/CLI 共用)
    "META_KEYS",
    "RelocationPlan",
    "check_factor_code_available",
    "detect_relocation",
    "execute_relocation",
    "extract_meta",
    "plan_relocation",
    "rewrite_class_attrs",
    "rewrite_factor_def_kwargs",
    "rewrite_meta_attrs",
    "sync_meta",
]
