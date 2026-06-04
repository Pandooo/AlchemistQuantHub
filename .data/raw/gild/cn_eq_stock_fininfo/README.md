---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_eq_stock_fininfo — A 股财务报表 (PIT 量化版)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

聚源 JYDB PIT 量化版三大表 + 官方单季/TTM + 衍生指标 + 附注 6 表。PIT 表已内含科创板。

> 当前选源约束: 本目录为存量财务目录，不作为新策略 / 新因子的财务数据入口。A 股财务主线默认使用 [[raw/ricequant/README|RiceQuant]] raw→matrix；缺字段时先补 RiceQuant 字段或 matrix。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | PIT_BalanceSheet / PIT_IncomeState / PIT_CashFlowState 等 (详见子目录) |
| 导出脚本 | gild_export.py (key=bs/is/cf/is_q/cf_q/is_ttm/cf_ttm/derived_pit/derived_ttm/notes_*) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 (含科创板, 不含北交所) |
| 时间 | 1990-2026 (各子表起止不同) |
| 频率 | 季报级 (PIT 多版本) |

## 3. 数据组织形式

OTV `(secucode, enddate, infopubldate)` — 同一报告期允许多个披露版本。按 enddate 年份分区为 `{YYYY}.parquet`。

## 4. 目录结构

| 子目录 | 源表 | 说明 | 年份 | 列数 |
|---|---|---|---|---|
| `bs/pit/` | PIT_BalanceSheet | 资产负债表 PIT 版 | 1990-2026 | ~223 |
| `is/pit/` | PIT_IncomeState | 利润表 PIT 版 | 1990-2026 | ~130 |
| `is/q/` | PIT_QIncomeState | 利润表官方单季度 | 1996-2026 | ~108 |
| `is/ttm/` | PIT_IncomeStateTTM | 利润表官方 TTM | 1990-2026 | ~108 |
| `cf/pit/` | PIT_CashFlowState | 现金流量表 PIT 版 | 1997-2026 | ~180 |
| `cf/q/` | PIT_QCashFlowState | 现金流量表官方单季度 | 1999-2026 | ~180 |
| `cf/ttm/` | PIT_CashFlowStateTTM | 现金流量表官方 TTM | 1997-2026 | ~180 |
| `derived/pit/` | LC_FSDerivedData | 财务衍生 (FCFF/FCFE/EBIT/EBITDA) | 1990-2026 | ~56 |
| `derived/ttm/` | FIN_TTMDerivative | TTM 衍生 (增长率/周转率/杜邦) | 1990-2026 | ~177 |
| `notes_fixed_assets/` | LC_FixedAssetsDepreciation | 固定资产折旧明细 | 2000-2025 | ~31 |
| `notes_intangible_assets/` | LC_IntangibleAsset | 无形资产描述 | 1998-2026 | ~12 |
| `notes_intangible_assets_new/` | LC_IntangibleAssetNew | 无形资产明细新版 | 1998-2025 | ~20 |
| `notes_int_assets_detail/` | LC_IntAssetsDetail | 无形资产细项 | 2004-2025 | ~15 |
| `notes_financial_expense/` | LC_FinancialExpense | 财务费用附注 | 1997-2026 | ~10 |

> `notes_bs` / `notes_is`: 源表已在数据商端下线, 待恢复。

## 5. 主键与唯一性

业务主键: `(secucode, enddate, infopubldate)` (三大表 + derived);
附注表: `(secucode, enddate, itemcode, infopubldate)` (OTIV)。

口径过滤: `IfMerged=1` (合并报表) + `IfAdjusted=2` (未调整原始)。

## 6. 注意事项

1. **重构 (2026-05-18)**: bs/is/cf 从 LC_*All → PIT_* 表, 旧 MRQ/Q/TTM/H 目录已删除, 新目录为 pit/q/ttm。
2. PIT Q/TTM 表无 BulletinType/InfoSourceCode 列。
3. derived/ttm (FIN_TTMDerivative) 177 列全维度 TTM, 无 BulletinType/IfMerged/IfAdjusted。
4. 新策略 / 新因子不从本目录或 `cn_eq_stock_fininfo_wind/` 选源；优先补齐 RiceQuant raw→matrix。
5. `derived/` 与 `notes_*` 仅描述存量文件结构，不构成选源建议。

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| parquet 文件数 | ~494 |
| 总行数 | ~6.4M |

## 8. 历史验证记录: GILD PIT vs RiceQuant ALL (2026-05-18)

本节仅保留历史验证记录，不作为新研究选源建议。完整对比表见 [[raw/ricequant/cn_cs_fin/README|ricequant cn_cs_fin README]]。

核心结论:
1. **资产覆盖**: 旧 GILD PIT 几乎是 RiceQuant ALL 子集, RiceQuant 多出的 ~50 只主要是退市股。
2. **PIT 版本数**: RiceQuant ALL 平均 2.73 版/季 vs 旧 GILD PIT 1.13 — RiceQuant 年报回填更激进, 不是脏数据。
3. **公告类型**: RiceQuant 按 `info_date` 排序；旧 GILD PIT 有 `bulletintype`，但不作为当前选源入口。
4. **字段命名**: 几乎零直接同名；新研究优先补 RiceQuant 字段映射。
5. **预告/快报**: 本节不处理预告/快报选源，需另走数据可用性盘点。
