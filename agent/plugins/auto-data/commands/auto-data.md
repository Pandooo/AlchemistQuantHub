---
name: auto-data
description: "数据知识与标准化规则编排总控入口。包含两大职责：① 各数据源查询与字典（gild/gogoal/ricequant/ifind/fmp/crsp/wind/mysteel/mkt/gangtise-*）；② 数据标准化与质检规则（matrix/pool/feature/align/dq）。云上盘点与落地位置归 auto-aliyun（aliyun-data-ops/aliyun-data-build）。触发词：/auto-data、数据字典、数据标准化规则、matrix、pool、feature"
---

# /auto-data — auto-data 主入口

## 前言：两大职责与权责边界

`auto-data` 只承担两项核心职责：
1. **具体数据怎么查**：`gild` / `gogoal` / `ricequant` / `ifind` / `fmp` / `crsp` / `wind` / `mysteel` / `mkt` + 5 个 Gangtise SaaS skill 的字段字典、口径与查询方式；
2. **数据怎么标准化与质检**：[[agent/skills/data/matrix/SKILL.md|matrix]]、[[agent/skills/data/pool/SKILL.md|pool]]、[[agent/skills/data/feature/SKILL.md|feature]] 的命名/Schema/PIT 构建规则，以及 [[agent/skills/data/align/SKILL.md|align]] / [[agent/skills/data/dq/SKILL.md|dq]] 质量校验。

> **与 `auto-aliyun` 的权责边界**：
> - 云上全域盘点（`public` / `private` / PolarDB / `public/data`）→ [[agent/skills/aliyun/aliyun-data-ops/SKILL.md|aliyun-data-ops]]；
> - 云上落地位置（`/lakebase/<user>/private/{matrix,pools,features}/`，废弃 `private/raw/`）与直连构建执行 → [[agent/skills/aliyun/aliyun-data-build/SKILL.md|aliyun-data-build]]；
> - 成熟产物提交与标准因子增量更新（原 `factor-standard` 已并入）→ [[agent/skills/aliyun/aliyun-submit/SKILL.md|aliyun-submit]]（由用户显式调度）；
> - 本地 `.data/raw/` 与 `data/pipeline/` 仍保留承接 `ricequant` / `ifind` / `fmp` 等 API 类数据源。

**调用方式**:

```
/auto-data <subcommand> [args...]
/auto-data:<skill_name> [args...]    # 直接路由到某个查询类或标准化规则 skill
```

### 三步飞轮 (P7)

| 阶段 | 含义 | 本模块落点 |
|---|---|---|
| forward | 查字典/拉取本地 API raw + 按规则构建标准数据 | 9 源 skill + `matrix` / `pool` / `feature`（云上落点衔接 `aliyun-data-build`） |
| align | 对照契约 / 一致性 / 质量校验 | `align` (三方对齐) + `dq` (质量检查) |
| backward | 修复 / 索引重建 / 状态投影 | `matrix` 重建 + `StateIndex rebuild` |

---

## 1. 流程

四条流程按场景选择: 一般数据需求走 §1.1; 全生命周期看 §1.2; raw 更新后的全链路增量走 §1.3; 授权网络导出包搬回走 §1.4。

### 1.1 数据使用流程 (云上优先 + P3 分层)

```
任何数据需求:
1. 【云上优先】先经 /auto-aliyun:aliyun-data-ops 盘点 /lakebase/public/ → /lakebase/<user>/private/{matrix,pools,features}/（有需要再查 factors/strategies）
2. 云上无可用标准数据 → 查 PolarDB（配合 gild/gogoal 字典）与 /lakebase/public/data/，按 /auto-data 的 matrix/pool/feature 规则，经 /auto-aliyun:aliyun-data-build 直连构建到 private/{matrix,pools,features}/
3. 【本地保留场景（ricequant/ifind/fmp/crsp 等 API 源）】优先查本地 .data/matrix → /auto-data:matrix (search 操作)；缺失时查 .data/raw → /auto-data:matrix (build 操作)；三层都没再调对应源 skill 拉 raw → 转 matrix
```

### 1.2 三步飞轮完整链路

