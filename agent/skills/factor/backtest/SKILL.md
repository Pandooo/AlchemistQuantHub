---
name: backtest
description: 因子回测工具。先用 FactorRunner 计算 score，再用 run_score_backtest 生成标准回测产物。触发词：/auto-factor-replicate:backtest、回测、跑因子
argument-hint: "[factor_name] [--round rN]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 3
depends-on:
  - "construct 已产出 factor.py + rounds/r{N}/ 目录"
produces:
  - "factor/{user}/{name}/rounds/r{N}/factors/{FACTOR_CODE}/"
  - "factor/{user}/{name}/rounds/r{N}/BACKTEST_REPORT.md"
next: /auto-factor-replicate:align 或 /auto-factor-replicate:standard
skip-allowed: false
---

# /auto-factor-replicate:backtest — 因子值计算 + 标准回测 (Phase 3)

> **流程位置**: Phase 3 — 上一步: `/auto-factor-replicate:construct` | 下一步: 条件路由 (§7)
> **交互模式**: 自动流水线, 仅在 ASK 触发点中断。

本 skill 的计算主线拆成两段:

1. `scripts/run_factor.py`: 读取 SPEC.7 score 参数 → `FactorRunner.run_many(...)` → 写 `score.parquet`
2. `scripts/run_backtest.py`: 读取 SPEC.7 标准 Backtest 参数 → `run_score_backtest(...)` → 写标准 DataFrame 产物、报告、图表

`FactorRunner` 只负责 score。IC、分组、多头净值、相对净值、覆盖率、回撤、Barra 相关性和自相关性全部由 `quant_core.factor.backtest.run_score_backtest` 负责。

---

## §1 前置准备

### §1.1 前置条件

- `factor/{user}/{name}/SPEC.md` 存在, 且包含 `## 7 Backtest参数表`
- `exploration/factor.py` 已通过 construct CP0-2 (validate / dry-load / smoke)
- `rounds/r{N}/` 已由 construct 创建, 或通过 `scripts/init_round.py` 基于现有 research 产物新建
- SPEC.7 必须按 [[agent/skills/factor/spec/templates/backtest_params.md|backtest_params.md]] 模板声明 score 参数和标准 Backtest 参数

### §1.2 轮次管理

默认复用 construct 创建的 r{N}; 若研究需要新增回测轮次, 用 `init_round.py` 创建 r{N+1}, 不覆盖历史 round。

```bash
.venv/bin/python3 agent/skills/factor/backtest/scripts/init_round.py \
    --spec-md factor/{user}/{name}/SPEC.md \
    --from-round latest \
    --purpose backtest_variant \
    --print-path
```

| 当前 r{N}/ 状态 | 处理 |
|---|---|
| 无 factors/ 或无 score | 直接跑 `run_factor.py` |
| 已有 score/backtest 产物 | AskUserQuestion: 覆盖当前 r{N} (`--overwrite`) vs 用 `init_round.py` 新建 r{N+1} |

完成后用 `save_round_metadata()` 更新:

```json
{
  "phases": {
    "construct": "done",
    "factor_scores": "done",
    "backtest_factors": "done"
  },
  "factor_codes": ["MAIN_FACTOR", "SUB_A"]
}
```

---

## §2 Backtest 参数对齐 (不可跳过)

**唯一参数事实源是 SPEC.7 `Backtest参数表`。** 不再从旧 `horizons`、报告散文描述或 runner 默认值推断回测口径。

必须先运行参数解析器:

```bash
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_params_from_spec.py \
    factor/{user}/{name}/SPEC.md \
    --require-valid
```

解析器输出三组参数:

| 参数组 | 目标 API | 必须来自 |
|---|---|---|
| `score` | `FactorRunner.run_many(...)` | SPEC.7.1 + CLI 临时覆盖 |
| `backtest` | `FactorScoreBacktestParams(...)` | SPEC.7.2 + CLI 临时覆盖 |
| `runtime` | checkpoint / inference-only artifact 审计 | SPEC.7.4 |

硬约束:

