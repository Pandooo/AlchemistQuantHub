# /data — auto-data 主入口

## 用途

数据模块的统一入口, 路由到 7 源 skill + 5 数据 skill, 编排 forward / align / backward 三步飞轮。

## 触发

```
/data <subcommand> [args...]
/auto-data:<skill_name> [args...]    # 直接路由到 skill
```

## skill 路由表

### 源 skill (forward — 拉 raw)

| 入口 | 用途 | raw 落点 |
|---|---|---|
| `/auto-data:gild` | 聚源 JYDB 本地落库运维 (用户授权网络手动搬运) | `.data/raw/gild/` |
| `/auto-data:ricequant` | 米筐 RQData API 拉数 (配额管控) | `.data/raw/ricequant/` |
| `/auto-data:ifind` | 同花顺 iFinD API (禁止猜指标名) | `.data/raw/ifind/` |
| `/auto-data:wind` | Wind 资讯 (慎用, 配额昂贵) | `.data/raw/wind/` |
| `/auto-data:mysteel` | 钢联商品 (现货/基差/利润/库存) | `.data/raw/mysteel/` |
| `/auto-data:gogoal` | 朝阳永续 (高财经一致预测) | `.data/raw/gogoal/` |
| `/auto-data:mkt` | 内部 MKT Oracle 库 (Barra/一致预期等) | `.data/raw/mkt/` |

### 核心数据 skill (forward+align+backward 链路)

| 入口 | 用途 | 阶段 |
|---|---|---|
| `/auto-data:matrix` | matrix 层唯一总入口 — routes/list/inspect/get/build/stale/delete/audit/catalog-rebuild | forward / lookup |
| `/auto-data:factor-standard` | standard factor 运维调度 — score cache 初始化/增量更新/状态/影响反查；标准回测需显式触发 | forward / align / backward |
| `/auto-data:data-pipeline-update` | raw 更新后按血缘规划并执行 matrix → factor → strategy 全局增量更新 | forward / align / backward |
| `/auto-data:align` | 五方一致性审计 (registry/raw/parquet/.md/CATALOG) | align |
| `/auto-data:dq` | 数据质量检查 (full/incremental) | align |

### 外部 SaaS 投研数据 skill (旁路 — 直接产出可读产物, 不落 raw/matrix)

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

## 三步飞轮 (P7) — 数据模块完整链路

```
[forward]
  1. 用户描述数据需求 → /auto-data:matrix (search 操作) 检索
  2. 若 matrix 不存在 → /auto-data:matrix (build 操作) 转换
  3. 若 raw 也不存在 → 调对应源 skill (gild/ricequant/...) 拉数据
  4. raw 拉好 → /auto-data:matrix (build) → matrix + .md 4 节
  5. raw 已更新后的全链路维护 → /auto-data:data-pipeline-update 规划 matrix/factor/strategy 拓扑更新
  6. standard factor cache 维护 → /auto-data:factor-standard 调度 FactorRunner，只更新 score

[align]
  7. /auto-data:factor-standard status/state 校验 score cache 与 StateIndex
  8. /auto-data:align 审计五方一致性
  9. /auto-data:dq 检查 matrix 数据质量
  10. 报告写入 .data/raw/dq_reports/<>__YYYY-MM-DD.json

[backward]
  11. align/dq/status 通过 → 更新 data/registry.yaml + .data/raw/<source>/README.md + 状态投影
  12. 失败 → 修复 (regenerate_md_alternatives / matrix 重生 / factor-standard repair-registry)
```

## 数据使用流程 (P3 三层)

```
任何数据需求:
1. 优先查 matrix → /auto-data:matrix (search 操作)
2. 查结果域 → 看 `config/settings.yaml` 的 `paths.factor.result` / `paths.strategy.result` 派生目录 (standard, 当前为 `.data/factor/result/` / `.data/strategy/result/`); research/临时产物查 `result/research/<author>/<name>/`, 杂项查 `.data/cache/<user>_<module>_<name>/`
3. 都没 → 到 raw 检索, 找候选给用户判断
4. 用户同意 → /auto-data:matrix (build 操作) 转换
5. 三层都没 → 调源 skill 落 raw → 转 matrix
```

## subcommand 别名 (常用)

| 别名 | 等价 |
|---|---|
| `/data ls` | `/auto-data:matrix` (search 操作: `MatrixCatalog.list_by_*`) |
| `/data find <query>` | `/auto-data:matrix` (search 操作: `MatrixCatalog.suggest`) |
| `/data check <name>` | `/auto-data:dq full <name>` |
| `/data audit` | `/auto-data:align` |
| `/data factor status <code>` | `/auto-data:factor-standard status <code>` |
| `/data factor update <code>` | `/auto-data:factor-standard update <code>` |
| `/data update-lineage <raw-or-matrix>` | `/auto-data:data-pipeline-update plan/run <raw-or-matrix>` |
| `/data update-export <received_dir>` | 标准本地导出包更新: source import → raw 水位确认 → auto-ready matrix 更新 → align/dq |

