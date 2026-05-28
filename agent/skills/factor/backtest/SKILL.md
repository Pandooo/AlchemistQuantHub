---
name: backtest
description: 因子回测工具。因子值硬任务 (FactorRunner 跑 factor.py 所有 Factor 类 → rounds/r{N}/factors/). 触发词：/auto-factor-replicate:backtest、回测、跑因子
argument-hint: [factor_name] [--round rN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 3
depends-on:
  - "construct 已产出 factor.py + rounds/r{N}/ 目录"
produces:
  - "factor/research/{user}/{name}/rounds/r{N}/factors/{FACTOR_CODE}/   ← 硬产物"
  - "factor/research/{user}/{name}/rounds/r{N}/BACKTEST_REPORT.md   ← round 顶层汇总"
next: /auto-factor-replicate:align 或 /auto-factor-replicate:standard
skip-allowed: false
---

# /auto-factor-replicate:backtest — 回测执行 (Phase 3)

> **流程位置**: Phase 3 — 上一步: `/auto-factor-replicate:construct` | 下一步: 条件路由 (§4)
> **交互模式**: 自动流水线, 仅在 ASK 触发点中断.

> **因子值计算 (硬任务)** — `FactorRunner.run_many()` 跑 factor.py 所有 Factor 类 (主 + 子 + matrix 衍生), 输出 `score.parquet`; IC / groups / forward returns / 图表由 `quant_core.factor.backtest` 和本 skill 分析层派生。每个 Factor 一个隔离目录。

> **前视防御**: 因子层由 `quant_core.factor.execute._build_window_data` 物理切片 + `validators.validate_factor` AST 检测共同保证；Phase A 还必须产出 `leakage_audit.json`, 对 score / forward_returns / entry_lag 时序做硬审计。

---

## §1 前置准备

### §1.1 前置条件

- `factor/research/{user}/{name}/SPEC.md` 存在 (经 `FactorClassRegistry().discover()` 动态发现)
- `exploration/factor.py` 已通过 construct CP0-2 (validate / dry-load / 5-bar smoke)
- `rounds/r{N}/` 已由 construct 创建 (含 `_metadata.json`, `phases.construct = "done"`)

### §1.2 轮次复用

backtest **不创建新轮次**, 直接复用 construct 创建的 r{N}.

| 当前 r{N}/ 状态 | 处理 |
|---|---|
| 无 factors/ | 直接在该 r{N}/ 下跑 |
| 已有 factors/ | AskUserQuestion: 覆盖 vs 新 round (调 construct 重建 r{N+1}) |

完成后用 `save_round_metadata()` 更新 phases:

```json
{
  "phases": {
    "construct": "done",
    "backtest_factors": "done"
  },
  "factor_codes": ["MAIN_FACTOR", "SUB_A"]
}
```

### §1.3 回测区间对齐 (不可跳过)

1. Read SPEC.md §4 提取起止日期
2. 验证 matrix 数据覆盖 SPEC 区间 (允许预热略晚, 不得早于或缩短)
3. 不一致 → 停止, AskUserQuestion 报告偏差

> 唯一合法来源是 SPEC.md §4, 禁止凭臆想设定回测区间.

---

## §2 因子值计算 (硬任务, FactorRunner) + 分析 (backtest)

### §2.1 调度: 多因子按依赖拓扑跑

`exploration/factor.py` 含全部 Factor 类 (research_replication + matrix_derived + self_built, 由 `origin` 字段区分). FactorRunner 内部自动按 Dependency 拓扑排序, matrix_derived 上游先跑, 下游 research_replication 通过 data_loader 自动读取上游 score.

```python
from quant_core.factor.runner import FactorRunner
from quant_core.factor.factor_class_registry import load_factor_classes

factor_classes = load_factor_classes("factor/research/{user}/{name}/exploration/factor.py")

runner = FactorRunner(user="{user}", factor_name="{name}")
score_results = runner.run_many(
    factors=factor_classes,
    score_dir=round_dir / "factors",   # rounds/r[N]/factors/
    stage="research",                  # "research" / "standard"
    start=spec_start, end=spec_end,
    universe=Universe.all_market(),
)
# score_results: dict[factor_code → FactorScoreResult]

from quant_core.factor.backtest import analyze_factor_scores

for score_result in score_results.values():
    close = runner.load_close(ids=list(score_result.factor_values.columns), start=spec_start)
    analysis = analyze_factor_scores(
        score_result.factor_values,
        close,
        horizons=spec_cfg["horizons"],      # 必须来自 SPEC/研报, 不设默认值
        n_groups=spec_cfg["n_groups"],      # 必须来自 SPEC/用户裁决
        entry_lag=spec_cfg["entry_lag"],    # 常见 T+1 建仓 = 1
    )
```

**data_loader 优先级** (内置, 自动):

1. 本次 run_many 内 factor (本批 score_dir/<FC>/score.parquet)
2. FactorClassRegistry (已 standard 入库, 走 `.data/cache/<cat>/<factor_code_lower>/score.parquet`)
3. MatrixCatalog (matrix 名)

**阶段感知路径**:
- `stage="research"`: rounds/r[N]/factors/<FC>/ > .data/cache/<cat>/<FC>/
- `stage="standard"`: 仅 .data/cache/<cat>/<FC>/

### §2.2 路径合约速查表

| 路径 | 角色 | 写入方 | 消费方 |
|---|---|---|---|
| `rounds/r{N}/` | round 根 | construct 创建 | backtest / align / standard |
| `rounds/r{N}/_metadata.json` | round 状态 (phases / factor_codes) | construct + backtest 增量更新 | align / standard gate |
| `rounds/r{N}/BACKTEST_REPORT.md` | 顶层汇总 (§3) | backtest 末尾生成 | 用户审阅 |
| `rounds/r{N}/factors/<FACTOR_CODE>/` | 单因子隔离目录 (所有 origin 平等) | FactorRunner | align / standard |
| `rounds/r{N}/factors/_summary.csv` | 多 Factor 横向 (含 origin 列) | backtest pipeline | 用户 + align |

> 单因子目录的完整产物清单 (score / 标准 backtest DataFrame / coverage / forward_returns × N / ic × N / groups × N × 4 / low_frequency × N / leakage_audit.json / factor_quick_check.json / FACTOR_REPORT.md / 8 图) 详见 `templates/artifacts_spec.md`.

### §2.3 FactorRunner 调用细节

`FactorRunner.run_many` 内部对每个 factor 调 score-only `run()`:

```python
score_result = runner.run(
    factor=factor_cls,
    start=spec_cfg["start"], end=spec_cfg["end"],
    universe=spec_cfg["universe"],
    data_loader=...,                     # run_many 注入的 loader (自动识别 factor_code vs matrix)
)
```

★ **回测口径硬约束 (2026-05-24)**:
- `start` / `end` / `horizons` / `n_groups` / `entry_lag` 不允许使用默认值; 必须先在 skill 层从 SPEC/研报显式推导, 或由用户裁决。
- 参数融合统一走本 skill 的 `scripts/run_params_from_spec.py::build_factor_run_params_from_spec`; 底层契约解析走 `scripts/backtest_contract.py::parse_factor_backtest_contract`。解析失败只能报错或要求补 SPEC, 不允许临时套用 `21/63/126`、10 组等泛用口径。
- `FactorRunner` 不接收 `spec_md_path`、`horizons`、`n_groups`、`entry_lag`, 也不主动查找/读取 SPEC.md; `run_pipeline.py` 是 `SPEC.md → 显式 score 参数 + 显式分析参数` 的唯一连接层。
- 低频因子策略标准口径为 **T 日收盘后得到因子, T+1 建仓, 持有到下一调仓/指定 horizon**; 报告写 `T+1→T+11` 时对应 `horizons=(10,), entry_lag=1`。
- 分组净值只在因子调仓日序列上复利, 不能把策略构建起始日 T 的收益纳入组合。
- 事件净值统一由 `quant_core.factor.low_frequency_backtest.compute_low_frequency_backtest` 生成，多头、等权基准、多头超额、多空收益与回撤都使用同一口径。
- 图表净值必须展开到**日度交易日颗粒度**: `charts.py` 用 `score.parquet + close_field/adj_factor_field` 还原 T+1 建仓后持有到下一调仓日的逐日复权收益; 最后一段无下一调仓日时用 horizon 截尾。禁止直接用事件净值点画成净值曲线。

每个 factor 跑完后, score 落 `score_dir/<FACTOR_CODE>/score.parquet`. 后续 factor 的 Dependency("<UPSTREAM_FC>") 通过 data_loader 自动读取. FactorRunner 不再维护独立 ReplayCache, research round 内的 `score.parquet` 和 standard pipeline 的官方 factor cache 才是因子值事实源。

### §2.4 产物清单与图表 (见 templates/artifacts_spec.md)

详细清单引到模板:
- 单因子目录 12-16 个文件 (FactorResult 字段 → 落地映射)
- AAQ 对齐图表 + 因子诊断图 (long_nav / short_nav / long_short_nav / funnel / annual_table_actual / annual_table_diff / annual_heatmap / groups_nav / groups_cum / cumulative_ic / factor_distribution / coverage_series 等)
- `factor_quick_check.json` 8 段标准结构 (metadata 含 origin / params / summary / statistics / ic / returns / performance / checks)

完整规范见 `templates/artifacts_spec.md`.

### §2.5 ★ 产物强制回检 (backtest 末尾必跑, 阻 align/standard)

因子值计算完成后**必须**调 validate 脚本; 失败禁止进入 align/standard.

入口脚本 [[agent/skills/factor/backtest/scripts/validate_artifacts.py|validate_artifacts.py]]:

```bash
# 因子值计算 — factor 产物校验 (硬任务, 一定跑)
.venv/bin/python3 agent/skills/factor/backtest/scripts/validate_artifacts.py \
    factor/research/{user}/{name}/rounds/r{N} \
    --horizons <SPEC推导值, 如 10>
```

退出码: 0=PASS / 2=FAIL (有 ❌, 必须修复) / 3=PASS_WITH_WARN (有 ⚠️).

**校验清单** (按 factor 子目录, 与 §2.2 路径合约速查表一一对应):

| 必备产物 | 来源 |
|---|---|
| `score.parquet` (factor_values) | FactorResult.factor_values |
| `coverage_series.parquet` | FactorResult.coverage_series |
| `forward_returns_{h}d.parquet` (each horizon) | FactorResult.forward_returns |
| `ic_{h}d.parquet` (each horizon) | FactorResult.ic |
| `groups_{h}d_{group_navs/group_returns/long_short_nav/long_short_returns}.parquet` (each horizon × 4) | FactorResult.groups |
| `low_frequency_nav_{h}d.parquet` + `low_frequency_drawdown_{h}d.parquet` + `low_frequency_group_summary_{h}d.csv` + `low_frequency_metrics_{h}d.json` | `quant_core.factor.low_frequency_backtest` |
| `leakage_audit.json` | `scripts/leakage_audit.py` CLI → `quant_core.factor.leakage_audit` API |
| `factor_quick_check.json` (含 8 字段 + metadata 8 字段) | §2.4 8 字段产物 |
| `FACTOR_REPORT.md` | §2.6 模板 |
| `charts/long_nav.png` + `short_nav.png` + `long_short_nav.png` + `funnel.png` + `annual_table_actual.png` + `annual_table_diff.png` + `annual_heatmap.png` + `groups_nav.png` + `groups_cum.png` + `cumulative_ic.png` + `long_benchmark_excess_nav.png` + `group_return_bar.png` + `factor_distribution.png` + `coverage_series.png` | §2.2 charts.py |

**round 顶层**: `_metadata.json` (含 `phases.backtest_factors`) + `BACKTEST_REPORT.md` 为必备 (缺失 FAIL); `factors/_summary.csv` 缺失 WARN.

### §2.6 因子交付门控 (量级异常检测)

> 因子值计算产物完成后、生成 BACKTEST_REPORT.md 之前, 强制做量级异常检测.
> 目的: 抓 PIT bug / 公式方向错误 / NaN 泄漏等灾难级问题, **不约束数据源差异导致的正常偏移**.

| 指标 | 通过条件 | 说明 |
|------|---------|------|
| IC 方向 | 与 SPEC 预期同号 | 方向错 = 公式可能反了 |
| IC 量级 | 有原文锚点时: `abs(IC_实测 - IC_预期) / abs(IC_预期) ≤ 0.20` | 同一数量级, 上下浮动不高于 ±20%; 无锚点时仅检查方向 |
| LS 收益 | > 0 | 多空方向正确 |
| 覆盖率 | > 30% 资产有值 | < 30% = 数据消费可能有 NaN 泄漏 |

**不约束**: ICIR 阈值、分层形状、换手率

**门控判定**:
- 全部通过 → 正常进入 §3 汇总
- 任一 FAIL → `AskUserQuestion` 报告异常指标 + 可能原因 (PIT 消费? 公式反了? 数据缺失?), 等用户决策是否继续

---

## §3 round 顶层汇总 (`rounds/r{N}/BACKTEST_REPORT.md`)

因子值计算完成后生成顶层报告:

```
§1 概览
   - 因子列表 (factors/_summary.csv 横向表)
§2 因子核心结果
   - 各 Factor 单独子节, 链接到 factors/{FACTOR_CODE}/FACTOR_REPORT.md
§3 原文锚点对比 (来源类型 = research_replication)
   - `SPEC.8` 中间锚点 vs 实际 factor_quick_check 数值
   - 偏差汇总 → align(full) 时使用
§4 下一步
   - 差距 → /auto-factor-replicate:align(full)
   - 可接受 → /auto-factor-replicate:standard
```

---

## §4 ASK 触发点

| 触发条件 | 行为 |
|---|---|
| 因子值计算区间与 SPEC 不一致 | 停止, 报告偏差 |
| 因子值计算某 Factor 全 NaN / shape=0 | 停止, 排查 calc 或 dependencies |
| 因子值计算IC 方向与 SPEC 经济逻辑相反 | 停止 (因子写反), 排查正负号 |
| 因子值计算factor_quick_check 8 字段任一空 | 停止, 排查 scorer 输入对齐 |
| `leakage_audit.json.status = FAIL` | 停止, 作为 HARD suspect 排查前视/乱序/当日收益误用 |
| 模型类因子缺 `checkpoint_registry.json` 或 year/seed 不全 | 停止回迁定版, 先补权重清单或解释缺失 |
| 当前 r{N} 已有 factors 产物 | 覆盖当前 r{N} vs 新建 r{N+1} |

---

## §5 下一步路由

| 条件 | 路由 | 说明 |
|---|---|---|
| 有研报 + 因子值计算显著差距 | 询问用户 → [[agent/skills/factor/align/SKILL.md\|align]] `--mode full` | 差距分析后可迭代 construct |
| 可接受 或 无研报 | 询问用户 → [[agent/skills/factor/standard/SKILL.md\|standard]] | 入库 |

> **完整流程**: spec → construct → backtest → align → standard.

---

## §6 关联资源

| 类型 | 资源 | 用途 |
|---|---|---|
| 脚本 (本 skill) | [[agent/skills/factor/backtest/scripts/run_pipeline.py\|run_pipeline.py]] | **标准入口** — SPEC.md 契约解析 → FactorRunner → 全产物链 (§6.1 用法) |
| 脚本 (本 skill) | [[agent/skills/factor/backtest/scripts/spec_data_env.py\|spec_data_env.py]] | SPEC.md data_env 解析 + cache 自环 preflight |
| 脚本 (本 skill) | [[agent/skills/factor/backtest/scripts/validate_artifacts.py\|validate_artifacts.py]] | ★ 产物强制回检, 阻 align/standard (§2.5) |
| 脚本 (本 skill) | [[agent/skills/factor/backtest/scripts/charts.py\|charts.py]] | AAQ 对齐图表 + 因子诊断图渲染 (§2.2 / §2.4) |
| 脚本 (本 skill) | [[agent/skills/factor/backtest/scripts/leakage_audit.py\|leakage_audit.py]] | 时序/前视审计 CLI wrapper: 参数解析 + 写 `leakage_audit.json` (§2.5) |
| 脚本 (本 skill) | [[agent/skills/factor/backtest/scripts/register_checkpoints.py\|register_checkpoints.py]] | 模型类因子权重清单 (§4 ASK / §6.2) |
| 脚本 (跨 skill) | [[agent/skills/compute/featurize/scripts/gpu_parallel_plan.py\|gpu_parallel_plan.py]] | GPU 并行资源规划 (§6.2) |
| 模板 | `templates/factor_report.md` (本 skill) | FACTOR_REPORT 7 节模板 (§2.5 必产物) |
| reference | `references/data_format.md` (本 skill) | 数据格式规范 (read-only) |
| skill (上游) | [[agent/skills/factor/spec/SKILL.md\|spec]] | SPEC.md 契约源 (§2.3 horizons/n_groups/entry_lag 来源) |
| skill (上游) | [[agent/skills/factor/construct/SKILL.md\|construct]] | factor.py + rounds/r{N}/ 创建 (§1.1) |
| skill (下游) | [[agent/skills/factor/align/SKILL.md\|align]] | full 模式锚点对齐 (§5) |
| skill (下游) | [[agent/skills/factor/standard/SKILL.md\|standard]] | 因子入库 (§5) |
| skill (跨插件) | [[agent/skills/compute/featurize/SKILL.md\|featurize]] | 云 GPU 训练 (§6.2 模型类因子) |
| Python API | `quant_core.factor.FactorRunner` | 因子值计算调度: 逐日 calc + 多 horizon IC + 分组 + 8 字段产物 (§2.1) |
| 脚本 (本 skill) | [[agent/skills/factor/backtest/scripts/run_params_from_spec.py\|run_params_from_spec.py]] | SPEC.md + CLI override → 标准 FactorRunner 参数集; 同时承接 SPEC cache 自环预检 |
| 脚本 (本 skill) | [[agent/skills/factor/backtest/scripts/backtest_contract.py\|backtest_contract.py]] | SPEC/研报参数契约解析, 防 runner 默认值误用 (§2.3 硬约束) |
| Python API | `quant_core.factor.low_frequency_backtest.compute_low_frequency_backtest` | 低频 T+1 标准净值/回撤/分组收益 (§2.3) |
| Python API | `quant_core.factor.backtest.run_score_backtest` | score 文件/面板 → 标准 summary / 分年 summary / 净值 / IC / 覆盖率 / 回撤 / 相关性 DataFrame |
| Python API | `quant_core.factor.leakage_audit` | 前视审计纯逻辑 API, 不承载 CLI (§2.5) |
| Python API | `quant_core.factor.factor_class_registry.load_factor_classes` | factor.py 多类加载 (§2.1) |
| Python API | `quant_core.runtime.gpu_parallel` | GPU 并行资源计算器 (§6.2) |
| Python API | `quant_core.utils.round_manager` (save_round_metadata / next_round_dir / get_current_round_dir) | rounds/r{N} phases 维护 (§1.2) |
| 派生产物 | `rounds/r{N}/factors/{FACTOR_CODE}/` | 单因子隔离目录 (12-16 文件, §2.2) |
| 派生产物 | `rounds/r{N}/BACKTEST_REPORT.md` | round 顶层汇总 (§3) |
| 派生产物 | `rounds/r{N}/factors/_summary.csv` | 多 Factor 横向 (§2.2) |
| 派生产物 | `rounds/r{N}/checkpoints/checkpoint_registry.json` | 模型类因子权重清单 (§4 ASK) |

### §6.1 backtest Pipeline 用法

```bash
# 标准调用 — run_pipeline 先把 SPEC.md 解析为显式 runner 参数; user/factor_name 从路径推断
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_pipeline.py \
    --factor-py factor/research/{user}/{name}/exploration/factor.py \
    --round-dir factor/research/{user}/{name}/rounds/r{N} \
    --spec-md   factor/research/{user}/{name}/SPEC.md

# 完整参数 (覆盖 SPEC 解析)
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_pipeline.py \
    --factor-py factor/research/{user}/{name}/exploration/factor.py \
    --round-dir factor/research/{user}/{name}/rounds/r{N} \
    --spec-md   factor/research/{user}/{name}/SPEC.md \
    --start 2010-01-01 --end 2023-12-31 \
    --horizons 10 --entry-lag 1 --n-groups 20 \
    --universe all_market \
    --benchmark equal_weight --factor-direction high \
    --standardize rank_pct --winsorize-sigma 3.0 \
    --user panyue --factor-name my_factor \
    --stage research

# 只跑部分因子 (factor_code 子串匹配)
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_pipeline.py \
    --factor-py ... --round-dir ... --spec-md ... \
    --filter MAIN_FACTOR

# 后台执行 + 日志
nohup .venv/bin/python3 agent/skills/factor/backtest/scripts/run_pipeline.py \
    --factor-py ... --round-dir ... --spec-md ... \
    > factor/research/{user}/{name}/rounds/r{N}/backtest.log 2>&1 &
```

Pipeline 单次执行覆盖 §2 完整产物链: FactorRunner.run_many() 产 score → backtest 分析派生 IC/groups/forward_returns/low_frequency/leakage → factor_quick_check.json → FACTOR_REPORT.md → 8 图 → _summary.csv → _metadata.json.

> agent 跑 backtest 时应优先调用此 pipeline 脚本, 而非手动拼装 FactorRunner 调用.

### §6.2 GPU 模型因子标准并行用法

模型类因子若存在多个 seed / 数据集 / 模式, 必须先用 `quant_core.runtime.gpu_parallel` 或 featurize skill 的 `gpu_parallel_plan.py` 做资源规划:

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/gpu_parallel_plan.py \
    --tasks RNN_MS_MULTI:seed0,RNN_MS_MULTI:seed1,RNN_MS_MULTI:seed2 \
    --memory-per-task-mb 9000 \
    --reserve-memory-mb 2048 \
    --target-memory-utilization 0.90
```

执行约束:
- 并行单位优先为 **独立 seed / 独立模型进程**, 不是在同一进程里盲目放大 batch。
- `parallel_tasks` 由显存预算、CPU 线程和 `max_parallel_tasks` 三者取最小; 不能只看显存空闲就硬开。
- 每个子进程必须写独立 log/status/checkpoint, 并在总控进度文件里标识当前 factor / year / seed / epoch。
- 训练回迁时必须运行 `register_checkpoints.py`, 把 checkpoint 覆盖写成 `checkpoint_registry.json`。
