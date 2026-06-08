---
matrix_schema:
  ann_date_col: s_profitnotice_firstanndate
  biz_date_col: s_profitnotice_period
  symbol_col: wind_code
  form: OTV
  field_roles:
    ann_date: s_profitnotice_firstanndate
    biz_date: s_profitnotice_period
    symbol: wind_code
---

# cn_eq_stock_profitnotice — A 股业绩预告 (Wind)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游: [[matrix/wind_cn_eq_stock_profitnotice_firstann_event|wind_cn_eq_stock_profitnotice_firstann_event]]

## 概述

- 来源表: `AShareProfitNotice`
- 当前覆盖: 2025-2026
- 主键建议: `(wind_code, s_profitnotice_period, s_profitnotice_firstanndate)`
- 主要字段: `s_profitnotice_netprofitmin`, `s_profitnotice_netprofitmax`, `s_profitnotice_changemin`, `s_profitnotice_net_parent_firm`

## 使用限制

旧 WHF 的 `AShareNoticeNPMin` 不是单独预告表, 而是 `AShareProfitNotice` + `AShareProfitExpress` + `AShareIncome` 的混合日切源。预告净利下限缺失时, 旧 UEPERC 预处理还会用预告同比增速和去年同期正式财报推算。

当前本地 raw 仅覆盖 2025-2026, 不能用于 2015/2018/2020 的 F2 smoke 复原。基础事件研究优先检查 [[raw/ricequant/cn_cs_forecast/README|RQ cn_cs_forecast]]；复原 WHF 样本时需补 Wind 历史 `AShareProfitNotice` 并重建混合 `NoticeNPMin` 处理链。

