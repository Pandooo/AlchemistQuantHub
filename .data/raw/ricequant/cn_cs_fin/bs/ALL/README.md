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

# cn_cs_fin/bs/ALL — A 股资产负债表 (全版本 PIT)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]] · [[raw/ricequant/cn_cs_fin/README|↑ cn_cs_fin]] · [[raw/ricequant/cn_cs_fin/FIELD_INDEX|财务字段索引]]

资产负债表所有历史披露版本, 同一 (secu_code, quarter) 多行由 info_date 区分。严格 PIT。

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

1. 严格 PIT: 同 (code, quarter) 平均 2.73 版本, 年报回填前三季修正值。
2. 回测用法: `info_date <= signal_date` 取最新行即可, 无需剔除回填版本。
3. 四种企业格式合并为稀疏列, 跨格式字段 NULL 属正常。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 198 |
| 单年行数 (2025) | 30,383 |
| 年文件数 | 22 |
