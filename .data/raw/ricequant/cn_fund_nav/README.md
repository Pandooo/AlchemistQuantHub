---
matrix_schema:
  ann_date_col: datetime
  biz_date_col: datetime
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: datetime
    biz_date: datetime
    symbol: secu_code
---

# cn_fund_nav — 基金净值

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac_fund` 注册的 `rqdatac.fund.get_nav(expect_df=True)`

## 状态
**active** — 2026-06-04 已确认当前账号具备基金模块权限并完成增量更新。

## 覆盖
- **分区**: 年度 parquet (`2001.parquet` ~ `2026.parquet`)
- **时间范围**: 2001-12-18 ~ 2026-06-03
- **主键**: `(secu_code, datetime)`
- **迁移说明**: 旧 `data.parquet` 已拆分为年度分区，原文件保留为 `data.parquet.legacy_20260604`，不会被 parquet 扫描命中。

## 预期字段
- `secu_code`
- `datetime`
- `unit_net_value`
- `acc_net_value`
- `daily_profit`
- `weekly_yield`
- `change_rate`
- `adjusted_net_value`

## 下游
- [[raw/ricequant/README|米筐 raw 总览]]
