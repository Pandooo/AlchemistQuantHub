---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: quarter
  symbol_col: secu_code
  form: OTV
  biz_date_is_quarter: true
  field_roles:
    ann_date: info_date
    biz_date: quarter
    symbol: secu_code
---

# cn_cs_fin/is/ALL — A 股利润表 (全版本 PIT)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]] · [[raw/ricequant/cn_cs_fin/README|↑ cn_cs_fin]] · [[raw/ricequant/cn_cs_fin/FIELD_INDEX|财务字段索引]]

利润表所有历史披露版本, 严格 PIT。含 TTM 后缀预计算字段和研发相关字段。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据源 | 米筐 RQData |
| API | `rqdatac.get_pit_financials_ex(statements="all")` |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 (含科创板/北交所) |
| 时间 | 2005-2026 |
| 频率 | 季报级 |

## 3. 数据组织形式

OTV `(secu_code, quarter, info_date)` — PIT 多版本, 按 quarter 年份分区 `{YYYY}.parquet`。

## 4. 主键与唯一性

业务主键: `(secu_code, quarter, info_date)`

## 5. 注意事项

1. 严格 PIT, 同 bs/ALL。
2. 含 TTM 后缀字段 (operating_revenueTTM 等) 为米筐预计算, 非独立 TTM 表。
3. 含研发相关: total_rnd, expensed_rnd, capitalized_rnd, rnd_employees 等。
4. EBIT 口径: 利润总额 + 财务费用净额 (RiceQuant 口径, 比 Wind 偏小)。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 132 |
| 单年行数 (2025) | 30,391 |
| 年文件数 | 22 |
