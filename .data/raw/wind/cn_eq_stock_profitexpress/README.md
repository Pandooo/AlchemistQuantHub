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
> 下游: [[matrix/CATALOG|Matrix CATALOG]]

## 概述

- 来源表: `AShareProfitExpress`
- 当前覆盖: 2025-2026
- 主键建议: `(wind_code, report_period, actual_ann_dt)`
- 主要字段: `oper_rev`, `oper_profit`, `net_profit_excl_min_int_inc`, `actual_ann_dt`

## 使用限制

旧 WHF 并不是直接使用本表, 而是把 `AShareProfitExpress` 与 `AShareIncome` 拼接成 `AShareExpressNP/OR/OP` 日切源。正式财报、快报同报告期同日可见时, 旧代码还会按 `STATEMENT_TYPE` 优先级选择。

当前本地 raw 仅覆盖 2025-2026, 不能用于 2015/2018/2020 的 F2 smoke 复原。需要历史快报时, 优先检查 [[raw/ricequant/cn_cs_performance/README|RQ cn_cs_performance]]；若只是复原 WHF 样本, 需补 Wind 历史 `AShareProfitExpress` 并显式重建旧 `AShareExpress*` 日切逻辑。

