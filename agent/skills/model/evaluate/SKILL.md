---
name: model-evaluate
description: 评估 model 在评估窗的 IC + 相对 source factors 的 peer 增量. 触发词：/auto-model:evaluate
argument-hint: [model_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit]
phase: 4
depends-on: ["train"]
produces:
  - "model/research/{user}/{name}/rounds/r{N}/EVAL_REPORT.md"
  - "model/research/{user}/{name}/rounds/r{N}/results/eval_metrics.json"
next: /auto-model:align
skip-allowed: false
---

# /auto-model:evaluate — model 评估 (Phase 4, beta)

## 概述

跑 `ModelRunner.run(eval_start, eval_end, horizons)` → 算 IC + **peer_delta_ic_top3**
(model 的核心评估维度). 落 `EVAL_REPORT.md` 供 align skill 比对 SPEC §4.3 锚点.

## §0 与 quant_core.{model, scorer} 对齐

| 评估指标 | 计算 | 来源 |
|---|---|---|
| `ic[h]` | `quant_core.scorer.ic_score(model.scores, returns_h)` (D6 接入) | scorer.ic_scorer |
| `ir[h]` / `annualized_icir[h]` | `quant_core.scorer.ir_score(ic_series_h)` | scorer.ir_scorer |
| `peer_delta_ic_top3[h]` | model.ic[h].ic_mean − mean(top3 source factor.ic[h].ic_mean) | **本 skill 自定义** (D6 接入) |
| `coverage_series` | model.scores.notna().mean(axis=1) | ModelRunner._evaluate (D6) |

**peer_delta_ic_top3 算法** (model 入 standard 的硬指标):
```
1. for dep in model.factor_dependencies:
       fc = FactorRegistry().load(dep.factor_code)
       result = FactorRunner(fc).run(eval_start, eval_end)
       ic_source[dep.factor_code] = ic_score(result.factor_values, returns_h)['ic_mean']
2. baseline_ic[h] = mean(top3 ic_source[*][h])
3. peer_delta_ic_top3[h] = ic_model[h] - baseline_ic[h]
4. peer_delta_ic_top3[h] > 0 → model 提供增量 (align FAIL gate: ≥ SPEC §4.3 锚点)
```

## §1 流程 (4 步)

1. **加载 model_class + SPEC + train 产物 (hyperparameters)**: `load_model_class` + Read SPEC + Read hyperparameters.json
2. **跑 ModelRunner.run(eval_start, eval_end, horizons)** → ModelResult
3. **算 peer_delta_ic_top3** (D6 接入; D5 placeholder 返回 NaN)
4. **落 EVAL_REPORT.md + eval_metrics.json**:
   ```
   EVAL_REPORT.md
   ├── ic_mean / ic_std / ir / annualized_icir per horizon
   ├── peer_delta_ic_top3 per horizon (含每个 source factor 的 baseline IC 拆解)
   ├── coverage 序列 (mean / min / std)
   ├── shape (T × N)
   └── 与 SPEC §4.3 锚点对比 (差距百分比, 用于 align skill)
   ```

## §2 D5 状态

- ModelRunner.run() 4 stage 骨架就位; predict stage 完整 (走 model.predict)
- materialize / normalize / evaluate stage 当前 placeholder, 待 D6 接入
- D5 evaluate skill 可走通 "加载 / 跑 placeholder runner / 落 EVAL_REPORT 骨架 (NaN)", D6 起出真实数值

## §3 反模式

- ❌ 评估窗与训练窗交叉 — 前视风险, train skill 应已防住, evaluate 再校验一次
- ❌ peer_delta_ic_top3 不算 — model 入 standard 的核心指标缺失
- ❌ horizons 与 SPEC §4 不一致 — 锚点对账失效
- ❌ EVAL_REPORT 不落原始 ic_source 拆解 — peer_delta 不可复算, align 不能审计

## §4 输出

- `rounds/r{N}/EVAL_REPORT.md`
- `rounds/r{N}/results/eval_metrics.json`

下一步 → `/auto-model:align {model_name}`
