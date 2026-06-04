---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: infopubldate
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: infopubldate
    symbol: secu_code
---

# notes_intangible_assets — 无形资产描述

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

无形资产的名称/类型/所有权/取得方式等描述性信息, 非数值变动明细。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 源表 | LC_IntangibleAsset |
| 导出 key | `notes_intangible_assets` |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 |
| 时间 | 1998-至今 |

## 3. 数据组织形式

OTV — 按 enddate 年份分区。

## 4. 主键与唯一性

业务主键: `(secu_code, enddate, companycode)`

## 5. 注意事项

1. 附注数据行数因公司披露详细程度差异极大。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 14 |
| 单年行数 | 6,197 |
| 年文件数 | 27 |

## 7. 字段表

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 (83=SH, 90=SZ) |
| id | int64 | 聚源行 ID |
| companycode | int64 | 公司代码 (关联 SecuMain) |
| infopubldate | timestamp[us] | 信息发布日期 (PIT 锚点) |
| infosource | large_string | 信息来源 |
| sn | int64 | 序号 |
| type | int64 | 类型 |
| name | large_string | 名称 |
| ownership | int64 | 所有权 |
| acquiringorusingways | int64 | 取得方式 |
| statements | large_string | 说明 |
| xgrq | timestamp[us] | 更新时间 |
| jsid | int64 | JSID (聚源内部序列) |
