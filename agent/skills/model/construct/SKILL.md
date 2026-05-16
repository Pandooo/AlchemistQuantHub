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
| §2.2 业务语义 | `theme / sub_logic / factor_structure` (variable_classes 由 agent 读 SPEC §2.2 转 tuple) | 类属性 |
| §3 因子集 | (template 内 `factor_dependencies = (...)` 块 — 必须 agent 据 SPEC §3 改写) | tuple[ModelFactorDep] |
| §3 scorer_hint | `scorer_hint` | 类属性 |
| §3 组合规则 (custom) | (predict 函数体 — agent 据 SPEC §3 公式改写) | predict() 实现 |

## §0.5 经验辅助 (CP 失败时调)

CP0/CP1/CP2 失败 (尤其 CP2 predict 5-bar smoke) 时, 优先扫同主题 model 的失败经验:

```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/experience/scripts/retrieve_experience.py \
    --phase construct \
    --user {当前 model 作者} \
    --theme {SPEC §2.2 theme} \
    --keywords "{当前 CP 失败关键词}, predict_error / shape_mismatch / ..." \
    --max-results 3
```

命中 → 应用历史教训; 未命中 → AskUser 决策.

## §1 流程 (2 步, 走 CLI)

**Step 1 — 渲染 model.py** (`scripts/scaffold_model.py`):

```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/construct/scripts/scaffold_model.py \
    model/research/{user}/{name}/SPEC.md \
    [--output model/research/{user}/{name}/exploration/model.py] \
    [--force]
```

脚本行为:
- 从 SPEC §2.1 / §2.2 / §3 提取字段 (BaseModel 8 + 业务语义 4 + factor_dependencies)
- 调 `quant_core.model.render_default_template` 渲染骨架
- 注入 factor_dependencies / variable_classes / hyperparameters['weights'] 初值 (SPEC §3 权重)
- 落地后立即调 `validate_model` 校验 — 不通过 exit 2

退出码: 0 PASS / 1 SPEC 不存在 / 2 校验失败 / 3 model.py 已存在 (用 --force 覆盖)

**Step 2 — CheckPoint 协议** (`scripts/run_checkpoints.py`):

```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/construct/scripts/run_checkpoints.py \
    model/research/{user}/{name}/exploration/model.py \
    --round-dir model/research/{user}/{name}/rounds/r1/
```

CP0 / CP1 / CP2 三段冒烟 (类比 factor construct), 全过才能进 train 阶段:

| CP | 内容 | PASS 条件 | FAIL 处置 |
|---|---|---|---|
| **CP0** | `validate_model` AST | 8 metadata + 业务语义 4 + factor_dependencies ≥ 1 + predict 重载 | 报告 + AskUser |
| **CP1** | `FactorRegistry.discover().get()` 解析每个 dep | 全部 factor_code 在 research / standard 任一中命中 | 列未命中 code, 询问是否换 code 或入 standard |
| **CP2** | predict 5-bar smoke | stub factor_values (5×10 随机) 喂 model.predict, 返非空 + std ≠ 0 | 报告 + AskUser |

退出码: 0 全 PASS / 1 CP0 / 2 CP1 / 3 CP2 / 4 加载失败.

**沙箱兜底**: 缺 pandas/scipy 时 `--skip-cp1 --skip-cp2`, 仅 CP0 跑.

## §2 反模式

- ❌ 不读 SPEC 直接渲染 — 必须 SPEC 字段 → kwargs 一一对齐
- ❌ predict 留默认等权 — SPEC §3 若指定其他规则必须实现 (linear 加权 / tree 调用 scorer / custom 业务公式)
- ❌ 跳过 validate_model — FAIL 级未通过不允许进 train

## §3 输出

`model/research/{user}/{name}/exploration/model.py` (BaseModel 子类, 含 predict 完整实现)

下一步 → `/auto-model:train {model_name}`
