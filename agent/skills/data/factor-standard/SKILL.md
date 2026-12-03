---
name: factor-standard
description: 标准因子运维调度工具。围绕 data/pipeline/sources/factor_standard 的 CLI 调度 standard factor 的 StateIndex 注册、score cache 初始化、增量更新、状态查询与 matrix 影响反查；默认只维护 score，回测/图表必须由用户显式触发。触发词：/auto-data:factor-standard、标准因子更新、factor standard cache、因子运维。插件：auto-data
argument-hint: "[list|state|status|plan|init|init-all|update|update-all|backtest|affected-by-matrix|repair-registry] [factor_code]"
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
phase: "forward/align/backward"
depends-on:
  - ".data/factor/code/<factor_code>/latest/factor.py 已存在，或 auto-factor-replicate:standard 刚完成入库"
  - "data/pipeline/sources/factor_standard/cli.py"
  - "quant_core.factor.FactorRunner"
  - "quant_core.state_index"
produces:
  - ".data/state_index.sqlite (scan_factor_standard 同步标准因子实体)"
  - "{paths.factor.result}/<style>/<factor_name>/score.parquet"
  - "{paths.factor.result}/<style>/<factor_name>/meta.md"
  - "{paths.factor.result}/<style>/<factor_name>/analysis[_<groups>g]/<pool>/<raw|neutralized>/rebalance_{h}d/ (仅显式 backtest/backtest-all 时)"
  - "{paths.factor.result}/<style>/<factor_name>/artifacts/ (模型类因子可选)"
---

# /auto-data:factor-standard — 标准因子运维调度

## 定位

本 skill 负责 **standard factor 入库后的数据运维调度**：扫描标准因子、初始化或增量维护 score cache、查看状态、反查 matrix 更新影响面。

**默认规则 (2026-06-15)**: `init` / `update` / `update-all` 默认只计算并落库 raw score，不刷新回测/图表；`--skip-backtest` 仅作为旧脚本兼容参数保留。标准回测与图表是 score 的 deterministic 派生物，只能在用户明确要求“刷新回测/图表/analysis”时走 `backtest` / `backtest-all`，或显式在 score 更新命令加 `--with-backtest`。

它不是 `/auto-factor-replicate:standard` 的替代品：

| 入口 | 职责 | 主要产物 |
|---|---|---|
| `/auto-factor-replicate:standard` | 把 research 因子固化为 `.data/factor/code/.../factor.py`，做入库门控 | standard 代码包 + StateIndex 基本注册 |
| `/auto-data:factor-standard` | 调度已入库 standard factor 的持续生产与状态维护 | `.data/factor/result/.../score.parquet` + `meta.md` + 状态投影 |

本 skill **只调度**，不手写计算逻辑；score 计算必须走 `data/pipeline/sources/factor_standard/cli.py`，由其内部调用 `FactorStandardPipeline` 与 `FactorRunner`。回测只在显式 `backtest` / `backtest-all` 阶段调用 `quant_core.factor.backtest`。

## 入口命令

始终在项目根目录使用 venv：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli <command> [args...]
```

不要直接改 `.data/state_index.sqlite`，不要手写 `.data/factor/result/...`，不要手动删改 `analysis_*` 目录来伪造状态。

### Windows 内部 AI score 交接包

当内部 AI 因子以 `Z:\data\Factor\<factor_name>\data\<date>.csv` 逐日落地、需要从 Windows 机器回传时，使用 standalone 脚本：

```powershell
py export_internal_ai_scores.py --dry-run
py export_internal_ai_scores.py --output D:\handoff\internal_ai_factor_scores.zip --verify
```

脚本源文件位于 `agent/skills/data/factor-standard/scripts/export_internal_ai_scores.py`，复制到 Windows 任意目录即可运行，不依赖 AQH、pandas 或第三方包。当前清单以用户于 2026-08-18 下载确认的 29 个合法因子为准，要求全部存在且至少有一个 CSV；包内 `manifest.json` 记录精确因子名、日期覆盖、逐文件大小与 SHA-256。`--allow-missing` 只能由用户明确接受不完整交接时使用。

该脚本只生成数据交接包，不直接写 `.data/factor/result`。回传后使用同目录导入器分两步处理：

```bash
.venv/bin/python3 agent/skills/data/factor-standard/scripts/import_internal_ai_scores.py \
  prepare /path/to/internal_ai_factor_scores.zip
.venv/bin/python3 agent/skills/data/factor-standard/scripts/import_internal_ai_scores.py \
  install logs/runs/internal_ai_score_import_<ts>/import_plan.json --sync-lifecycle
