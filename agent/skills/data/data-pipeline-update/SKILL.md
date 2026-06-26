---
name: data-pipeline-update
description: 数据三级链路自动更新编排 skill。当 raw 已由供应商 skill、人工搬运、hook、cron 或 plugin 调度更新后，使用本 skill 根据 raw 水位和数据血缘发现受影响的 matrix、standard factor cache、standard strategy cache，生成拓扑增量更新 plan，按计划构建可并行执行单元，并完成 align/dq/StateIndex 校验。边界：不负责 raw 拉取，不绕过 matrix/factor-standard/strategy runner，不手写 matrix/cache 路径。
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
argument-hint: "[plan|run|resume|status] (--raw RAW_DATASET... | --matrix MATRIX...) [--since YYYY-MM-DD] [-j N]"
phase: forward/align/backward
depends-on:
  - "raw 已由 auto-data 源 skill / 人工 / hook / cron 更新完成"
  - "agent/skills/data/matrix/SKILL.md"
  - ".data/matrix_registry/ (raw-to-matrix 回放契约, 分片聚合)"
  - "agent/skills/data/factor-standard/SKILL.md"
  - "quant_core.data.matrix.MatrixBuildExecutor"
  - "quant_core.state_index"
produces:
  - "增量更新 plan (matrix/factor/strategy 拓扑层 + 并行单元)"
  - ".data/matrix/<name>.parquet + .md (通过 matrix)"
  - ".data/factor/result/... (通过 factor-standard)"
  - ".data/strategy/result/... (仅在已有策略维护入口可执行时)"
  - ".data/dq_reports/* (align/dq 报告)"
  - ".data/state_index.sqlite (通过 scanner/actions 重建或投影)"
---

# /auto-data:data-pipeline-update — 数据血缘更新编排

## 定位

本 skill 是 raw 更新后的 **matrix → factor → strategy 全局更新编排层**。它只做判断、计划、调度和验收；deterministic 计算必须交给已有 runner 或 skill：

| 层 | 执行入口 | 本 skill 的职责 |
|---|---|---|
| raw | 各供应商 skill / 人工 / hook / cron | 只接收“已更新”事件和水位，不拉 raw |
| matrix | `/auto-data:matrix` + `MatrixBuildExecutor` | 找受影响 matrix，决定 incremental/rebuild，调用 core executor 执行后验收 |
| temp matrix | owner factor/strategy (一级即 research) 管线 | 仅当 temp metadata 声明的上游 matrix 命中本轮更新时生成 L2 节点；不走 raw→matrix |
| factor cache | `/auto-data:factor-standard` | 用 matrix/temp_matrix 影响反查找因子，按拓扑更新 score cache；不刷新 analysis/backtest |
| strategy cache | `StateIndex` + strategy runner/gateway | 找受影响策略；已有维护入口则执行，否则产出阻塞计划 |
| align/dq | `/auto-data:align` + `/auto-data:dq` | 每轮更新后做一致性与质量检查 |

> **每日例行链 (deterministic, 无需 LLM)**: matrix 巡检重建 → factor update-all (score-only 默认) → watermark 体检
> 已固化为 `bin/factor_daily_maintenance.sh` (crontab `30 21 * * 1-5`)。本 skill 用于例行链之外的
> 人工触发 / 异常分诊 / 新血缘接入场景; 例行链的 watermark JSON 异常项按本 skill 流程处置。

## 边界

- 不管理 raw 周期任务。raw 的供应商频率、quota、交易日历和抓取策略仍归 7 源 skill。
- 不直接写 `.data/matrix`；matrix 节点执行只能通过 `/auto-data:matrix` / `MatrixBuildExecutor`，底层再调用 MatrixBuilder/MatrixUpdater。
- 不把 `temp_*` 当基础 matrix 更新；temp matrix 物理落 `.data/temp_matrix/`, 由 owner 管线更新。
- 不手写 `.data/factor/result` 或 `.data/strategy/result` 路径；factor 走 `factor-standard`，strategy 走现有 strategy runner/standard 维护入口。
- 不自行降窗口、改区间、跳过字段。遇到数据缺失或 matrix 越界，按 AGENTS.md 的数据妥协流程问用户。

