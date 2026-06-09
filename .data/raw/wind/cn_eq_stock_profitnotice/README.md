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
> 下游: [[matrix/wind_cn_eq_stock_profitnotice_pit_netprofitmin|pit_netprofitmin]] · [[matrix/wind_cn_eq_stock_profitnotice_pit_net_parent_firm|pit_net_parent_firm]]

## 概述

- 来源表: `AShareProfitNotice`
- 当前覆盖: **2000-2027** (29 个年份 parquet)
- 主键建议: `(wind_code, s_profitnotice_period, s_profitnotice_firstanndate)`
- 主要字段: `s_profitnotice_netprofitmin`, `s_profitnotice_netprofitmax`, `s_profitnotice_changemin`, `s_profitnotice_net_parent_firm`
- **单位: 万元** (matrix 构建时已 ×10000 转元)

## 字段清单

| 字段 | 说明 | 覆盖率 (2024) |
|------|------|--------------|
| s_profitnotice_netprofitmin | 预告净利下限 (万元) | 99.0% |
| s_profitnotice_netprofitmax | 预告净利上限 (万元) | 99.0% |
| s_profitnotice_net_parent_firm | 归母净利 (万元, 调整后口径) | 99.7% |
| s_profitnotice_changemin | 同比变动幅度下限 (%) | 99.1% |
| s_profitnotice_changemax | 同比变动幅度上限 (%) | 99.0% |
| s_profitnotice_ni_min_ded | 扣非净利下限 (万元) | 96.1% |
| s_profitnotice_ni_max_ded | 扣非净利上限 (万元) | 96.1% |
| s_profitnotice_netprofit_ded | 扣非净利 | 95.9% |
| s_profitnotice_incomemin/max | 营收下限/上限 | ~20% |
| s_profitnotice_basicearnmin/max | 基本EPS下限/上限 | ~36% |
| s_profitnotice_style | 预告类型 (预增/预减/略增等) | 100% |
| s_profitnotice_firstanndate | **首次公告日 (PIT 锚点)** | 99.98% |
| s_profitnotice_date | 公告日期 | 100% |
| s_profitnotice_period | 报告期 (biz_date) | 100% |

## 使用限制

旧 WHF 的 `AShareNoticeNPMin` 不是单独预告表, 而是 `AShareProfitNotice` + `AShareProfitExpress` + `AShareIncome` 的混合日切源。预告净利下限缺失时, 旧 UEPERC 预处理还会用预告同比增速和去年同期正式财报推算。

基础事件研究优先检查 [[raw/ricequant/cn_cs_forecast/README|RQ cn_cs_forecast]]；复原 WHF 样本时需在 PIT matrix 层面显式组合预告+快报+正式。