- `start` / `end` / `universe` 或 `ids` 属于 score 计算参数
- `rebalance_mode` 决定信号日调度: `month_end` / `week_end` / `fixed_interval`；严格周调仓必须用 `week_end`，不得用从首日起算的 `fixed_interval=5` 冒充
- `rebalance_period` 是标准回测唯一收益评价 horizon；`fixed_interval` 中同时是调仓间隔，calendar mode 中仅评价 horizon（默认 month_end=21 / week_end=5）
- `entry_lag` 表示 T 日 score 到建仓日的延迟, T+1 建仓即 `entry_lag=1`
- `n_groups`、`direction`、`benchmark`、mask、中性化、标准化都属于 Backtest 参数；`benchmark=equal_weight|ew` 表示显式独立跑同池等权 RQAlpha NET 基准，不是 group NAV 均值 fallback
- `score.adj_factor_field` 与 `backtest.adj_factor_field` 默认使用米筐复权因子; 只有原文明确要求原始收盘价时, 才写 `不复权` / `raw` 或在 CLI 使用 `--disable-adj-factor`
- `winsorize_sigma` / `standardize` 必须显式声明; 若因子值已在 `BaseFactor.post_processing` 完成处理, backtest 端写 `None` / `none` 作为显式 no-op
- 若设置 backtest `universe`, 必须同步声明截面预处理口径: `winsorize_sigma` / `standardize`; 行业中性化还必须给 `industry_scheme` 或 `industry_field`
- 同一类 winsorize / neutralize / standardize 不得在 factor post_process 与 backtest preprocess 中无说明重复执行; 处理域不同才允许重复, 并需写入 SPEC.7.2.1
- 模型类因子必须在 SPEC.7.4 声明 `training_mode`、`runtime_env`、`artifact_inputs`; `training_mode=inference_only` 且缺 artifact 时直接失败
- 缺 matrix 时停止, 路由 `auto-data:ricequant` 或 `auto-data:gild` + `matrix`; 不在 backtest skill 内绕过 matrix 写数据
- **执行引擎** `engine`: `rqalpha` (默认, 逐单撮合, 单因子约 12 min / 8 进程) | `lightbacktest` (`quant_core.lightbacktest` 向量化轻量引擎, 单因子约 0.2 s, 撮合语义已与 RQAlpha 对照模式对齐; 复权连续默认开, 除权日不记跳空亏损)。SPEC.7.2 表 `engine` 行声明, CLI `--engine` 临时覆盖 (并行子进程自动透传); 两引擎的评分侧 (预处理/分组/日程/产物列) 完全共用
- **交易约束** `constraints`: `optimistic` (全关, 历史默认) | `corporate_actions` (乐观 + 米筐分红/拆股事件流, RQAlpha 路径专用; 不接则 RQAlpha 把除权跳空记成亏损, 沪深300 等权 15 个月少算 3.6%) | `realistic` (派生涨跌停 + 零量停牌 + 5% 成交量 + 2 bps 滑点 + 分红/拆股) | JSON dict。SPEC.7.2 `constraints` 行声明, CLI `--constraints` 覆盖; 两引擎共用同一份 `BacktestConstraints`
- 用 lightbacktest 跑并行 (`--workers N`) 时 `--max-workers 1` 即可 (引擎内部不再起 RQAlpha 子进程池)

CLI 覆盖只用于用户临时测试, 必须在命令行显式出现; 不允许在脚本里悄悄补默认。

---

## §3 因子值计算 (FactorRunner)

入口脚本: [[agent/skills/factor/backtest/scripts/run_factor.py|run_factor.py]]

标准调用:

```bash
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_factor.py \
    --factor-py factor/{user}/{name}/exploration/factor.py \
    --round-dir factor/{user}/{name}/rounds/r{N} \
    --spec-md factor/{user}/{name}/SPEC.md
```

临时覆盖示例:

```bash
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_factor.py \
    --factor-py factor/{user}/{name}/exploration/factor.py \
    --round-dir factor/{user}/{name}/rounds/r{N} \
    --spec-md factor/{user}/{name}/SPEC.md \
    --start 2016-01-01 --end 2024-12-31 \
    --universe hs300 \
    --filter MAIN_FACTOR \
    --progress-every 20 \
    --overwrite
```

手工 artifact 调度示例:

```bash
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_factor.py \
    --factor-py factor/{user}/{name}/exploration/factor.py \
    --round-dir factor/{user}/{name}/rounds/r{N} \
    --spec-md factor/{user}/{name}/SPEC.md \
    --artifact train:2020 \
    --artifact infer:2021 \
    --filter RNN_MAIN \
    --progress-every 5
```