```
[forward]
  1. 用户描述数据需求 → 云上先走 /auto-aliyun:aliyun-data-ops；本地 API 源走 /auto-data:matrix (search)
  2. 标准数据不存在 → 遵循 matrix / pool / feature 规则构建（云上走 /auto-aliyun:aliyun-data-build；本地走 /auto-data:matrix build）
  3. 仅本地 API 源 raw 也不存在 → 调对应源 skill (ricequant/ifind/fmp/crsp/...) 拉数据落 .data/raw/
  4. 本地 raw 更新后的全链路血缘维护 → §1.3 血缘更新流程规划 matrix 拓扑更新
  5. 已发布标准因子/策略增量更新（由用户显式触发）→ 路由 /auto-aliyun:aliyun-submit

[align]
  6. /auto-data:align 审计三方对齐（class ↔ md ↔ parquet，以及本地 raw README ↔ parquet）
  7. /auto-data:dq 检查 matrix 数据质量
  8. 报告写入 logs/dq_reports/<type>/<>__YYYY-MM-DD.json (dq/ 或 align/, 不落 .data)

[backward]
  9. align/dq 通过 → 更新 StateIndex / CATALOG.md / .platform/lakebase_catalog.md
  10. 失败 → 修复 (regenerate_md_alternatives / matrix 重生)
```

### 1.3 血缘更新流程 (data-pipeline-update)

> **原 `/auto-data:data-pipeline-update` skill 已内联为本子流程** (2026-07-08)。
> **触发**: `/data update-lineage <raw-or-matrix>` (见 §4.4), 或用户说 "raw 更新了 / 跑一下血缘更新 / 全链路增量"。
> **本流程的判定条件见 §2, 仪表盘见 §3, 引擎脚本见 §5, 必读事实源见 §6, ASK 点见 §7** — 遵循与 `auto-factor` 一致的条件路由 + 状态仪表盘范式。

本地 raw 更新后的 **matrix → 下游影响编排层**。只做判断、计划、调度、验收; deterministic 计算必须交给已有 runner / skill:

| 层 | 执行入口 | 本流程的职责 |
|---|---|---|
| raw | 各本地源 skill / 人工 / hook / cron | 只接收"已更新"事件和水位, **不拉 raw**（云上已废弃 `private/raw/`） |
| matrix | `/auto-data:matrix` + `MatrixBuildExecutor` | 找受影响 matrix, 决定 incremental/rebuild, 调 core executor 后验收 |
| 已提交标准因子增量 | `/auto-aliyun:aliyun-submit`（用户显式触发） | 按水位检查与增量更新（原 `factor-standard` 已并入 `aliyun-submit`） |
| strategy 影响 | `StateIndex` + strategy runner/gateway | 找受影响策略; 已有维护入口则执行, 否则产出阻塞计划 |
| align/dq | `/auto-data:align` + `/auto-data:dq` | 每轮更新后做一致性与质量检查 |

**流程图 (条件路由)**:

```
[raw 更新事件 (源 skill / 人工 / hook / cron)]
    │
    ▼
[L0] 归一化触发 → changed_raw[] / changed_matrix[]
    │   模糊/全局触发 → 先跑 scripts/lineage_scan.py 全局体检 (只读, 不写)
    │   StateIndex 过期 → python -m quant_core.state_index rebuild
    ▼
[L1] raw → matrix 影响发现 + 更新计划
    │   scripts/plan_matrix_updates.py 叠加 matrix_registry 契约
    │   判断 action: matrix_build / matrix_rebuild / noop / blocked_ask_user  (判定见 §2)
    │   执行经 /auto-data:matrix + MatrixBuildExecutor (禁在本流程复制 raw→matrix 细节)
    │   matrix .md 缺失/4 节不全 → 先路由 /auto-data:align 修元数据, 不凭名继续
    ▼
[L2] factor-derived matrix (owner 管线)  ←── 仅上游 base matrix 命中本轮更新时
    │   有标准消费者 → owner_pipeline 节点; 仅探索期消费者 → skipped_no_standard_consumer
    ▼
[L3] matrix → 已发布因子影响发现
    │   汇总受影响因子列表；需要增量更新时由用户显式路由 /auto-aliyun:aliyun-submit
    │   incremental_ready=false / requires_training → 只写计划, 不静默训练
    ▼
[L4] matrix / factor → strategy 影响发现
    │   StateIndex 依赖反查 (dep_type==matrix 命中 / factor 输入命中)
    │   有维护入口 → 执行并验收 nav/positions/meta; 否则 blocked_strategy_runner_pending
    ▼
[L5] align / dq / StateIndex 收尾
        │  matrix 有写入 → /auto-data:align (三方对齐) + /auto-data:dq incremental
        │  state_index rebuild + drift --unresolved
        ▼
    汇报高信号结果 + 阻塞项下一步 (汇报模板见 §3)
```

