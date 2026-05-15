---
name: model-construct
description: 据 SPEC.md 渲染 model.py (BaseModel 子类). 触发词：/auto-model:construct
argument-hint: [model_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit]
phase: 2
depends-on: ["spec"]
produces: ["model/research/{user}/{name}/exploration/model.py"]
next: /auto-model:train
skip-allowed: false
---

# /auto-model:construct — 渲染 model.py (Phase 2, beta)

## 概述

读 `SPEC.md` → 调 `quant_core.model.render_default_template(**kwargs)` 渲染 `model.py` →
跑 `validate_model` FAIL/WARN 级校验 → 全过则落地, 否则报错回 spec skill 修.

## §0 与 quant_core.model 对齐

| SPEC 字段 | render_default_template kwarg | model.py 输出 |
|---|---|---|
| §2.1 header 8 字段 | `model_code / model_name / author / version / category / market / frequency / description` | 类属性 |
| §2.2 D1 语义 | `theme / sub_logic / factor_structure` (variable_classes 由 agent 读 SPEC §2.2 转 tuple) | 类属性 |
| §3 因子集 | (template 内 `factor_dependencies = (...)` 块 — 必须 agent 据 SPEC §3 改写) | tuple[ModelFactorDep] |
| §3 scorer_hint | `scorer_hint` | 类属性 |
| §3 组合规则 (custom) | (predict 函数体 — agent 据 SPEC §3 公式改写) | predict() 实现 |

## §1 流程 (4 步)

1. **加载 SPEC**: Read `model/research/{user}/{name}/SPEC.md`
2. **调模板**:
   ```python
   from quant_core.model import render_default_template
   code = render_default_template(
       class_name="MyModel",
       model_code="...", ...
   )
   ```
3. **据 SPEC §3 替换 factor_dependencies + predict 实现** (template 渲染只给等权骨架)
4. **校验**:
   ```python
   from quant_core.model import load_model_class, validate_model, validate_model_warnings
   cls = load_model_class("model/research/{user}/{name}/exploration/model.py")
   ok, errs = validate_model(cls)
   warns = validate_model_warnings(cls)
   assert ok, errs   # FAIL 级阻塞
   if warns: print("WARN:", warns)
   ```

## §2 反模式

- ❌ 不读 SPEC 直接渲染 — 必须 SPEC 字段 → kwargs 一一对齐
- ❌ predict 留默认等权 — SPEC §3 若指定其他规则必须实现 (linear 加权 / tree 调用 scorer / custom 业务公式)
- ❌ 跳过 validate_model — FAIL 级未通过不允许进 train

## §3 输出

`model/research/{user}/{name}/exploration/model.py` (BaseModel 子类, 含 predict 完整实现)

下一步 → `/auto-model:train {model_name}`
