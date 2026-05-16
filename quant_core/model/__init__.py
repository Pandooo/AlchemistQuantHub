"""quant_core.model — model 计算 + 编排核心 (beta).

P1: 唯一计算落点 (LLM 不直接做 model 训练 / 评估).
P5: research / standard 两层分离.

公开接口:
- BaseModel / ModelFactorDep / ModelMetadata: 单一声明范式 (类比 BaseFactor)
- ModelRunner: 端到端计算器 (4 stage: materialize → normalize → predict → evaluate)
- ModelResult: 输出 (scores + source_factor_values + IC + peer_delta_ic_top3)
- ModelRegistry / ModelEntry / load_model_class: research + standard 双层发现 + 加载
- validate_model / validate_model_warnings: 静态合规校验 (FAIL + WARN 级)
- DEFAULT_MODEL_TEMPLATE / render_default_template: model-construct skill 渲染 model.py 用

beta — 接口未稳定. 详见 quant_core/model/README.md, model/README.md.
"""

from quant_core.model.hyperparameters import read_hyperparameters, write_hyperparameters
from quant_core.model.legacy import BaseModel, ModelFactorDep, ModelMetadata
from quant_core.model.registry import ModelEntry, ModelRegistry, load_model_class
from quant_core.model.result import ModelResult
from quant_core.model.runner import ModelRunner
from quant_core.model.standard_register import (
    ModelStandardPipeline, emit_tags_yaml, resolve_source_versions,
)
from quant_core.model.templates import DEFAULT_MODEL_TEMPLATE, render_default_template
from quant_core.model.validators import validate_model, validate_model_warnings

__all__ = [
    # 声明范式
    "BaseModel",
    "ModelFactorDep",
    "ModelMetadata",
    # 计算器
    "ModelRunner",
    "ModelResult",
    # 注册器
    "ModelEntry",
    "ModelRegistry",
    "load_model_class",
    # 校验 + 模板
    "validate_model",
    "validate_model_warnings",
    "DEFAULT_MODEL_TEMPLATE",
    "render_default_template",
    # hyperparameters 改写工具 (AST)
    "read_hyperparameters",
    "write_hyperparameters",
    # standard 入库 pipeline (cache 第三层 + lineage + tags)
    "ModelStandardPipeline",
    "resolve_source_versions",
    "emit_tags_yaml",
]