## 输入

接受两类触发：

| 触发 | 示例 | 处理 |
|---|---|---|
| raw changed | `--raw ricequant/cn_cs_price`、`--raw gild/cn_eq_stock_industry --since 2026-05-31` | 从 raw 水位和 matrix 元数据反查受影响 matrix |
| matrix changed | `--matrix ricequant_cn_eq_stock_quote_1d_close` | 从 matrix 反查 factor/strategy |

如果用户只说“raw 更新了”但没有 raw dataset 或时间水位，先用最近修改时间扫描候选 raw 目录，然后让用户确认候选集合。

当用户要求“全局搜索/先诊断/不急着更新”时，默认只进入只读 plan 模式：先运行全局 lineage scan，输出 stale 与元数据治理问题，不写 matrix/cache。

```bash
.venv/bin/python3 agent/skills/data/data-pipeline-update/scripts/lineage_scan.py --top 30
.venv/bin/python3 agent/skills/data/data-pipeline-update/scripts/lineage_scan.py --mtime-only --top 30
.venv/bin/python3 agent/skills/data/data-pipeline-update/scripts/lineage_scan.py --json
.venv/bin/python3 agent/skills/data/data-pipeline-update/scripts/audit_raw_registry_alignment.py --top 30
.venv/bin/python3 agent/skills/data/data-pipeline-update/scripts/plan_matrix_updates.py --top 30
```

`lineage_scan.py` 只读 `.data/matrix/*.md`、matrix parquet 水位和 raw 水位；文件修改时间只作为诊断信息，不作为 stale 主判断。stale 主判断 = 上游 raw 业务水位按最新市场数据交易日截断后的有效水位是否超过 matrix 业务水位。`--mtime-only` 仅用于排查文件落盘先后，不能作为更新计划依据。不得在该阶段触发 `MatrixBuilder`、`factor-standard update` 或 strategy runner。
`audit_raw_registry_alignment.py` 只读 `.data/raw/**/README.md` 与 `.data/matrix_registry/` (分片聚合)，校验 raw form 标签、字段角色、INDEX/PENDING 排除说明、form 级 handler 契约和现有 matrix contracts 的 raw_path 覆盖关系；该脚本不写 matrix/cache。
`matrix_new` 全量分类是阶段性治理验收工具, 不作为本 skill 的生产入口；当前只保留在根目录 `tests/matrix_new_staging_tool.py`, 用于审计 staging 文档, 不复制 parquet、不替换 `.data/matrix/`。
`plan_matrix_updates.py` 在扫描结果上叠加 `.data/matrix_registry/` 聚合契约，只输出哪些 matrix 已有自动构建入口、哪些只是候选、哪些必须补专用 builder；已补齐的契约会在 plan 节点中带出 `loader / fields_spec / md_meta`，供后续 run 阶段交给 `MatrixBuildExecutor` 使用。

## 必读事实源

执行前按目录纪律读取 README，并读取这些事实源：

| 目的 | 读取方式 |
|---|---|
| raw 是否有字段/水位 | 先 grep `.data/raw/<source>/FIELD_INDEX.md`，再读对应 raw README |
| raw 注册与 cache_dir | 读 `data/registry.yaml` |
| matrix 血缘和限制 | 读每个候选 `.data/matrix/<name>.md` |
| matrix 列表/形态 | `MatrixCatalog` / `MatrixCatalog.inspect()` |
| factor 依赖 | `factor-standard affected-by-matrix`，不要手写因子排序 |
| strategy 依赖 | `quant_core.state_index.query.list_entities("strategy_standard", with_deps=True)` |
| matrix 构建可执行性 | `.data/matrix_registry/` (settings paths.matrix_registry, 分片聚合) |

