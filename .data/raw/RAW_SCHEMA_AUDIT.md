---
audit_type: raw_schema_governance
audit_date: 2026-06-04
status: raw_registry_alignment_complete
---

# RAW_SCHEMA_AUDIT

> 导航: [[raw/README|← raw 总览]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[matrix/CATALOG|下游 matrix catalog]]

## 本轮结论

- raw README 总数: 434
- `matrix_schema` 覆盖: 434 / 434
- `field_roles` 覆盖: 398 / 434
- `state_semantics` 覆盖: 50 / 434
- `missing_semantics` 覆盖: 45 / 434
- 校验结果: `validate_header` 全部通过; 有直属 parquet 的 `field_roles` 均能在 parquet 列中找到

## 结构分布

| form | 数量 | 说明 |
|---|---:|---|
| OTV | 291 | 标准对象-时间-值结构或宽字段 PIT 表 |
| OV | 82 | 静态对象快照 |
| OOTV | 23 | 双对象或多对象长表, 包含成分/权重/持仓/TopN/行业归属等 |
| OTTV | 2 | 对象-时间-类型-值结构, 需先按类型过滤或拆指标 |
| PENDING | 23 | 数据未落地、schema 未确认、混合结构或无对象轴, 暂不可直接转 matrix |
| INDEX | 13 | 源目录索引、元数据树、日历轴或 bundle 索引, 不是单个 raw dataset |

## 已补齐重点

- 19 个 GILD 财务子目录补齐 `matrix_schema`, 覆盖 `bs/MRQ`, `bs/MRQ_YOY`, `cf/*`, `is/*`, `fin_derived`。
- 明确修正一批旧 OTV 误标为 OOTV 的数据集: 指数成分/权重、行业归属、基金持仓、TopN 股东/持仓、基金经理任职等。
- 对无法直接转 matrix 的数据集写入 `raw_structure`, `matrix_conversion`, `conversion_note`。

## PENDING / INDEX 口径

`PENDING` 表示当前不是可执行 raw-to-matrix 契约, 后续必须先补 raw schema 或专用 handler。典型原因:

- 无本地 parquet 或权限未完成, 如 RiceQuant 部分基金/期权 API 占位。
- 混合 schema, 如 [[raw/gild/cn_macro_data/README|gild cn_macro_data]]。
- 无对象轴, 如 [[raw/gild/cn_eq_stock_margin_stat_1d/README|gild cn_eq_stock_margin_stat_1d]]。
- Wind 期权 IV 本地文件和枚举口径未确认, 见 [[raw/wind/cn_eq_opt_iv_1d/README|wind cn_eq_opt_iv_1d]]。

`INDEX` 表示目录索引或元数据集合, 不应直接进入 matrix 构建。典型原因:

- 源级 README: [[raw/internal/README|internal]], [[raw/manual/README|manual]], [[raw/mkt/README|mkt]]。
- 指标树或日历轴: [[raw/ifind/edb_tree/README|ifind edb_tree]], [[raw/ricequant/cn_trading_calendar/README|ricequant cn_trading_calendar]]。
- Barra bundle 索引: [[raw/mkt/cn_eq_barra_cne5/README|mkt Barra CNE5]], [[raw/internal/cn_eq_barra_cne6/README|internal Barra CNE6]]。

## raw-to-matrix registry 对齐结果

2026-06-04 已完成 raw-to-matrix registry 对齐:

- registry 增加 form 级标准契约: `OV/OTV/OOTV/OTTV/OTIV` 均有 handler、允许转换、禁止转换、更新 overlap、输出命名模式。
- registry 明确排除 `INDEX/PENDING`: 目录索引、指标树、日历轴、人工高频 bundle、未落地或 schema 未确认 raw 不进入 raw_to_matrix。
- 真实 raw README 审计: 434 个 README, issues=0, warnings=0。
- 覆盖结果: `explicit_matrix_contract=72`, `generic_form_contract=316`, `excluded_group_readme=7`, `excluded_index=14`, `excluded_pending=25`。
- [[raw/ricequant/cn_cs_industry/README|cn_cs_industry]]、[[raw/ricequant/cn_cs_industry_sws/README|cn_cs_industry_sws]]、[[raw/ricequant/cn_cs_industry_zx/README|cn_cs_industry_zx]] 当前本地无数据文件, 已标 `PENDING`; 待 raw 文件落地后再恢复 `OV` 快照契约。

## 下一步边界

raw 治理已到可进入 matrix 治理的边界。下一步不是更新数据, 而是先做基础 matrix 破坏式分类与迁移计划:

1. 重跑 lineage scan 与 matrix metadata scan, 固定当前 `.data/matrix/` 的 `raw_direct/raw_state/source_normalized/temp_matrix` 候选分类。
2. 对 P0 派生产物生成迁移表: 旧基础 matrix alias 标 deprecated, 新 owner/temp/cache 落点先规划不直接删除。
3. 对 P1 `source_normalized` 补 derivation 元数据和 registry build contract。
4. 消费者 dependency 迁移完成后, 再执行 `.data/matrix/` 退役清理。
