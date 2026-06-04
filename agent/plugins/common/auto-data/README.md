# Plugin: auto-data

## 用途

数据模块编排插件 — 路由用户意图到 7 源 skill + 5 数据 skill, 编排三步飞轮 (forward → align → backward)。

## 结构

```
auto-data/
├── README.md             本文档
├── commands/data.md      /data 主入口指令 + 路由表
└── marketplace.json      Claude/Codex 自动发现 (含 skills 清单 + quant_core 依赖)
```

## skill 清单 (12 个)

**7 源 skill** (在 `agent/skills/data/<source>/`, 物理迁自 AAQ skills/):
- `gild` — 聚源 JYDB 本地落库
- `ricequant` — 米筐 RQData API
- `ifind` — 同花顺 iFinD API
- `wind` — Wind 资讯
- `mysteel` — 钢联商品
- `gogoal` — 朝阳永续
- `mkt` — 内部 MKT Oracle 库

**5 数据 skill** (在 `agent/skills/data/`):
- `matrix` — matrix 增删改查与审计总入口 (包装 `quant_core.data.matrix`)
- `factor-standard` — 标准因子 score cache / 标准回测 / 状态维护调度 (包装 data/pipeline/sources/factor_standard CLI)
- `data-pipeline-update` — raw 更新后按血缘规划 matrix → factor → strategy 全局增量更新
- `align` — 五方一致性审计 (物理迁自 AAQ data-align, 接 quant_core.data.align)
- `dq` — 数据质量检查 (物理迁自 AAQ data-dq, 接 quant_core.data.dq)

## 数据三层 + skill 串联 (P3)

```
.data/raw/  ← 7 源 skill (forward 拉数据)
   ↓ matrix (raw → matrix 5 形态转换)
.data/matrix/  ← matrix (检索/提取/更新/反查/视图) + data-pipeline-update (血缘调度)
   ↓ factor/strategy 调 quant_core 算法
.data/cache/  ← factor-standard / FactorRunner / CacheWriter 自动落地

横向: align (五方一致性) + dq (质量审计) 周期性巡检
```

## 三步飞轮 (P7) skill 矩阵 (本插件)

| 阶段 | skill |
|---|---|
| forward | 7 源 skill (拉 raw) + matrix (raw → matrix) + data-pipeline-update (raw 更新后全链路调度) + factor-standard (standard factor cache/update/backtest) |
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

- ✅ M1.5b: 4 数据 skill + 7 源 skill 物理迁移 + P11 改造 + plugin 编排完成
- ⬜ M2: skill 内部 scripts 完整化 + 跨 plugin 联动 + dq/align 真实数据校准
- ⬜ M3+: gateway 接入异步任务队列