**边界 (禁止项)**:

- 不管理 raw 周期任务 (频率/quota/日历/抓取仍归各源 skill)。
- 不直接写 `.data/matrix`; matrix 节点执行只能经 `/auto-data:matrix` / `MatrixBuildExecutor`。
- 不自动执行成熟因子/策略提交或静默重训；标准资产增量更新统一交由用户显式调用 `/auto-aliyun:aliyun-submit`。
- 不自行降窗口、改区间、跳过字段 (遇缺失/越界按数据纪律停下问用户, 见 §7)。

### 1.4 标准本地导出包更新流程

适用场景: 用户已在授权网络导出并搬回数据包, 例如 `~/Downloads/export` 下混放 `gild_export.part*.bin`、`wind_export.part*.bin`、`gogoal_export*.part*.bin`、`mkt_export.tar.gz`。等价于 subcommand `/data update-export <received_dir>` (见 §4.4)。

**① 收件目录隔离** — 混合目录不能直接喂给所有 importer, 先按 source 隔离, 避免 importer 误拼其他源分片:

```bash
received_dir="$HOME/Downloads/export"
tmpdir=$(mktemp -d /private/tmp/aqh_raw_import.XXXXXX)
mkdir -p "$tmpdir/gild" "$tmpdir/wind" "$tmpdir/gogoal" "$tmpdir/mkt"
cp -p "$received_dir"/gild_export.part*.bin "$tmpdir/gild/"
cp -p "$received_dir"/wind_export.part*.bin "$tmpdir/wind/"
cp -p "$received_dir"/gogoal_export*.part*.bin "$tmpdir/gogoal/"
cp -p "$received_dir"/mkt_export.tar.gz "$tmpdir/mkt/"
```

某个 source 本轮没有包则跳过对应目录和命令。

**② verify-only 校验** — 先只校验 manifest / MD5 / 分片完整性, 不写 `.data/raw/`; 任一失败即停:

```bash
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py "$tmpdir/gild" --verify-only
.venv/bin/python3 agent/skills/data/wind/scripts/wind_import.py "$tmpdir/wind" --verify-only
.venv/bin/python3 agent/skills/data/gogoal/scripts/gogoal_import.py "$tmpdir/gogoal" --verify-only
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py "$tmpdir/mkt" --verify-only
```

**③ raw 导入与增量合并** — 各 importer 拼接分片、解压、校验 manifest、安装快照, 并在检测到 `incr.parquet` 时调 `*_merge_incr.py` 做 PIT 安全增量合并:

```bash
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py "$tmpdir/gild"
.venv/bin/python3 agent/skills/data/wind/scripts/wind_import.py "$tmpdir/wind"
.venv/bin/python3 agent/skills/data/gogoal/scripts/gogoal_import.py "$tmpdir/gogoal"
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py "$tmpdir/mkt"
```

**④ matrix 更新计划与执行** — raw 导入完成后进入 §1.3 血缘更新流程。先重建 StateIndex, 再生成 matrix 计划:

```bash
.venv/bin/python3 -m quant_core.state_index rebuild
.venv/bin/python3 agent/plugins/auto-data/scripts/plan_matrix_updates.py --mtime-only --json > /private/tmp/aqh_matrix_plan.json
```

执行规则:

- 只执行本轮 source 对应的 `status=planned` 且 `contract_status=auto_ready|derived_auto_ready` matrix。
- `contract_candidate`、`blocked_custom_builder`、`blocked_contract_missing` 只汇报为阻塞项, 不自动写 matrix (状态枚举见 §3)。
- 执行前必须读每个目标 `.data/matrix/<name>.md`, 确认形态、范围和已知限制。
- 执行命令使用 matrix 白名单:

```bash
.venv/bin/python3 agent/plugins/auto-data/scripts/run_matrix_updates.py --execute --matrix <matrix_name> [--matrix <matrix_name> ...]
```

