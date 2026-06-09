---
matrix_schema:
  ann_date_col: actual_ann_dt
  biz_date_col: report_period
  symbol_col: wind_code
  form: OTV
  field_roles:
    ann_date: actual_ann_dt
    biz_date: report_period
    symbol: wind_code
---

# cn_eq_stock_profitexpress — A 股业绩快报 (Wind)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游: [[matrix/wind_cn_eq_stock_profitexpress_pit_net_profit|pit_net_profit]] · [[matrix/wind_cn_eq_stock_profitexpress_pit_oper_rev|pit_oper_rev]] · [[matrix/wind_cn_eq_stock_profitexpress_pit_oper_profit|pit_oper_profit]]

## 概述

- 来源表: `AShareProfitExpress`
- 当前覆盖: **2004-2026** (23 个年份 parquet)
- 主键建议: `(wind_code, report_period, actual_ann_dt)`
- 主要字段: `net_profit_excl_min_int_inc`, `oper_rev`, `oper_profit`, `tot_profit`, `tot_assets`
- **单位: 元**

## 字段清单

| 字段 | 说明 | 覆盖率 (2024) |
|------|------|--------------|
| net_profit_excl_min_int_inc | 归母净利 (元) | 99.5% |
| oper_rev | 营业收入 (元) | 100% |
| oper_profit | 营业利润 (元) | 79.0% |
| tot_profit | 利润总额 (元) | 99.5% |
| tot_assets | 总资产 (元) | 99.5% |
| tot_shrhldr_eqy_excl_min_int | 归母净资产 (元) | 99.5% |
| eps_diluted | 摊薄每股收益 | 99.5% |
| s_fa_yoysales | 营收同比 (%) | 99.8% |
| yoynet_profit_excl_min_int_inc | 归母净利同比 (%) | 99.5% |
| actual_ann_dt | **实际公告日 (PIT 锚点)** | 100% |
| report_period | 报告期 (biz_date) | 100% |

## 使用限制

旧 WHF 并不是直接使用本表, 而是把 `AShareProfitExpress` 与 `AShareIncome` 拼接成 `AShareExpressNP/OR/OP` 日切源。正式财报、快报同报告期同日可见时, 旧代码还会按 `STATEMENT_TYPE` 优先级选择。

需要历史快报时, 优先检查 [[raw/ricequant/cn_cs_performance/README|RQ cn_cs_performance]]；若只是复原 WHF 样本, 需在 PIT matrix 层面显式组合快报+正式。

