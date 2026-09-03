# Plugin: auto-data

## 用途

数据模块编排插件 — 路由用户意图到 9 源 skill + 4 数据 skill + 5 Gangtise SaaS skill, 编排三步飞轮 (forward → align → backward)。

## 结构

```
auto-data/
├── README.md             本文档
├── commands/data.md      /data 主入口指令 + 路由表 + 血缘更新流程 (data-pipeline-update 内联)
├── scripts/              血缘更新流程 deterministic 引擎 (lineage_scan / plan_matrix_updates / run_matrix_updates / audit_raw_registry_alignment)
├── references/           update-plan-contract.md (血缘更新 plan 机读字段)
└── marketplace.json      Claude/Codex 自动发现 (含 skills 清单 + quant_core 依赖)
```

## skill 清单 (18 个)

**9 源 skill** (在 `agent/skills/data/<source>/`, 物理迁自 AAQ skills/):
- `gild` — 聚源 JYDB 本地落库
- `ricequant` — 米筐 RQData API
- `fmp` — Financial Modeling Prep 全球行情 / 财报 / 新闻 / 宏观 REST API 与官方远程 MCP
- `crsp` — 通过 WRDS PostgreSQL 访问 CRSP CIZ 2.0 美股历史证券、行情、复权、公司行为与退市数据
- `ifind` — 同花顺 iFinD API
- `wind` — Wind 资讯
- `mysteel` — 钢联商品
- `gogoal` — 朝阳永续
- `mkt` — 内部 MKT Oracle 库

**4 数据 skill** (在 `agent/skills/data/`):
- `matrix` — matrix 增删改查与审计总入口 (包装 `quant_core.data.matrix`)
- `factor-standard` — 标准因子 score cache / 标准回测 / 状态维护调度 (包装 data/pipeline/sources/factor_standard CLI)
- `align` — 三方对齐审计 (物理迁自 AAQ data-align, 接 quant_core.data.align)
- `dq` — 数据质量检查 (物理迁自 AAQ data-dq, 接 quant_core.data.dq)

> **血缘更新流程 (data-pipeline-update)** — raw 更新后按血缘规划 matrix → factor → strategy 全局增量更新, 已从独立 skill 内联为 `commands/data.md` 的子流程 (2026-07-08), deterministic 引擎脚本落 `scripts/`。见 `commands/data.md` §血缘更新流程。

**5 Gangtise SaaS skill** (在 `agent/skills/data/gangtise-*/`, 外部 Open API 旁路; 需 `GTS_ACCESS_KEY`/`GTS_SECRET_KEY` 或 `scripts/.authorization`):
- `gangtise-data` — 结构化量化数据 (日K/资金流/财务三表/主营/行业指标/估值分位/题材成分)
- `gangtise-file` — 文件中心检索定位 (研报/公告/纪要) + 按 ID 下载
- `gangtise-kb` — 内部知识库向量检索 (读研报/纪要内容片段)
- `gangtise-agent` — Agent 投研文本 (一页通/投资逻辑/同业对比/绩点评/主题/热点/线索)
- `gangtise-private` — 终端个人私域 (自选股池/微信群消息/会议/录音速记/AI 云盘, 仅本人)

**Gangtise 落点 (AQH 补丁, 绝不落 workspace)** — 上游 skill 原将产物写 `<agent>/workspace/gangtise/`, 已由各 `scripts/utils.py` 的 AQH 补丁重定向到数据池:
- `gangtise-data` → `.data/raw/gangtise/`
- `gangtise-file` → `.data/literature/gangtise/`
- `gangtise-kb` / `gangtise-agent` / `gangtise-private` → `.data/cache/gangtise_<skill>/` (暂存, 家目录待用到时再定)

> ⚠️ **补丁维护**: 落点重定向是改写第三方脚本 `utils.py` 中 `gangtise_workspace_path` 的解析块 (原逻辑向上找 `skills` 目录拼 `workspace/gangtise`)。若从 SKILL.md `latestVersionUrl` 更新覆盖了 `utils.py`, **必须重新套用该补丁** (root 探测 `CLAUDE.md`+`.data` → 拼数据池子路径)。
> ⚠️ gangtise-data 虽落 `.data/raw/`, 但尚未做 raw 源注册 (无 README/FIELD_INDEX/registry/matrix 契约), 属即席查询产物; 若要供因子/策略消费, 仍须按 P3 补齐 raw → matrix, 不能直接消费。

## 数据三层 + skill 串联 (P3)

```
.data/raw/  ← 9 源 skill (forward 拉数据)
   ↓ matrix (raw → matrix 5 形态转换)
.data/matrix/  ← matrix (检索/提取/更新/反查/视图) + 血缘更新流程 (data-pipeline-update, /data 内联)
   ↓ factor/strategy 调 quant_core 算法
.data/cache/  ← factor-standard / FactorRunner / CacheWriter 自动落地

横向: align (三方对齐) + dq (质量审计) 周期性巡检
```

## 三步飞轮 (P7) skill 矩阵 (本插件)

| 阶段 | skill |
|---|---|
| forward | 9 源 skill (拉 raw) + matrix (raw → matrix) + 血缘更新流程 (data-pipeline-update, /data 内联, raw 更新后全链路调度) + factor-standard (standard factor cache/update/backtest) |
| align | align (一致性) + dq (质量) |
| backward | matrix.update (增量) + factor-standard affected/status 投影 + regenerate_md_alternatives (修复) |

详见 `commands/data.md` 路由表 + 各 skill 的 `SKILL.md`。

## 与 quant_core 的依赖

本插件不直接实现, 全部走 quant_core:
- `quant_core.data.matrix` (MatrixAdapter / MatrixBuilder / MatrixUpdater / MatrixAuditor / delete_matrix)
- `quant_core.data.adapter` (底层 form handlers / raw_to_matrix / catalog implementation)
- `quant_core.data.raw_layer` (RawSpec / ParquetPartitionLoader / RawCatalog)
- `quant_core.data.dq` (full_check / incremental_check / DQReport)
- `quant_core.data.align` (audit / regenerate_md_alternatives)
- `quant_core.data.views` (OOTV / OTTV / OTIV / PointInTimeView)
- `quant_core.data.field_registry` (DataFieldSpec / 主备路由)
- `quant_core.factor` + `quant_core.strategy` + `quant_core.state_index` (standard factor/strategy cache / 状态投影)

## 状态

- ✅ M1.5b: 4 数据 skill + 9 源 skill 物理迁移 + P11 改造 + plugin 编排完成
- ⬜ M2: skill 内部 scripts 完整化 + 跨 plugin 联动 + dq/align 真实数据校准
- ⬜ M3+: gateway 接入异步任务队列