```

`prepare` 会核对 ZIP 成员、manifest 计数、逐文件大小/SHA-256、CSV 字段、日期唯一性、代码轴和数值类型，再在 `logs/runs` 生成逐因子 date×symbol Parquet。股票轴中低于 0.1% 的历史非标准代码会原样保留并显式写入 `non_stock_symbols` 审计字段（域成员交集会自然排除），超过阈值或完全没有有效 A 股代码则 fail closed。`install` 只通过 `FactorStandardPipeline.seed_factor_from_score()` 写 standard result；包内存在尚未 standardize 的因子时会在写入前失败，须先走 `/auto-factor-replicate:standard --origin third_party_score` 建立代码事实源。`--sync-lifecycle` 表示以本包为当前合法 internal AI 全集：包内实体设为 registered，其他 `INTERNAL_AI_*` 实体设为 retired；必须有用户明确的池变更指令才可使用。

## 调度决策表

| 用户意图 | 先做 | CLI |
|---|---|---|
| 看有哪些标准因子 | 只读查询 | `list` |
| 看单因子 cache/日期/大小 | 只读查询 | `status FACTOR_CODE` |
| 看标准化状态投影 | 只读查询 | `state FACTOR_CODE` 或 `state-summary` |
| 看下一次更新计划 | 只读查询 | `plan FACTOR_CODE` 或 `plan-all` |
| 新 standard 因子首次落 cache | 先 `state/status` 确认未初始化 | `init FACTOR_CODE` |
| 已有 score cache 增量更新 | 先 `plan FACTOR_CODE` | `update FACTOR_CODE` |
| 每日/批量维护所有因子 | 先 `plan-all` | `update-all [-j N]` |
| 只刷新回测与图表 | 确认 `score.parquet` 已存在 | `backtest FACTOR_CODE` |
| matrix 更新后查影响面 | 输入 matrix field/name | `affected-by-matrix FIELD...` |
| score cache 已有但 StateIndex 运行记录缺失 | 先 `status/state` 验证 | `repair-registry FACTOR_CODE` |
| 模型类因子缺权重/需训练计划 | 先看普通 `plan` | `plan-model FACTOR_CODE [--write]` |
| 全池数据水位/缺口体检 (批量更新后必跑) | 只读查询 | `watermark [--json]` |

## 增量水位语义 (2026-06-12 起)

`plan/update/update-all/watermark` 的 `dependency_end` 统一为**轻量可见性边界**：

- 每个依赖 matrix 的边界 = `max(ann_date)` (公告可见日)，只读 parquet 索引并做进程级缓存，
  不加载矩阵数据本体。财务 PIT 矩阵不再被报告期 (biz_date) 截断 —— 季报间隙照常推进日度 as-of 值。
- 因子 `dependency_end` = 所有常规依赖边界的 `min`；依赖边界离散超过 5 天时按 Dependency
  稀疏标志 (sparse_ffill / as_industry_dummy / calendar_fill_value) 剔除低频快照依赖再取 min。
- **原表空档核验 (2026-12-03)**: 离散超 5 天后仍落后的**低频原表直译字段** (声明式类、OTV、
  频率为季报/年报/半年报/事件、loader 只保留该字段非空行) 只存非空行, 无人披露该科目时水位会停住
  (例: idoa 的「短期债务」10-27 后原表 7,916 条资产负债表公告全空, 曾把 idoa 卡在 10-27)。
  此时只读原表的公告日列 + 该字段列: 字段水位之后到原表最新公告日之间**无任何非空值** → 水位抬到
  原表最新公告日; **有非空值** → matrix 确实没更新, 保持卡住 (需 `matrix update`)。不参考同源兄弟
  matrix 水位 (兄弟更新过 ≠ 本字段更新过)。日频字段一律不适用。抬升明细写进 plan 的 reason。
- 任一依赖 matrix 缺失 → `blocked` + 缺失清单，**绝不 fallback 到 today()** 伪造水位。
- StateIndex 运行记录缺失但 score.parquet 存在 → plan 自动执行 repair-registry 后继续增量，
  不再静默 fallback 全量 init。
- 计划区间内无新交易日 (跨周末/假日窄增量) → `skipped`，不算失败。

`watermark` 分类: `at_watermark` (达到依赖水位且依赖在全市场最新交易日) / `data_bounded`
(达到依赖水位但依赖数据自身落后, 如上游 raw 停更) / `lagging` (待增量) / `blocked` / `no_cache`；
并对日频 score 检测近 60 个交易日内的日期缺口 (`recent_gaps`)。

## 每日定时维护 (deterministic, 无需 LLM)

```bash
bin/factor_daily_maintenance.sh        # matrix 巡检重建 → update-all (score-only 默认) → watermark → StateIndex 摘要
AQH_FACTOR_MAINT_JOBS=4 bin/factor_daily_maintenance.sh   # 因子层并行 4 进程
```

- 前置: raw 已由各源 skill/人工更新 (脚本不拉 raw, 边界同 `/auto-data` §血缘更新流程 data-pipeline-update)。
- crontab 示例: `30 21 * * 1-5 /Users/panyue/Projects/AlchemistQuantHub/bin/factor_daily_maintenance.sh`
- 产物: `logs/runs/factor_daily_maintenance_<ts>.log` + `factor_watermark_<ts>.json`；
  watermark JSON 中 lagging/blocked/gap 项由晨间会话分诊，不在脚本内自动绕过。

## 标准流程

### 1. 查询与计划

所有写操作前先查询状态：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli state-summary
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli plan FACTOR_CODE
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli status FACTOR_CODE
```