**⑤ align / dq / StateIndex 收尾** — matrix 有写入时必须闭环:

```bash
.venv/bin/python3 -m quant_core.state_index rebuild
.venv/bin/python3 -m quant_core.state_index drift --unresolved
```

然后用 `quant_core.data.align.audit()` 写 `logs/dq_reports/align/align__YYYY-MM-DD.json`, 并对本轮更新的 matrix 逐个跑 `quant_core.data.dq.check(..., mode="full")` 写 `logs/dq_reports/dq/<matrix>__YYYY-MM-DD.json` (报告落 logs/ 不落 .data, 避免污染数据源)。汇报按 §3 模板 (raw 导入 source 与行数/文件数、matrix updated/blocked、align/DQ 是否有 error、阻塞项下一步补哪个契约)。

---

## 2. 判定条件

主要服务 §1.3 血缘更新流程。**中断条件** (仅以下情况停下问用户, 其余直接执行): 命中 §7 ASK 点 / 执行出错 / 用户要求停止。

**触发归一化** — 把用户输入转成两类事件:

| 触发 | 示例 | 处理 |
|---|---|---|
| raw changed | `--raw ricequant/cn_cs_price`、`--raw gild/cn_eq_stock_industry --since 2026-05-31` | 从 raw 水位 + matrix 元数据反查受影响 matrix |
| matrix changed | `--matrix ricequant_cn_eq_stock_quote_1d_close` | 从 matrix 反查 factor/strategy |

- 用户只说"raw 更新了"但没给 dataset/水位 → 先按最近修改时间扫候选 raw 目录, 让用户确认候选集。
- 用户要求"先诊断/不急着更新" → 只进只读 plan 模式 (跑 `lineage_scan.py`, 不写 matrix/cache)。

**L1 matrix action 判断表**:

| 条件 | action |
|---|---|
| matrix 不存在, 但 raw+转换契约明确 | `matrix_build` (全量首建) |
| raw 有新增水位 (任何 form) | `matrix_incremental_update` (增量, 默认) |
| schema 损坏 / 显式重置 | `matrix_rebuild` (全量, `--force`) |
| raw 水位未超过 matrix 水位 | `noop` |
| 转换契约不清楚 | `blocked_ask_user` (见 §7) |

> **stale 主判断** = 上游 raw 业务水位 (按最新市场交易日截断后的有效水位) 是否超过 matrix 业务水位。
> 文件 mtime (`--mtime-only`) 只作诊断信息, **不作 stale 主判断**; raw mtime 晚于 matrix 但业务水位未超过 → 归诊断, 不生成 L1 节点。
>
> **3 交易日 overload 窗口** (`store.OVERLOAD_WINDOW_DAYS=3`): 增量更新默认从水位前 3 个交易日起写,
> 最近 3 个交易日的日文件可覆写 (纠错数据商延迟修正), 更早的日文件物理不可变 (PIT 安全)。
> `build --force` 绕过过载窗口强制全量重建, 仅用于 schema 损坏或数据重置场景。

**L3 / L4 / 拓扑并行规则**:

- factor 用 `affected-by-matrix` 返回顺序, 不自己重排; 数据链默认 score-only, 回测/图表须用户显式触发 (`--with-backtest`)。
- 同一 matrix 不并发写; 共享同一 raw 分区且需 rebuild 的 matrix 默认串行 (用户确认后才并行)。
- strategy 必须等其 matrix 与 factor/cache 上游完成。
- 任一单元失败 → 停其下游; 其他无依赖分支可继续, 最终汇报失败闭包。
- 拓扑层: `L0 metadata_refresh → L1 matrix_build_or_update → L2 owner_pipeline → L3 factor_cache → L4 strategy_cache → L5 align_dq_stateindex`。

---

## 3. 仪表盘

**状态事实源** (P2 状态事实源): StateIndex (entity / pipeline_run 表) + `plan_matrix_updates.py` 输出的计划节点状态 + `factor_daily_maintenance.sh` 产出的 watermark JSON。**不手改** `.data/state_index.sqlite`; 状态变更走 `scanner.scan_*()` / `actions.*()`。查询命令见 §5, 判断前必读的数据事实源见 §6。

**节点状态枚举** (计划 / 执行仪表盘):