## 标准本地导出包更新流程

适用场景: 用户已在授权网络导出并搬回数据包, 例如 `~/Downloads/export` 下混放 `gild_export.part*.bin`、`wind_export.part*.bin`、`gogoal_export*.part*.bin`、`mkt_export.tar.gz`。

### 1. 收件目录隔离

混合目录不能直接喂给所有 importer。先按 source 隔离到临时目录, 避免 GILD / GoGoal importer 误拼其他数据源分片:

```bash
received_dir="$HOME/Downloads/export"
tmpdir=$(mktemp -d /private/tmp/aqh_raw_import.XXXXXX)
mkdir -p "$tmpdir/gild" "$tmpdir/wind" "$tmpdir/gogoal" "$tmpdir/mkt"
cp -p "$received_dir"/gild_export.part*.bin "$tmpdir/gild/"
cp -p "$received_dir"/wind_export.part*.bin "$tmpdir/wind/"
cp -p "$received_dir"/gogoal_export*.part*.bin "$tmpdir/gogoal/"
cp -p "$received_dir"/mkt_export.tar.gz "$tmpdir/mkt/"
```

如果某个 source 本轮没有包, 跳过对应目录和命令。

### 2. verify-only 校验

先只校验 manifest / MD5 / 分片完整性, 不写 `.data/raw/`:

```bash
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py "$tmpdir/gild" --verify-only
.venv/bin/python3 agent/skills/data/wind/scripts/wind_import.py "$tmpdir/wind" --verify-only
.venv/bin/python3 agent/skills/data/gogoal/scripts/gogoal_import.py "$tmpdir/gogoal" --verify-only
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py "$tmpdir/mkt" --verify-only
```

任一校验失败时停止, 不进入安装。

### 3. raw 导入与增量合并

校验通过后执行真实导入。各 source importer 负责拼接分片、解压、校验 manifest、安装快照文件, 并在检测到 `incr.parquet` 时调用对应 `*_merge_incr.py` 做 PIT 安全增量合并:

```bash
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py "$tmpdir/gild"
.venv/bin/python3 agent/skills/data/wind/scripts/wind_import.py "$tmpdir/wind"
.venv/bin/python3 agent/skills/data/gogoal/scripts/gogoal_import.py "$tmpdir/gogoal"
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py "$tmpdir/mkt"
```

### 4. matrix 更新计划与执行

raw 导入完成后进入 `data-pipeline-update`。先重建 StateIndex, 再生成 matrix 计划:

```bash
.venv/bin/python3 -m quant_core.state_index rebuild
.venv/bin/python3 agent/skills/data/data-pipeline-update/scripts/plan_matrix_updates.py --mtime-only --json > /private/tmp/aqh_matrix_plan.json
```

执行规则:

- 只执行本轮 source 对应的 `status=planned` 且 `contract_status=auto_ready|derived_auto_ready` matrix。
- `contract_candidate`、`blocked_custom_builder`、`blocked_contract_missing` 只汇报为阻塞项, 不自动写 matrix。
- 执行前必须读每个目标 `.data/matrix/<name>.md`, 确认形态、范围和已知限制。
- 执行命令使用 matrix 白名单:

```bash
.venv/bin/python3 agent/skills/data/data-pipeline-update/scripts/run_matrix_updates.py --execute --matrix <matrix_name> [--matrix <matrix_name> ...]
```

### 5. align / dq / StateIndex 收尾

matrix 有写入时必须闭环:

```bash
.venv/bin/python3 -m quant_core.state_index rebuild
.venv/bin/python3 -m quant_core.state_index drift --unresolved
```

然后用 `quant_core.data.align.audit()` 写 `.data/raw/dq_reports/align__YYYY-MM-DD.json`, 并对本轮更新的 matrix 逐个跑 `quant_core.data.dq.check(..., mode="full")` 写 `.data/raw/dq_reports/<matrix>__YYYY-MM-DD.json`。

汇报必须包含: raw 导入 source 与行数/文件数、matrix updated/blocked 数量、align 是否有 error、DQ 是否有 error、阻塞项下一步需要补哪个构建契约。

## 与 quant_core 的关系

agent 不直接拼 quant_core API, 而是调 skill, skill 内部调 quant_core:

```
用户意图
   ↓
plugin (auto-data) 路由
   ↓
skill (matrix / factor-standard / align / dq / 7 源)
   ↓
quant_core (.data.adapter / .raw_layer / .dq / .align / .views / .field_registry / factor / state_index)
   ↓
.data/ (raw / matrix / cache) + settings 派生 cache 子目录
```

## 状态

- M1.5b: 4 数据 skill + 7 源 skill 物理迁移 + P11 改造完成 ★ (matrix 与 matrix 已合并为 matrix, factor-standard 接入标准因子运维)
- M2: skill 内部脚本完整化 + 跨 plugin 联动 (与 auto-factor-replicate / auto-strategy-replicate)
- M3+: gateway 接入 (异步任务队列 + 优先级抢占)