需要输出完整计划时，读取 `references/update-plan-contract.md`。

## 工作流

### 1. 归一化触发事件

把用户输入转成 `changed_raw[]` 与 `changed_matrix[]`：

```text
raw_event = {source, dataset, raw_path, previous_watermark, current_watermark, trigger}
matrix_event = {matrix_name, previous_watermark, current_watermark, trigger}
```

如果 StateIndex 明显过期，先重建索引：

```bash
.venv/bin/python3 -m quant_core.state_index rebuild
.venv/bin/python3 -m quant_core.state_index summary
```

不要直接改 `.data/state_index.sqlite`。

若触发是全局或模糊触发，先使用 `scripts/lineage_scan.py` 生成 `scan_summary`，再用 `scripts/plan_matrix_updates.py` 叠加构建 registry，把业务水位 stale raw 分组映射成候选 `changed_raw[]` / `changed_matrix[]`。如果扫描结果仅显示 raw mtime 晚于 matrix，但 raw 业务水位未超过 matrix 有效水位，归为诊断信息，不生成 L1 更新节点。

### 2. raw → matrix 影响发现

对每个 `changed_raw`：

1. 从 `data/registry.yaml` 找 `source/table/cache_dir/date_col/asset_col/fields`。
2. 用 `rg` 在 `.data/matrix/*.md` 中搜索 raw `cache_dir`、raw path、source.table、字段名。
3. 用 `MatrixCatalog.list_by_source()` 和 `MatrixCatalog.search_md()` 补充候选。
4. 逐个读取候选 `.md`，确认 `raw_path`、`matrix_source`、`frequency`、`known_limitations`。
5. 若 raw 对应多个 matrix，全部纳入候选；若无法唯一映射，停止并问用户选择。

只要发现 matrix `.md` 缺失或 4 节不完整，先路由 `/auto-data:align` 修复元数据，不能凭 matrix 名继续消费。

### 3. matrix 更新计划

每个受影响 matrix 生成一个计划单元：

| 条件 | action |
|---|---|
| matrix 不存在，但 raw+转换契约明确 | `matrix_build` |
| raw 有新增水位 (任何 form) | `matrix_rebuild` |
| raw 水位未超过 matrix 水位 | `noop` |
| 转换契约不清楚 | `blocked_ask_user` |

执行时读 `/auto-data:matrix`，按其 `build/update` 流程调用 `MatrixBuildExecutor`。不要在本 skill 中复制 raw→matrix 细节。

### 4. matrix → factor 影响发现与更新