| 状态 | 含义 | 处置 |
|---|---|---|
| `planned` + `auto_ready` / `derived_auto_ready` | 有自动构建契约, 可执行 | 纳入白名单执行 |
| `contract_candidate` | 疑似可自动化但契约未补齐 | 只汇报阻塞, 需补构建契约 |
| `blocked_custom_builder` | 需专用 builder | 只汇报阻塞, 路由 owner 补 BaseMatrix 类 |
| `blocked_contract_missing` | 无 raw→matrix 契约 | 只汇报阻塞, 路由 /auto-data:matrix 补契约 |
| `skipped_no_standard_consumer` | derived 只有 research 消费者 | 跳过, 记录 |
| `blocked_strategy_runner_pending` | 策略仅注册 StateIndex, 无增量维护入口 | 输出待执行清单, 不手写 cache |
| `requires_training` / `incremental_ready=false` | 模型类 factor 需训练/补 artifact | 只写计划, 不静默训练; 问用户 (见 §7) |

**输出格式 (汇报模板)** — 用中文汇报高信号结果:

```text
血缘更新流程:
- trigger: raw/matrix + 水位
- scan: ok/stale/metadata 数量, top raw fanout, 元数据问题
- matrix: updated/skipped/blocked 数量, 列出失败项
- factor: affected/updated/blocked 数量, 列出 requires_training
- strategy: affected/updated/blocked 数量, 说明当前是否有维护入口
- align/dq: PASS/WARN/FAIL + 报告路径
- next: 需要用户判断的问题
```

---

## 4. skill 路由

### 4.1 源 skill (forward — 拉 raw)

| 入口 | 用途 | raw 落点 |
|---|---|---|
| `/auto-data:gild` | 聚源 JYDB 本地落库运维 (用户授权网络手动搬运) | `.data/raw/gild/` |
| `/auto-data:ricequant` | 米筐 RQData API 拉数 (配额管控) | `.data/raw/ricequant/` |
| `/auto-data:fmp` | Financial Modeling Prep 全球行情 / 财报 / 新闻 / 宏观 REST API 与官方远程 MCP; 即席查询可预览, 正式消费须 raw → matrix | `.data/raw/fmp/` |
| `/auto-data:crsp` | WRDS PostgreSQL只读访问CRSP CIZ 2.0；先做MFA/schema指纹门，再落全量证券、行情、复权、公司行为与退市raw | `.data/raw/crsp/` |
| `/auto-data:ifind` | 同花顺 iFinD API (禁止猜指标名) | `.data/raw/ifind/` |
| `/auto-data:wind` | Wind 资讯 (慎用, 配额昂贵) | `.data/raw/wind/` |
| `/auto-data:mysteel` | 钢联商品 (现货/基差/利润/库存) | `.data/raw/mysteel/` |
| `/auto-data:gogoal` | 朝阳永续 (高财经一致预测) | `.data/raw/gogoal/` |
| `/auto-data:mkt` | 内部 MKT Oracle 库 (Barra/一致预期等) | `.data/raw/mkt/` |
| `/auto-data:ugreen` | 绿联 NAS 内网私有数据池 (level2 归档 + 其衍生因子 parquet); SMB 挂载 + symlink 接入, 含内网可达性诊断与自动复链 | `.data/raw/ugreen/` (derived, 正式 raw 源) + `.data/raw/level2_xianyu/` (7z 归档, 不转 matrix) |
| `/auto-data:tinysoft` | 天软 TinySoft — pyTSL 历史取数 (2014 起 L2 逐笔/快照/最优价50) + NATS 盘中推送; L2 撤单指标已封装 (撤单率分子分母直接给) | `.data/raw/tinysoft/` |

### 4.2 核心数据标准化与质检 skill (forward + align + backward 链路)

| 入口 | 用途 | 阶段 |
|---|---|---|
| `/auto-data:matrix` | matrix 层规则与本地管理总入口 — routes/list/inspect/get/build/stale/delete/audit/catalog-rebuild（云上落盘见 [[agent/skills/aliyun/aliyun-data-build/SKILL.md\|aliyun-data-build]]） | forward / lookup |
| `/auto-data:pool` | 股票池 / 研究域（Pools）标准化构建规则（全 A `ALL`、PIT 成分回放、过滤规则；云上落 `/lakebase/<user>/private/pools/`） | forward |
| `/auto-data:feature` | 特征数据集与离线张量包（Features）构建规则（全 A 统一构建不区分 pool；云上落 `/lakebase/<user>/private/features/`） | forward |
| `/auto-data:align` | matrix 三方对齐 (class↔md↔parquet) + raw README↔parquet 质检 | align |
| `/auto-data:dq` | 数据质量检查 (full/incremental) | align |

