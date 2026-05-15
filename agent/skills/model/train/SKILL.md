---
name: model-train
description: 训练 model 超参 (训练窗内 fit, 回写 hyperparameters). 触发词：/auto-model:train
argument-hint: [model_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit]
phase: 3
depends-on: ["construct"]
produces:
  - "model/research/{user}/{name}/rounds/r{N}/TRAIN_REPORT.md"
  - "model/research/{user}/{name}/rounds/r{N}/results/hyperparameters.json"
  - "model/research/{user}/{name}/exploration/model.py (回写 hyperparameters 类属性)"
next: /auto-model:evaluate
skip-allowed: false
---

# /auto-model:train — 训练 model 超参 (Phase 3, beta)

## 概述

按 SPEC §4 训练窗加载 source factors, 用 SPEC §3 scorer_hint 选定的 scorer 算法
fit 训练参数, 回写到 model.py `hyperparameters` 类属性, 供 predict 消费.

**P1**: 训练 deterministic 计算全部走 `quant_core.scorer` + `quant_core.search`,
agent 只编排 (选 scorer / 划分窗口 / 跑 SearchRunner), 不直接做拟合.

## §0 与 quant_core.{scorer,search,model} 对齐

| SPEC 字段 | 落点 | 用途 |
|---|---|---|
| §3 scorer_hint=linear | `quant_core.scorer.LinearScorer` | OLS / Ridge / Lasso 加权 |
| §3 scorer_hint=tree | `quant_core.scorer.TreeScorer` | LightGBM / XGBoost / RF |
| §3 scorer_hint=nn | `quant_core.scorer.NNScorer` | MLP / Transformer |
| §3 scorer_hint=combine | `quant_core.scorer.CombineScorer` | 多 scorer 融合 |
| §3 scorer_hint=custom | (model.py predict 内置, train 仅扫超参) | 不调 scorer |
| §3 超参搜索空间 | `quant_core.search.SearchSpace` (D4) + `GridSearch.iterate` | grid / (D6+ random/bayes) 笛卡尔枚举 |
| §4 训练窗 | `ModelRunner._materialize_factors(start, end)` (D6 接入) | 限定 train 段 factor_values |

## §1 流程 (5 步)

1. **加载 model_class + SPEC**: `load_model_class(...)` + Read `SPEC.md`
2. **划分训练窗 / 评估窗**: 按 SPEC §4 划分; 严格不交叉防前视
3. **加载 source factors (训练窗段)**: D5 占位; D6 接 `FactorRegistry.load(dep.factor_code).run(train_start, train_end)`
4. **跑 scorer fit + 超参搜索** (D5 占位, D6 接入):
   ```python
   from quant_core.scorer import LinearScorer  # 或 Tree/NN/Combine
   from quant_core.search import SearchSpace, GridSearch, SearchRunner
   space = SearchSpace.from_catalog(operators=[...])  # 或自定义 ParameterAxis
   def evaluator(point):
       scorer = LinearScorer(**point.params.get('LinearScorer', {}))
       scorer.fit(factors_train, returns_train)
       return scorer.score(factors_train, returns_train)  # 训练窗 IC
   results = SearchRunner(space=space, evaluator=evaluator).run()
   best = max(results, key=lambda r: r.value or -1e9)
   ```
5. **回写 hyperparameters**: 把 best.point.params + scorer fit 后的 weights 写入 model.py 类属性
   + 落 `rounds/r{N}/TRAIN_REPORT.md` (训练日志 + best 参数 + 训练窗 IC) +
   `rounds/r{N}/results/hyperparameters.json`

## §2 D5 状态

- 框架就位: SearchSpace (D4) + ModelRunner placeholder (D5) 已可冒烟
- **scorer 真实 fit 待 D6 接入** (依赖 pandas / 真实因子矩阵)
- 当前 train skill 可走通 "加载 / 校验 / 划分 / 占位 fit / 落 TRAIN_REPORT 骨架", 不输出真实参数

## §3 反模式

- ❌ 训练窗 ⊋ 评估窗 — 前视风险
- ❌ 在 model.py 内做训练 — 必须放本 skill, 训完回写 hyperparameters
- ❌ scorer 选择与 SPEC §3 scorer_hint 不一致 — SPEC 是合约文件
- ❌ 不落 TRAIN_REPORT — backward 飞轮 (experience skill) 无据可循

## §4 输出

- `rounds/r{N}/TRAIN_REPORT.md`
- `rounds/r{N}/results/hyperparameters.json`
- `exploration/model.py` (hyperparameters 类属性回写)

下一步 → `/auto-model:evaluate {model_name}`
