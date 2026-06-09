---
matrix_schema:
  ann_date_col: ann_dt
  biz_date_col: report_period
  symbol_col: wind_code
  form: OTV
  field_roles:
    ann_date: ann_dt
    biz_date: report_period
    symbol: wind_code
---

# cn_eq_stock_finind — A 股财务指标 (Wind)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游: [[matrix/CATALOG|Matrix CATALOG]]

## 概述

- 来源表: `AShareFinancialIndicator`
- 当前覆盖: 2022-2026
- 典型字段: `rd_expense`, `s_fa_grps`

## 使用限制

旧 WHF 的 `RDExpenseDividedByGrossRevenue` 使用 `AShareRDExpenseIndicatorDumper`, 每日查询 `ANN_DT <= T` 的 `RD_EXPENSE` 和 `S_FA_GRPS`, 并写到前一交易日标签。当前本地 raw 覆盖从 2022 开始, 不能支持 2015/2018/2020 的 F2 smoke。

若做新研究或标准因子, 研发费用优先检查 [[raw/ricequant/cn_cs_fin/README|RQ cn_cs_fin ALL]] / 日频财务因子；Wind 本目录用于旧公式字段映射和 legacy 样本排查。