> - **血缘更新流程 (data-pipeline-update) 不是独立 skill** — 本地 raw 更新后 matrix 血缘增量已内联为 §1.3 子流程，deterministic 引擎脚本见 §5。
> - **原 `/auto-data:factor-standard` 已并入 `/auto-aliyun:aliyun-submit`**，成熟因子/策略/数据提交与增量更新由用户显式调度。

### 4.3 外部 SaaS 投研数据 skill (旁路 — 直接产出可读产物, 不落 raw/matrix)

> Gangtise 系走 Gangtise Open API (`open.gangtise.com` / `openapi.gangtise.com`), 需配置 `GTS_ACCESS_KEY` / `GTS_SECRET_KEY` (或各 skill `scripts/.authorization`, 已 gitignore)。**产物已重定向到数据池, 绝不落 workspace** (各 skill `scripts/utils.py` 经 AQH 补丁改写 `gangtise_workspace_path`):
> - `gangtise-data` → `.data/raw/gangtise/<method>/` (CSV; 题材为 Markdown)
> - `gangtise-file` → `.data/literature/gangtise/`
> - `gangtise-kb` / `gangtise-agent` / `gangtise-private` → `.data/cache/gangtise_<skill>/` (暂存, 家目录待用到时再定)
>
> ⚠ gangtise-data 虽落 `.data/raw/`, 但**尚未做 raw 源注册** (无 README/FIELD_INDEX/registry/matrix 契约), 属按标的的即席查询产物; **若要供因子/策略消费, 仍须按 P3 补齐 raw → matrix 落地, 不能直接消费**。

| 入口 | 用途 | 产物 |
|---|---|---|
| `/auto-data:gangtise-data` | 结构化量化数据: 日K/资金流/财务三表/主营构成/行业指标/估值分位/题材成分股 (证券解析已内嵌) | CSV (题材为 Markdown) |
| `/auto-data:gangtise-file` | 文件中心定位: 研报/公告/纪要等按类型检索 + 按 ID 下载 | 文件 ID / 元数据 + 下载件 |
| `/auto-data:gangtise-kb` | 内部知识库向量检索, 返回高相关研报/纪要片段 (读内容, 非定位) | 片段文本 |
| `/auto-data:gangtise-agent` | Agent 投研文本: 一页通/投资逻辑/同业对比/绩点评/主题跟踪/热点/线索列表 | Markdown |
| `/auto-data:gangtise-private` | 终端个人私域: 自选股池/微信群消息/我的会议/录音速记/AI 云盘 (仅本人授权数据) | CSV / Markdown |

### 4.4 subcommand 别名 (常用)

| 别名 | 等价 |
|---|---|
| `/data ls` | `/auto-data:matrix` (search 操作: `MatrixCatalog.list_by_*`) |
| `/data find <query>` | `/auto-data:matrix` (search 操作: `MatrixCatalog.suggest`) |
| `/data check <name>` | `/auto-data:dq full <name>` |
| `/data audit` | `/auto-data:align` |
| `/data update-lineage <raw-or-matrix>` | §1.3 血缘更新流程: `scripts/plan_matrix_updates.py` (plan) → `scripts/run_matrix_updates.py --execute` (run), 见 §5 |
| `/data update-export <received_dir>` | §1.4 标准本地导出包更新: source import → raw 水位确认 → auto-ready matrix 更新 → align/dq |

---

## 5. 脚本路由

§1.3 血缘更新流程的 deterministic 引擎, 落 `agent/plugins/auto-data/scripts/` (随 plugin 分发, 非 skill):

| 脚本 | 作用 | 写? |
|---|---|---|
| `scripts/lineage_scan.py` | raw/matrix 血缘 + 水位扫描 (stale 主判断) | 只读 |
| `scripts/plan_matrix_updates.py` | 叠加 matrix_registry 契约, 输出可执行/候选/阻塞节点 (带 `loader / fields_spec / md_meta` 供 run) | 只读 |
| `scripts/run_matrix_updates.py` | 按白名单执行 auto_ready matrix 节点 (经 `MatrixBuildExecutor`) | 写 matrix |
| `scripts/audit_raw_registry_alignment.py` | raw README matrix_schema ↔ raw→matrix registry 对齐审计 | 只读 |

