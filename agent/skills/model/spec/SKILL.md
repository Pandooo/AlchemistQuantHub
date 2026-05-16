---
name: model-spec
description: model 规约工具。将 model (因子组合层) 想法 / 研报转化为精确的 SPEC.md。触发词：/auto-model:spec、新 model、model 规约
argument-hint: [model_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 1
depends-on: []
produces: ["model/research/{user}/{name}/SPEC.md"]
next: /auto-model:construct
skip-allowed: false
---

# /auto-model:spec — model 规约 (Phase 1, beta)

> beta — 见 `model/README.md`. 任何 P0/P1 改动需额外询问用户.

## 概述

将 model (因子组合层) 想法 / 研报转化为精确的 SPEC.md. 苏格拉底式对话澄清:
- 因子集 (source_factors) — 必须是 `factor/standard/` 已有 factor_code, 不可凭空
- 组合算法 (linear / tree / nn / custom) — 与 `quant_core.scorer` 对齐
- 训练窗 + 评估窗
- 业务语义 4 字段 (model 入 standard 时强制非空)

## §-2 历史经验前视检索 (写 SPEC 前调)

在 SPEC §2.2 业务语义 (theme / sub_logic) 初步确定后, **强制**先扫一遍同主题已有 model
经验, 防重复造 / 借鉴历史教训:

```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/experience/scripts/retrieve_experience.py \
    --phase spec \
    --user {当前 model 作者} \
    --theme {momentum/value/...} \
    --sub-logic {trend/cross_factor_combo/...} \
    --keywords "{候选 source factor codes}, {scorer_hint}" \
    --max-results 5
```

处理:
- 命中 (n_hits > 0) → 阅读 top hits 的 title + tag, 把"成功经验 / 失败经验 / 警示" 同步到 SPEC §1 经济逻辑或 §3.2 反面声明
- 未命中 → 注明 "无历史经验" 即可, 继续写 SPEC

底座: `quant_core.experience.ExperienceRetriever(store=ExperienceStore(domain='model'))`
— 默认 cross_user=True, 跨 user 检索 `.data/experience/model/*/entries/`. 与 factor 域
experience skill 共用底座 (CitationLogger / 引用统计 / 6 维审计同步可用).

## §-1 模板 + 词表 + 校验工具

| 资产 | 位置 | 用途 |
|---|---|---|
| 5 模板 | `templates/{model_spec_header,factor_set_block,training_window_block,hybrid_matrix_block,multi_horizon_anchor}.md` | SPEC.md 各章节骨架 |
| 词表 | `references/semantics_vocab.md` | 业务语义 4 字段受控枚举 + 苏格拉底引导 |
| 评估协议 | `references/model_evaluation_protocol.md` | peer_delta_ic_top3 判定语义 (≤0 SUSPECT / ≥0.005 OK / ≥0.010 GOOD) + 训练-评估 IC 衰减阈值 |
| validate 脚本 | `scripts/validate_model_spec.py` | 结构合规校验 (必填章节 + 8 字段 + 业务语义 + 因子集 + 锚点) |

**用法**: 写完 SPEC.md 后强制跑校验:
```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/spec/scripts/validate_model_spec.py \
    model/research/<user>/<name>/SPEC.md [--strict-vocab]
```
退出码: 0 PASS / 1 FAIL (结构错) / 2 WARN (词表外, 不阻塞).

## §0 SPEC.md 与 quant_core.model 强对齐

| SPEC 字段 | quant_core.model 落点 | 校验 |
|---|---|---|
| §2.1 header **model_code / model_name / author / version / category / market / frequency / description** | `BaseModel` 8 个 class 字段 (`legacy.py`) | `validate_model` FAIL 级 |
| §2.2 业务语义 (theme / sub_logic / variable_classes / factor_structure) | `BaseModel.{theme/sub_logic/variable_classes/factor_structure}` | **`validate_model` FAIL** (model 域独有 hard gate; factor 域不要求) |
| §3 因子集 (source_factors 列表 + normalize 规则) | `BaseModel.factor_dependencies` (`tuple[ModelFactorDep]`) | `validate_model` 至少 1 个 |
| §3 组合算法 (scorer_hint) | `BaseModel.scorer_hint` (linear/tree/nn/combine/custom) | 元数据, train skill 选 scorer |
| §4 训练窗 + 评估窗 | `ModelRunner.run(start, end, horizons)` 参数 | train skill / evaluate skill 消费 |
| §4.3 中间锚点 (peer_delta_ic_top3 期望) | `ModelResult.peer_delta_ic_top3` | **align skill 比对 (FAIL 级)** |
| §5 raw matrix 依赖 (hybrid model 用) | `BaseModel.matrix_dependencies` (`tuple[Dependency]`) | 复用 `quant_core.factor.legacy.Dependency` |
| §6 前视清单 | predict() 内部 + 训练窗严格 < 评估窗 | train skill 校验时间窗不交叉 |

**铁律**: SPEC 写完 → `validate_model(load_model_class(...))` FAIL/WARN 全过 → 才能进 construct.

## §1 SPEC.md 必填章节

```
§0 来源 (研报 PDF / agent 自建 / 复现某 model 升级)
§1 经济逻辑 (为什么这个因子组合能跑赢单因子)
§2.1 header (8 metadata 字段)
§2.2 业务语义 (theme / sub_logic / variable_classes / factor_structure) — 强制
§3 因子集 (source_factors 表 + normalize + scorer_hint)
§4 训练 / 评估窗 (start / end / horizons / 划分规则)
§4.3 锚点期望 (peer_delta_ic_top3[h] 至少 > 0; IR / IC mean 期望)
§5 raw matrix 依赖 (可选, hybrid model)
§6 前视清单 (训练窗 vs 评估窗时间不交叉; factor 内部已防前视; 跨 factor normalize 不引入未来信息)
```

## §2 苏格拉底引导 (核心问题)

1. **因子选择**: "为什么选这 N 个 factor? 它们之间相关性如何? 你预期组合后增量来自哪个维度?"
2. **算法选择**: "用 linear (可解释) / tree (非线性截面) / nn (大规模数据) / custom (业务规则)?"
3. **训练窗**: "训练窗多长? 滚动训练还是固定窗? 重训频率?"
4. **业务语义**: "这个 model 的 theme / sub_logic / variable_classes / factor_structure 分别是?"
   (枚举值见 `agent/skills/factor/spec/references/semantics_vocab.md`)
5. **peer 期望**: "你期望相对 source factors top-3 的 peer_delta_ic_top3[1] / [5] / [21] 各多少? (低于此值则 align FAIL)"

## §3 反模式

- ❌ source_factors 列入 `factor/research/` 未入库 factor — model 只能依赖 standard factor
- ❌ scorer_hint 写 "custom" 但不在 §3 给出公式 — 必须明确组合规则
- ❌ 训练窗 / 评估窗时间交叉 — 前视风险
- ❌ peer_delta_ic_top3 期望不写 — align skill 无锚点可验, hard gate 失效
- ❌ 业务语义任一字段空 — **FAIL 阻塞** (model 域独有强制, 用于约束 model 探索过程; factor 域无此要求)

## §4 输出

`model/research/{user}/{model_name}/SPEC.md` (与 factor/strategy 同位置)

下一步 → `/auto-model:construct {model_name}`