matrix 更新完成后，用 factor-standard 反查：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli affected-by-matrix MATRIX_NAME
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli plan FACTOR_CODE
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli update FACTOR_CODE
```

规则：

- 使用 `affected-by-matrix` 返回的 `affected_factors` 顺序；不要自己重排。
- 数据链路中的 `update` / `update-all` 默认只维护 raw score 与 meta；回测/图表由用户显式要求时另走 `/auto-data:factor-standard backtest` / `backtest-all`，或显式传 `--with-backtest`。
- `incremental_ready=false` 或 `requires_training/blocked` 只写进计划，不静默训练。
- 大批量更新时，用户显式给 `-j` 才并行；并行只允许同一拓扑层内执行。
- 更新后立刻跑 `status` + `state` 验收每个 factor。

### 5. matrix/factor → strategy 影响发现与更新

策略链路当前以 StateIndex 依赖为事实源：

```python
from quant_core.state_index import query
strategies = query.list_entities("strategy_standard", with_deps=True, with_cache=True)
```

选择依赖命中以下任一条件的策略：

- `dep_type == "matrix"` 且 `dep_code` 命中本轮更新 matrix。
- 策略元数据声明的 factor/cache 输入命中本轮更新 factor。

执行规则：

- 若已有明确的 standard strategy 增量维护入口，按入口执行并验收 `nav/positions/meta` 水位。
- 若当前策略只注册了 StateIndex、但 gateway/增量维护入口尚未落地，把单元标为 `blocked_strategy_runner_pending`，输出待执行清单，不手写 cache。
- 不因为策略更新入口缺失而跳过前面的 matrix/factor 更新；要把 strategy 阻塞作为计划结果汇报。

### 6. 拓扑与并行单元

计划按层执行：

```text
L0: metadata_refresh
L1: matrix_build_or_update
L2: owner_pipeline_matrix_update / temp_matrix_update
L3: factor_cache_update
L4: strategy_cache_update
L5: align_dq_stateindex
```

并行约束：

- 同一 matrix 不允许并发写。
- 共享同一 raw 分区且需要 rebuild 的 matrix，默认串行；用户确认后才并行。
- factor 只在 `factor-standard` 判断为同层独立时并行。
- strategy 必须等其 matrix 与 factor/cache 上游完成。
- temp matrix / factor-derived matrix 不走 raw→matrix L1。若已有 standard factor/strategy 消费者，放入 L2 owner_pipeline 节点，交由消费侧 MatrixBuilder 代码或 standard 更新入口维护；若只存在 research 消费者，标为 `skipped_no_standard_consumer`。
- temp matrix 必须等其上游 base matrix 完成; 若 owner rebuild_hint 缺失或 metadata 标 stale, 标为 blocked。
- 任一单元失败后，停止其下游；其他无依赖分支可继续，但最终汇报失败闭包。

### 7. Align / DQ / Backward

每次 `run` 或 `resume` 后必须收尾：

```bash
.venv/bin/python3 -m quant_core.state_index rebuild
.venv/bin/python3 -m quant_core.state_index drift --unresolved
```

并按影响范围执行：

- matrix 有写入：路由 `/auto-data:align` 检查 registry/raw/matrix.md/CATALOG；路由 `/auto-data:dq incremental` 检查质量。
- factor 有写入：逐个 `factor-standard status/state`；本 skill 默认 score-only，不检查 `analysis*/summary.json`。只有用户显式触发回测时才检查回测派生产物。
- strategy 有写入：检查 strategy cache 水位、`metrics/meta` 与 StateIndex。

## ASK 触发点

| 场景 | 必须问 |
|---|---|
| raw→matrix 血缘无法唯一确定 | 让用户在候选 matrix / 新建 matrix / 跳过之间选 |
| 需要覆盖已有 matrix 或 cache | 是否覆盖，是否备份旧产物 |
| 数据缺失、窗口不足、matrix 越界 | 修数据 / 改区间 / 改参数，默认推荐修数据 |
| 批量任务很重且用户未给 `-j` | 是否并行，以及并行数 |
| 模型类 factor 需要 checkpoint | 先训练/补 artifact 还是暂缓该 factor |
| strategy 更新入口缺失 | 只输出阻塞计划，还是转入策略标准维护流程 |

## 输出格式

用中文汇报高信号结果：

```text
data-pipeline-update:
- trigger: raw/matrix + 水位
- scan: ok/stale/metadata 数量，top raw fanout，元数据问题
- matrix: updated/skipped/blocked 数量，列出失败项
- factor: affected/updated/blocked 数量，列出 requires_training
- strategy: affected/updated/blocked 数量，说明当前是否有维护入口
- align/dq: PASS/WARN/FAIL + 报告路径
- next: 需要用户判断的问题
```

完整机器可读 plan 使用 `references/update-plan-contract.md` 的字段。

## Claude / Codex 双环境

本文件是 canonical skill：

- Claude 通过 `agent/plugins/common/auto-data/skills/data-pipeline-update` 软链读取。
- Codex 通过 `agent/plugins/common/auto-data/codex-skills/data-pipeline-update/SKILL.md` wrapper 跳转到本文件。
- 修改后运行 `.venv/bin/python3 bin/sync_agent_context.py` 生成双环境发现面。