判断：
- `next_action=init`：走首次初始化。
- `next_action=update`：走增量更新。
- `requires_training` / `blocked`：不要静默训练，先展示 `plan-model` 结果给用户。
- `failed`：展示错误与上游依赖，不改参数绕过。

### 2. 初始化单因子

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli init FACTOR_CODE
```

常用参数：

| 参数 | 使用条件 |
|---|---|
| `--start YYYY-MM-DD --end YYYY-MM-DD` | 用户明确要求按某段历史窗口初始化 |
| `--force` | 覆盖已有 score cache，必须先向用户确认 |
| `--skip-backtest` | 兼容旧脚本；当前数据维护默认已只补 score、不刷新 analysis |
| `--with-backtest` | 显式要求在 score 更新后同步刷新 analysis；普通数据维护禁止使用 |
| `--backtest-period N --backtest-groups N` | 用户明确要求非默认评估口径 |
| `--artifact COMMAND:VALUE` | 模型类因子 `factor.py` 顶部注释或用户明确给出 artifact 语义 |

默认不传 `--time-strategy spec`。本 pipeline 不读取 `SPEC.md`；若需要研报窗口，必须由上游 skill 或用户给出显式 `--start/--end`。

### 3. 增量更新

单因子：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli update FACTOR_CODE
```

批量：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli update-all
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli update-all -j 4
```

数据维护链直接使用 `init/update/update-all` 即为 score-only。只有用户明确要求时，才可用 `backtest/backtest-all` 或 `--with-backtest` 刷新回测派生产物。`update-all -j` 只在 CLI 的拓扑层内并行；并行数未由用户指定时，保守使用串行，不要为了提速擅自开大。

### 4. 回测与图表刷新

仅基于已有 score cache 派生标准回测：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli backtest FACTOR_CODE
```

扩容后的默认网格会按 `all_market/000985.XSHG/932000.INDX/000852.XSHG/000906.XSHG/000905.XSHG/000300.XSHG/000016.XSHG/000510.XSHG`
× `raw/neutralized` × `5D/10D/20D` 生成产物。需要缩小范围时显式传:
调用侧 universe key 仍是 RiceQuant 指数代码；当前默认 membership 事实源回切到 GILD `cn_eq_index_members`。
`all_market` 相对收益默认使用 `wind_cn_eq_index_1d_s_dq_close`；指数池相对收益默认使用 `ricequant_cn_eq_index_quote_1d_close` 中的对应指数列。
默认固定首个可用调仓起点；如需多起点交错平均，显式加 `--fuzzy-rebalance-start`。

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli backtest FACTOR_CODE \
  --pools all_market,000852.XSHG,000300.XSHG \
  --preprocess-modes raw,neutralized \
  --backtest-periods 5,10,20
```

若要输出 CNE5 风格相关性，必须先把 Barra 暴露转成 matrix，再通过 `--barra-fields` 传 matrix 名；skill 不直接读 `.data/raw/mkt`。

默认评估层只处理回测口径，不改变 `score.parquet`：剔除不可交易 / ST / 停牌 /
上市未满 60 天样本，做 3σ 去极值和 `rank_pct` 标准化；`raw` 分支不做中性化，
`neutralized` 分支额外做行业 PIT + 市值中性化。只有用户明确要求临时改评估口径时才传：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli backtest FACTOR_CODE \
  --backtest-standardize rank_pct \
  --backtest-winsorize-sigma 3 \
  --neutralize-industry --industry-scheme sw
```