**只读体检 / 计划 / 状态查询命令**:

```bash
# 全局血缘体检 (stale / 元数据治理问题, 不写)
.venv/bin/python3 agent/plugins/auto-data/scripts/lineage_scan.py --top 30
.venv/bin/python3 agent/plugins/auto-data/scripts/lineage_scan.py --json
# 叠加构建契约, 输出哪些 matrix 可自动构建/仅候选/需专用 builder
.venv/bin/python3 agent/plugins/auto-data/scripts/plan_matrix_updates.py --top 30
# raw README matrix_schema 与 registry 对齐审计 (只读)
.venv/bin/python3 agent/plugins/auto-data/scripts/audit_raw_registry_alignment.py --top 30
# StateIndex 摘要 + drift
.venv/bin/python3 -m quant_core.state_index summary
.venv/bin/python3 -m quant_core.state_index drift --unresolved
```

> - `lineage_scan.py` 只读 `.data/matrix/*.md` + matrix/raw 水位; 不触发 MatrixBuilder / strategy runner。
> - `run_matrix_updates.py` 是本地每日例行链入口, 由 `bin/factor_daily_maintenance.sh` 调用。
> - 完整机器可读 plan 字段见 [`references/update-plan-contract.md`](../references/update-plan-contract.md)。

---

## 6. 事实源 (先读再判断)

判断/消费任何数据前必读的事实源 (目录纪律 + P2/P3):

| 目的 | 读取方式 |
|---|---|
| 云上全域盘点 | 先跑 `/auto-aliyun:aliyun-data-ops` 并读 `.platform/lakebase_catalog.md` |
| 本地 raw 是否有字段/水位 | 先 `grep .data/raw/<source>/FIELD_INDEX.md`, 再读对应 raw README (单表无 ≠ 全库无) |
| raw 注册与 cache_dir | 统一状态库 `raw_registry` 表 (`quant_core.state_index.query`; registry yaml 已退役) |
| matrix 血缘和限制 | 读每个候选 `matrix/<name>.md` (4 节强制) |
| 已发布因子/策略依赖与更新 | `StateIndex` 依赖反查；更新操作路由 `/auto-aliyun:aliyun-submit` |
| matrix 构建可执行性 | `.data/matrix_registry/` (settings `paths.matrix_registry`, 分片聚合) |

> **两个事实源 (P2)**: 代码事实源 = factor.py / strategy.py / matrix 类; 状态事实源 = StateIndex + watermark (维护与查询见 §3 仪表盘 / §5 脚本路由)。

---

## 7. ASK 触发点

命中以下场景必须 `AskUserQuestion` 停下, 不 agent 自决:

| 场景 | 必须问 |
|---|---|
| raw→matrix 血缘无法唯一确定 | 让用户在候选 matrix / 新建 matrix / 跳过之间选 |
| 需要覆盖已有 matrix 或 cache | 是否覆盖, 是否备份旧产物 |
| 数据缺失、窗口不足、matrix 越界 | 修数据 / 改区间 / 改参数, 默认推荐修数据 (P13 数据妥协流程, 禁 agent 自决) |
| 批量任务很重且用户未给 `-j` | 是否并行, 以及并行数 |
| 模型类 factor 需要 checkpoint | 先训练/补 artifact 还是暂缓该 factor |
| strategy 更新入口缺失 | 只输出阻塞计划, 还是转入策略标准维护流程 |

---

## 附: 当前定位（2026-12）

- **双职责收口**：数据源查询字典（`gild` / `gogoal` / `ricequant` / `ifind` / `fmp` / `crsp` / `wind` / `mysteel` / `mkt` / `gangtise-*`）+ 标准化与质检规则（`matrix` / `pool` / `feature` / `align` / `dq`），与 `auto-aliyun`（`aliyun-data-ops` / `aliyun-data-build` / `aliyun-submit`）双向互链协同。
- **跨插件联动**：配合 `auto-factor` / `auto-strategy` 支撑研究数据契约与云上构建。
