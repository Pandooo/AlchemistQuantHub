---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
---

# notes_bs — 资产负债表附注 (行式)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

资产负债表附注按 ItemCode+ItemName 行式存储, 每行一个科目项的期初/期末/变动。STIB 合并自 LC_STIBBalanceSheetPS。源表已在数据商端下线, 当前为存量数据。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 源表 | LC_BalanceSheetPSCN |
| 导出 key | `notes_bs` |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 |
| 时间 | 1997-至今 |

## 3. 数据组织形式

OTIV (Object × Time × Item × Version) — 行式存储, 按 enddate 年份分区。

## 4. 主键与唯一性

业务主键: `(secucode, enddate, itemcode, infopubldate)`

## 5. 注意事项

1. 源表已在数据商端下线, 当前为存量数据, 待恢复。
2. 附注数据行数因公司披露详细程度差异极大。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 30 |
| 单年行数 | 1,405 |
| 年文件数 | 29 |

## 7. 字段表

| 列名 | 类型 | 说明 |
|---|---|---|
| secucode | string | 证券代码 |
| secumarket | int64 | 交易所代码 |
| id | double | 聚源行 ID |
| companycode | int64 | 公司代码 (关联 SecuMain) |
| infopubldate | timestamp[us] | 信息发布日期 (PIT 锚点) |
| enddate | timestamp[us] | 报告期截止日 (YYYY-MM-DD) |
| infosource | string | 信息来源 |
| infosourcecode | double | 信息来源代码 (LB=2181) |
| ifmerged | double | 是否合并报表 (1=合并, 2=母公司, LB=1189) |
| itemcategory | double | 附注类别 |
| itemname | string | 附注项目名称 |
| itemcode | double | 附注项目编码 |
| currencycode | double | 币种 |
| openingbalance | double | 期初余额 |
| calculatingsumstart | double | 期初汇总 |
| currentincrease | double | 本期增加 |
| increasebyma | double | 企业合并增加 |
| increasebywriteback | double | 转回增加 |
| increasebyotherway | double | 其他方式增加 |
| currentdecrease | double | 本期减少 |
| decreasebytraout | double | 转出减少 |
| decreasebyamortization | double | 摊销减少 |
| decreasebyotherway | double | 其他方式减少 |
| endingbalance | double | 期末余额 |
| calculatingsumend | double | 期末汇总 |
| inserttime | timestamp[us] | 聚源写入时间 |
| updatetime | timestamp[us] | 聚源更新时间 |
| jsid | double | JSID (聚源内部序列) |
| ifadjusted | double | 是否调整 (1=调整后, 2=未调整, LB=1188) |
| __index_level_0__ | int64 | (pandas 索引残留, 忽略) |
