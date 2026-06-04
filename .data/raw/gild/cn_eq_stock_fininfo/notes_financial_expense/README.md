---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# notes_financial_expense — 财务费用附注

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

利息收支/资金占用费/贴现/汇兑损益/手续费/担保费等财务费用科目拆分。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 源表 | LC_FinancialExpense |
| 导出 key | `notes_financial_expense` |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 |
| 时间 | 1997-至今 |

## 3. 数据组织形式

OTV — 按 enddate 年份分区。

## 4. 主键与唯一性

业务主键: `(secu_code, enddate, companycode)`

## 5. 注意事项

1. 附注数据行数因公司披露详细程度差异极大。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 29 |
| 单年行数 | 10,251 |
| 年文件数 | 30 |

## 7. 字段表

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 (83=SH, 90=SZ) |
| id | int64 | 聚源行 ID |
| companycode | int64 | 公司代码 (关联 SecuMain) |
| enddate | timestamp[us] | 报告期截止日 (YYYY-MM-DD) |
| infosource | large_string | 信息来源 |
| interestexpense | double | 利息支出 |
| capitaloccupationexpense | double | 资金占用费 |
| interestexpenseofdiscount | null | 贴现利息支出 |
| interestexpensecapitalized | double | 利息资本化金额 |
| interestincome | double | 利息收入 |
| capitaloccupationincome | null | 资金占用收入 |
| interestsubsidyincome | double | 利息补贴收入 |
| exchangeloss | double | 汇兑损失 |
| exchangelosscapitalized | double | 汇兑损失资本化 |
| exchangeincome | double | 汇兑收益 |
| cashdiscount | double | 现金折扣 |
| otherfinancialincome | null | 其他财务收入 |
| commission | double | 手续费 |
| securityexpense | double | 担保费 |
| otherfinancialexpense | double | 其他财务支出 |
| total | double | 合计 |
| ifadjusted | int64 | 是否调整 (1=调整后, 2=未调整, LB=1188) |
| ifmerged | int64 | 是否合并报表 (1=合并, 2=母公司, LB=1189) |
| changepubldate | null | 变更发布日期 |
| xgrq | timestamp[us] | 更新时间 |
| jsid | int64 | JSID (聚源内部序列) |
| netinterestexpense | double | 利息净支出 |
| exchangeproloss | double | 汇兑损益 |
