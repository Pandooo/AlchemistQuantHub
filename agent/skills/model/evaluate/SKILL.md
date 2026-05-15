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
| `ic[h]` | `quant_core.scorer.ic_score(model.scores, returns_h)` | scorer.ic_scorer |
| `ir[h]` / `annualized_icir[h]` | `quant_core.scorer.ir_score(ic_series_h)` | scorer.ir_scorer |
| `peer_delta_ic_top3[h]` | model.ic[h].ic_mean − mean(top3 source factor.ic[h].ic_mean) | **本 skill 自定义** |
| `coverage_series` | model.scores.notna().mean(axis=1) | ModelRunner._evaluate |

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

**执行入口**: `scripts/run_evaluate.py` (CLI, 端到端跑完 4 步 + 生成报告):

```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/evaluate/scripts/run_evaluate.py \
    model/research/<user>/<name>/exploration/model.py \
    --start <eval_start> --end <eval_end> \
    --horizons 1,5,21 --universe UNIV.A_ALL \
    --output-dir model/research/<user>/<name>/rounds/r<N>/
```

退出码: 0 (evaluator=ic_score 成功) / 2 (依赖缺失或 returns 加载失败, 报告仍生成) / 1 (加载或校验失败).

退出码:
- 0 评估成功 + sanity 全 OK
- 1 加载 / 校验 失败
- 2 evaluator='unavailable' (依赖缺失) **或** sanity SUSPECT (非 severe)
- 3 sanity severe — peer_delta_ic_top3 ≤ 0 或 ≥3 SUSPECT (align 必 FAIL)

脚本内部 5 步:

1. **加载 model_class + 校验**: `load_model_class` + `validate_model`
2. **跑 ModelRunner.run(eval_start, eval_end, horizons)** → ModelResult
3. **算 peer_delta_ic_top3** (`ic_model[h].ic_mean − mean(top3 ic_source[*][h].ic_mean)`)
4. **落 EVAL_REPORT.md + eval_metrics.json**:
   ```
   EVAL_REPORT.md
   ├── ic_mean / ic_std / ir / annualized_icir per horizon
   ├── peer_delta_ic_top3 per horizon (含每个 source factor 的 baseline IC 拆解)
   ├── coverage 序列 (mean / min / std)
   ├── shape (T × N)
   └── 与 SPEC §4.3 锚点对比 (差距百分比, 用于 align skill)
   ```

5. **自动跑 sanity_check_model.py** — 业务嗅探, 4 函数:
   - `check_peer_delta_threshold`: peer_delta_ic_top3 ≤ 0 → **SUSPECT** (与 `references/model_evaluation_protocol.md` §2 同步阈值)
   - `check_train_eval_degradation`: (ic_train − ic_eval)/|ic_train| > 0.5 → **SUSPECT** 过拟合
   - `check_ic_temporal_stability`: IC 时序 rolling-std 突增 (待 run_evaluate dump ic_series 后启用)
   - `check_score_concentration`: 分数集中度 top1 > 10% → **SUSPECT** (待 dump scores 后启用)
   - 结果落 `results/sanity_report.json` + 注入 `EVAL_REPORT.md` `## Sanity Check` 段
   - severe 触发 (peer_delta ≤ 0 或 ≥3 SUSPECT) → evaluate 退出码 3, **align 必 FAIL**

## §1c 图表 (自动跑, matplotlib 缺则 SKIP)

run_evaluate.py 在 sanity_check 之后自动调 `scripts/charts.py`, 生成 4 张图到
`rounds/r{N}/results/charts/`:

| # | 图 | 来源 |
|---|---|---|
| 1 | `multi_horizon_peer_delta_bar.png` | eval_metrics.peer_delta_ic_top3 各 horizon, 正绿负红 + 0 基线 |
| 2 | `ic_horizon_bar.png` | eval_metrics.ic_mean 跨 horizon 柱状 |
| 3 | `source_factors_ic_comparison.png` | model.ic vs top source factors ic 并排 (需 eval_metrics 含 source_factor_ic, 待扩展 dump) |
| 4 | `nav_curve.png` | Phase B nav 曲线 + 回撤区 (仅 phase_b_nav.csv 存在时) |

依赖 matplotlib + (图 4) pandas. 缺失全 SKIP, 不阻塞 evaluate.

独立调用:
```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/evaluate/scripts/charts.py \
    --eval-metrics rounds/r{N}/results/eval_metrics.json \
    [--phase-b-nav rounds/r{N}/results/phase_b_nav.csv] \
    --output-dir rounds/r{N}/results/charts/
```

## §1b Phase B — model.score → 策略回测 (可选)

evaluate 主线产出 IC + peer_delta_ic_top3 后, **Phase B** 验证 model.score 在实战
top_k 选股下的表现 (类比 factor backtest 的 Phase B).

```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/evaluate/scripts/run_phase_b.py \
    model/research/<user>/<name>/exploration/model.py \
    --start 2023-01-01 --end 2024-12-31 \
    --top-k 50 --rebalance-freq M \
    --mode simple \
    --output-dir model/research/<user>/<name>/rounds/r{N}/
```

两种 mode:

| mode | 引擎 | 用途 | 依赖 |
|---|---|---|---|
| `simple` (默认) | 离线 top_k 等权 PnL | 快速 sanity (无成本 / 滑点 / T+1) | pandas + MatrixAdapter |
| `rqalpha` | 米筐真实回测 (走 `RQAlphaPlusRunner`) | 真实撮合 / 滑点 / T+1 / 涨跌停 | `uv add rqalpha` + matrix_root 配 |

score 加载优先级 (`--score-parquet` > cache > 现跑 ModelRunner):
1. `--score-parquet <path>`
2. `.data/cache/model/{theme}/{name}/score.parquet` (model 入 standard 后自动有)
3. fallback: 现跑 `ModelRunner.run(start, end, universe)`

退出码: 0 PASS / 1 model 加载失败 / 2 依赖缺失 / 3 score 加载失败.

产物: `BACKTEST_REPORT.md` (含 sharpe / max_drawdown / annualized_return) +
`results/phase_b_nav.json` + `phase_b_nav.csv` + `phase_b_weight.parquet`.

## §2 反模式

- ❌ 评估窗与训练窗交叉 — 前视风险, train skill 应已防住, evaluate 再校验一次
- ❌ peer_delta_ic_top3 不算 — model 入 standard 的核心指标缺失
- ❌ horizons 与 SPEC §4 不一致 — 锚点对账失效
- ❌ EVAL_REPORT 不落原始 ic_source 拆解 — peer_delta 不可复算, align 不能审计

## §3 输出

- `rounds/r{N}/EVAL_REPORT.md`
- `rounds/r{N}/results/eval_metrics.json`

下一步 → `/auto-model:align {model_name}`