全因子批量刷新走并行入口；`--force` 只覆盖 `analysis` 回测派生产物，不重算 factor score：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli backtest-all -j 4 --force --no-png
```

### 5. matrix 影响反查

matrix 更新后，先查影响面再更新：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli affected-by-matrix MATRIX_FIELD
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli affected-by-matrix MATRIX_FIELD --direct-only
```

若返回多个下游因子，按 CLI 的 `plan-all` 拓扑顺序或逐个 `plan/update` 执行；不要手写依赖排序。

### 6. 模型类因子 artifact

模型类 standard factor 可能通过 `BaseFactor.handle_artifacts(request)` 接收 artifact 指令：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli plan-model FACTOR_CODE
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli plan-model FACTOR_CODE --write
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli update FACTOR_CODE --artifact infer:2026
```

规则：
- `--artifact COMMAND:VALUE` 语义必须来自 factor.py 顶部注释、模型计划或用户明确指令。
- 若计划显示缺 checkpoint，先报告训练计划；不要在 update/init 中隐式冷启动训练。
- 若 hook 返回 `skip_score=True`，只汇报 artifact 结果与状态，不声称 score 已刷新。

## Align 与收尾

每次 `init/update/update-all/backtest/repair-registry` 之后必须做轻量 align：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli status FACTOR_CODE
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli state FACTOR_CODE
```

批量 score 更新 (`update-all` / 每日维护链) 之后必须跑全池水位体检并解释每一类非 at_watermark 项：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli watermark
```

验收重点：
- `score.parquet` 存在，日期范围符合计划。
- `meta.md` 已更新。
- `analysis/<pool>/<raw|neutralized>/rebalance_{h}d/` 只在本次显式回测时检查；score-only 更新不得把 analysis 缺失视为失败。
  默认 20 组位于 `analysis/`; 5/10 组等非默认分组位于 `analysis_<groups>g/`。
- `state` 中的 `next_action`、阻塞原因和运行记录与本次结果一致。
- 批量任务需要汇总 done / skipped / failed，并把 failed 的错误逐项列出。

当本次触发来自上游 matrix/raw 更新时，若发现 matrix 元数据或 raw 注册不一致，再路由 `/auto-data:align` 与 `/auto-data:dq`。标准因子 score cache 本身不当作 matrix 直接做 raw/matrix 对齐。

## ASK 触发点

| 场景 | 必须问用户的业务决策 |
|---|---|
| 需要 `--force` 覆盖已有 cache 或回测产物 | 是否覆盖，是否保留旧产物备份 |
| 数据缺失、matrix 越界、窗口不足导致 init/update 失败 | 按 AGENTS.md 数据妥协流程询问：修数据 / 改区间 / 改参数 |
| 用户未指定批量并行数但任务很重 | 是否并行，以及并行数 |
| 回测层要 winsorize/standardize/neutralize | 是否确认这是评估层处理，不改变 factor.py 公式 |
| 模型类因子需要训练 checkpoint | 是否先生成/执行训练计划，还是暂缓该因子 |
| artifact 指令不清楚 | 询问 command/value 语义，不猜 |
| `repair-registry` 会重写已有运行记录 | 是否执行修复 |

数据问题尤其不能用缩短窗口、跳过字段、改 backtest_start、关闭过滤器等方式静默绕过。若用户选择改区间或改参数，必须在汇报中标明这是数据妥协，待上游数据修复后回滚。

## 输出汇报格式

运行 CLI 后，用中文汇报高信号结果：

```text
FACTOR_CODE:
- action: init/update/backtest/status
- status: done/skipped/failed/requires_training/blocked
- score: path + date range + shape
- analysis: score-only 时填 skipped_by_request；显式 backtest 时填 analysis 是否刷新
- next_action: state 投影
- follow-up: 需要用户判断的问题或下一步
```

不要把完整 JSON 原样贴满屏；保留关键字段，必要时说明原始 JSON 来自 CLI stdout。

## Claude / Codex 双环境

本文件是唯一 canonical skill：
- Claude 通过 `agent/plugins/common/auto-data/skills/factor-standard` 软链读取。
- Codex 通过 `agent/plugins/common/auto-data/codex-skills/factor-standard/SKILL.md` wrapper 跳转到本文件。
- 新增或修改本 skill 后运行 `.venv/bin/python3 bin/sync_agent_context.py` 生成双环境发现面；不要手工维护 wrapper 里的业务逻辑。
