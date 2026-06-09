---
matrix_schema:
  ann_date_col: ann_date
  biz_date_col: f_prt_enddate
  symbol_col: wind_code
  object2_col: s_info_stockwindcode
  form: OOTV
  object1_col: wind_code
  snapshot_date_col: f_prt_enddate
  value_col: f_prt_stkvaluetonav
  state_semantics: disclosed_portfolio_snapshot
  missing_semantics: absence_unknown_not_zero
  field_roles:
    ann_date: ann_date
    biz_date: f_prt_enddate
    symbol: wind_code
    object1: wind_code
    object2: s_info_stockwindcode
    value: f_prt_stkvaluetonav
    snapshot_date: f_prt_enddate
---

# cn_fund_stock_portfolio — 公募基金股票持仓

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游 matrix: [[matrix/wind_cn_fund_stock_portfolio_ootv_long|Wind 持仓长表]] · [[matrix/wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score|TEAM Wind T 行业因子]]

## 概述

- **来源**: Wind 金融终端 Oracle 落地库, 表 `ChinaMutualFundStockPortfolio`
- **内容**: 公募基金股票持仓明细, 含报告期、公告日、持股市值、持股数量、持仓占基金净值比例等
- **主键**: `(wind_code, f_prt_enddate, s_info_stockwindcode)`；同一基金/报告期/股票若源端多口径, 消费端需按公告日和业务字段审计
- **分区**: 按 `f_prt_enddate` 年份分区, `.data/raw/wind/cn_fund_stock_portfolio/{year}.parquet`
- **覆盖**: `f_prt_enddate` 1998-06-30 至 2026-06-01, `ann_date` 1998-07-07 至 2026-06-03, 29 个年度文件, 18,018,071 行
- **TEAM 用途**: 严格复现基金 T 因子时, 作为 Wind 口径基金持仓事实源

## 关键字段

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | S_INFO_WINDCODE | string | 基金 Wind 代码 |
| f_prt_enddate | F_PRT_ENDDATE | string | 持仓报告期/业务日期 |
| ann_date | ANN_DATE | string | 公告日/可见日 |
| s_info_stockwindcode | S_INFO_STOCKWINDCODE | string | 持仓股票 Wind 代码 |
| f_prt_stkvalue | F_PRT_STKVALUE | float64 | 股票持仓市值 |
| f_prt_stkquantity | F_PRT_STKQUANTITY | float64 | 股票持仓数量 |
| f_prt_stkvaluetonav | F_PRT_STKVALUETONAV | float64 | 股票持仓市值占基金净值比例 |
| f_prt_posstkvalue | F_PRT_POSSTKVALUE | object | 积极投资股票持仓市值 |
| f_prt_posstktonav | F_PRT_POSSTKTONAV | object | 积极投资股票持仓占净值比例 |
| f_prt_passtkevalue | F_PRT_PASSTKEVALUE | object | 被动投资股票持仓市值 |
| f_prt_passtktonav | F_PRT_PASSTKTONAV | object | 被动投资股票持仓占净值比例 |
| stock_per | STOCK_PER | float64 | 持仓股票占比字段 |
| float_shr_per | FLOAT_SHR_PER | float64 | 占流通股比例 |

## 使用限制

- `ann_date` 是 PIT 可见日, `f_prt_enddate` 是报告期；策略必须使用 `ann_date <= T` 的可见数据, 不得按报告期提前使用。
- 持仓明细是披露截面观测, 未披露股票不能在基础 matrix 层解释为 0；缺失语义由消费端决定。
- 主动权益基金筛选、重复基金合并、显著调仓阈值和行业聚合均属于 TEAM 业务逻辑, 不写入本 raw 文档。

