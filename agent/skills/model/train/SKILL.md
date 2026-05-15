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
| §3 超参搜索空间 | `quant_core.search.SearchSpace` + `GridSearch.iterate` | 笛卡尔枚举 (后续可扩 random / bayes) |
| §4 训练窗 | `ModelRunner._materialize_factors(start, end)` | 限定 train 段 factor_values |

## §1 流程

**执行入口**: `scripts/run_train.py` (CLI, 端到端跑完搜索 + 回写 + 报告):

```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/train/scripts/run_train.py \
    model/research/<user>/<name>/exploration/model.py \
    --train-start <SPEC §4 训练窗起> --train-end <训练窗止> \
    --universe UNIV.A_ALL \
    --search-space agent/skills/model/train/scripts/example_space.yaml \
    --output-dir model/research/<user>/<name>/rounds/r<N>/
```

退出码: 0 (成功, hyperparameters 已回写) / 2 (依赖缺失或训练窗内无 source factor) / 1 (其他失败).

脚本内部 5 步:

1. **加载 model_class + 校验**: `load_model_class` + `validate_model`
2. **加载 search space**: `--search-space xxx.yaml` (axes 含 `operator=factor_code, param=weight`) 或单点 (全默认 0.5)
3. **加载训练窗 source factors**: 调 `ModelRunner._materialize_factors` (走 `FactorRegistry` + `FactorRunner`)
4. **GridSearch 笛卡尔枚举超参点 + 评估**: 每个 SearchPoint 转 weights → 算 score → ic_score(score, returns, horizon=1) 取 ic_mean
5. **选 best + 回写 + 落报告**:
   - 把 best.weights 正则替换写入 model.py `hyperparameters['weights']`
   - 生成 `rounds/r{N}/TRAIN_REPORT.md` + `results/hyperparameters.json` + `results/search_log.json`

## §2 反模式

- ❌ 训练窗 ⊋ 评估窗 — 前视风险
- ❌ 在 model.py 内做训练 — 必须放本 skill, 训完回写 hyperparameters
- ❌ scorer 选择与 SPEC §3 scorer_hint 不一致 — SPEC 是合约文件
- ❌ 不落 TRAIN_REPORT — backward 飞轮 (experience skill) 无据可循

## §2 Rolling 滚动训练

单窗训练 (`run_train.py`) 的扩展版 — 把训练窗切成 N 个滑动子窗, 每窗一次 SearchRunner +
LinearScorer.fit, 输出 `rolling_weights = {window_end_date: weights}` 字典.

```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/train/scripts/run_rolling_train.py \
    model/research/<user>/<name>/exploration/model.py \
    --train-start 2018-01-01 --train-end 2024-12-31 \
    --window-months 36 --step-months 3 \
    --search-space agent/skills/model/train/scripts/example_space.yaml \
    --output-dir model/research/<user>/<name>/rounds/r{N}/
```

回写 (走 `quant_core.model.write_hyperparameters` AST 改写):
- `hyperparameters['rolling_weights'] = {window_end_date: weights_dict}` — 完整滚动序列
- `hyperparameters['weights']` = 最后一窗 coef (向后兼容 predict 默认行为)

产物:
- `rounds/r{N}/ROLLING_TRAIN_REPORT.md` — 每窗 best ic + weights 表
- `rounds/r{N}/results/rolling_search_log.json` — 完整搜索日志
- `rounds/r{N}/results/rolling_weights.json` — 单独的 rolling dict

predict 时可改 `model.predict` 内 weights 来源:
- 默认: `self.hyperparameters['weights']` (最新一窗)
- Walk-forward: `self.hyperparameters['rolling_weights'][lookup_window(t)]` — 按 t 找最近窗的 weights

退出码: 0 ≥1 窗有效 / 1 加载失败 / 2 依赖缺失 / 3 全部窗 IC NaN

## §3 输出

- `rounds/r{N}/TRAIN_REPORT.md`
- `rounds/r{N}/results/hyperparameters.json`
- `exploration/model.py` (hyperparameters 类属性回写)

下一步 → `/auto-model:evaluate {model_name}`
