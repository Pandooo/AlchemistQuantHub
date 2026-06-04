---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secu_code
---

# notes_int_assets_detail — 研发投入与产出

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

公司研发投入 (费用化/资本化/总投入/占比)、研发人员数、核心技术人员及产出。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 源表 | LC_IntAssetsDetail |
| 导出 key | `notes_int_assets_detail` |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 |
| 时间 | 2004-至今 |

## 3. 数据组织形式

OTV — 按 enddate 年份分区。

## 4. 主键与唯一性

业务主键: `(secu_code, enddate, companycode)`

## 5. 注意事项

1. 附注数据行数因公司披露详细程度差异极大。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 24 |
| 单年行数 | 12,289 |
| 年文件数 | 22 |

## 7. 字段表

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 (83=SH, 90=SZ) |
| id | int64 | 聚源行 ID |
| innercode | int64 | 证券内部编码 |
| companycode | int64 | 公司代码 (关联 SecuMain) |
| infopubldate | timestamp[us] | 信息发布日期 (PIT 锚点) |
| infosourcecode | int64 | 信息来源代码 (LB=2181) |
| enddate | timestamp[us] | 报告期截止日 (YYYY-MM-DD) |
| ifmerged | int64 | 是否合并报表 (1=合并, 2=母公司, LB=1189) |
| ifadjusted | int64 | 是否调整 (1=调整后, 2=未调整, LB=1188) |
| expensedrdinput | double | 费用化研发投入 |
| capitalizedrdinput | double | 资本化研发投入 |
| totalrdinput | double | 研发总投入 |
| rdinputratio | double | 研发投入占比 |
| capitalizedrdinputr | double | 资本化研发占比 |
| rdstaffnum | double | 研发人员数 |
| rdstaffnumratio | double | 研发人员占比 |
| inserttime | timestamp[us] | 聚源写入时间 |
| updatetime | timestamp[us] | 聚源更新时间 |
| jsid | int64 | JSID (聚源内部序列) |
| coretechnicalstaffnum | double | 核心技术人员数 |
| coretechnicalstaffr | double | 核心技术人员占比 |
| coretechnologyoutput | double | 核心技术产出 |
| coretechnologyoutputr | double | 核心技术产出占比 |