`--artifact COMMAND:VALUE` 是 FactorRunner 透传给 `factor.py` 的手工调度通道, 可重复。普通因子无需实现任何逻辑, 没有手工调度需求时不会报错；需要训练模型、只补某些年份 checkpoint、只推理等脚本级控制的复杂因子, 必须在 `factor.py` 顶部注释声明接受的 artifact 指令词汇, 并覆盖 `BaseFactor.handle_artifacts(request)` 消费。若 hook 返回 `FactorArtifactResponse(skip_score=True)` 或 `{"skip_score": true}`, `run_factor.py` 只写 `artifact_result.json` / 进度日志, 不写 `score.parquet`, 后续 `run_backtest.py` 不应继续执行。

输出:

- `rounds/r{N}/factors/<FACTOR_CODE>/score.parquet`
- `coverage_series.parquet`
- `score_params.json`
- `score_summary.json`
- `artifact_result.json` (仅当 `--artifact` 被 factor.py 消费或记录时)
- `run_factor_progress.json` 与 round 顶层 `progress.jsonl`
- `_metadata.json.phases.factor_scores = "done"`; 若本次所有 Factor 都是 `skip_score=True`, 则为 `"artifact_only"`

`run_factor.py` 只算 score, 不写回测 summary, 不写 IC/收益判断。长因子必须可观测: `--progress-every N` 默认每 20 个 output date 写入 `progress.jsonl` 并打印终端进度；如果某 factor 长时间停在 `factor_start` 后没有 `dependency_load_*` / `execute_progress`, 视为进度链路异常, 不得用经验猜测代替日志。

---

## §4 因子值回测 (run_score_backtest)

入口脚本: [[agent/skills/factor/backtest/scripts/run_backtest.py|run_backtest.py]]

标准调用:

```bash
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_backtest.py \
    --round-dir factor/{user}/{name}/rounds/r{N} \
    --factor-py factor/{user}/{name}/exploration/factor.py \
    --spec-md factor/{user}/{name}/SPEC.md
```

临时覆盖示例:

```bash
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_backtest.py \
    --round-dir factor/{user}/{name}/rounds/r{N} \
    --factor-py factor/{user}/{name}/exploration/factor.py \
    --spec-md factor/{user}/{name}/SPEC.md \
    --rebalance-mode week_end --rebalance-period 5 --entry-lag 1 --n-groups 20 \
    --backtest-universe hs300 \
    --benchmark 偏股混合基金指数 \
    --direction high \
    --standardize rank_pct --winsorize-sigma 3.0 \
    --exclude-st true --exclude-suspended true --min-listing-days 60
```

`run_backtest.py` 对每个 `score.parquet` 执行:

1. 用 SPEC.7 构造 `FactorScoreBacktestParams`
2. 按 backtest `universe` 加载目标池 membership
3. 调 `run_score_backtest(score_path, factor_dir, params, ...)` 写标准 DataFrame 与 `charts/*.png`
4. 写 `factor_quick_check.json` / `leakage_audit.json` / `FACTOR_REPORT.md`
5. 写 `runtime_inputs.json` / `preprocess_lineage.json`, 记录 runtime artifact 与 factor/backtest 两阶段处理谱系
6. 写 `factors/_summary.csv` 与 `BACKTEST_REPORT.md`
7. 更新 `_metadata.json.phases.backtest_factors = "done"` 与 round 顶层 `progress.jsonl`

---

## §5 交付回测清单

完整清单见 [[agent/skills/factor/backtest/templates/artifacts_spec.md|artifacts_spec.md]]。

每个 `factors/<FACTOR_CODE>/` 必须有:

- score 产物: `score.parquet`, `coverage_series.parquet`, `score_params.json`, `score_summary.json`
- 标准回测 DataFrame: `summary.parquet`, `summary_by_year.parquet`, `group_nav.parquet`, `group_summary.parquet`, `long_nav.parquet`, `long_short_returns.parquet`, `start_offset_long_nav.parquet`, `ic_series.parquet`, `cumulative_ic.parquet`, `coverage.parquet`, `drawdown.parquet`, `barra_correlation.parquet`, `autocorrelation.parquet`
- 参数与告警: `params.json`, `warnings.json`
- 审计与报告: `runtime_inputs.json`, `preprocess_lineage.json`, `leakage_audit.json`, `factor_quick_check.json`, `FACTOR_REPORT.md`
- 图表: `charts/long_nav.png`, `short_nav.png`, `long_short_nav.png`, `cumulative_ic.png`, `groups_nav.png`, `annual_table_actual.png`, `annual_table_diff.png`, `annual_heatmap.png`, `funnel.png`, `factor_distribution.png`, `autocorrelation.png`

强制回检:

```bash
.venv/bin/python3 agent/skills/factor/backtest/scripts/validate_artifacts.py \
    factor/{user}/{name}/rounds/r{N} \
    --rebalance-period <SPEC.7值>
```

失败禁止进入 align/standard。

---

## §6 ASK 触发点

| 触发条件 | 行为 |
|---|---|
| SPEC.7 缺必填参数或解析失败 | 停止, 要求补 SPEC.7 |
| SPEC.7 明确要求原始收盘价但未用 `不复权` / `raw` / `--disable-adj-factor` 表达 | 停止, 补清收益复权口径 |
| SPEC.7.4 `training_mode=inference_only` 但缺 artifact_inputs | 停止, 补 checkpoint/权重 registry |
| score 区间/股票池与 SPEC.7 不一致 | 停止, 报告偏差 |
| 当前 r{N} 已有 score/backtest 产物 | 覆盖当前 r{N} vs 用 `init_round.py` 新建 r{N+1} |
| 因子值某 Factor 全 NaN / shape=0 | 停止, 排查 calc 或 dependencies |
| 长任务超过 2 分钟无新的 `progress.jsonl` 事件 | 先查进程/日志/当前事件, 不得盲猜; 必要时降低 `--progress-every` 重跑 |
| `--artifact` 指令未在 factor.py 顶部注释或 SPEC.7.4 中声明 | 停止, 先补 artifact 指令语义和预期产物 |
| `leakage_audit.json.status = FAIL` | 停止, 作为 HARD suspect 排查前视/乱序/当日收益误用 |
| `preprocess_lineage.json.duplicate_check != PASS` | 停止解释结果, 先确认 SPEC.7.2.1 是否证明处理域不同 |
| IC 方向与 SPEC 经济逻辑相反 | 停止, 排查方向或公式 |
| 模型类因子缺 `checkpoint_registry.json` 或 year/seed 不全 | 停止回迁定版, 先补权重清单或解释缺失 |

---

## §7 下一步路由

| 条件 | 路由 | 说明 |
|---|---|---|
| 有研报 + 结果差距需要解释 | [[agent/skills/factor/align/SKILL.md|align]] `--mode full` | 对照 SPEC.8 锚点 |
| 可接受 或 无研报 | [[agent/skills/factor/standard/SKILL.md|standard]] | 入库 |

---

## §8 关联资源

| 类型 | 资源 | 用途 |
|---|---|---|
| 脚本 | [[agent/skills/factor/backtest/scripts/init_round.py|init_round.py]] | 基于已有 research 产物新建 backtest round |
| 脚本 | [[agent/skills/factor/backtest/scripts/run_params_from_spec.py|run_params_from_spec.py]] | SPEC.7 + CLI override → score/backtest/runtime 参数集 |
| 脚本 | [[agent/skills/factor/backtest/scripts/run_factor.py|run_factor.py]] | FactorRunner score 计算 |
| 脚本 | [[agent/skills/factor/backtest/scripts/run_backtest.py|run_backtest.py]] | 标准 score backtest 与交付产物 |
| 脚本 | [[agent/skills/factor/backtest/scripts/validate_artifacts.py|validate_artifacts.py]] | 产物强制回检 |
| 脚本 | [[agent/skills/factor/backtest/scripts/leakage_audit.py|leakage_audit.py]] | score 时序/entry_lag 审计 CLI |
| 模板 | [[agent/skills/factor/spec/templates/backtest_params.md|backtest_params.md]] | SPEC.7 参数表模板 |
| 模板 | [[agent/skills/factor/backtest/templates/artifacts_spec.md|artifacts_spec.md]] | 交付产物清单 |
| Python API | `quant_core.factor.FactorRunner` | score 计算 |
| Python API | `quant_core.factor.backtest.FactorScoreBacktestParams` | 标准回测参数对象 |
| Python API | `quant_core.factor.backtest.run_score_backtest` | 标准回测 DataFrame 产物 |
| Python API | `quant_core.factor.charts.render_score_backtest_charts` | 标准图表 |

> 完整流程: spec → construct → backtest(run_factor + run_backtest) → align → standard。
