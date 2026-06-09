---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# notes_intangible_assets_new — 无形资产明细 (新版)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

无形资产按科目行式存储的初始值/摊销/减值/期初期末变动, 替代旧版 LC_IntangibleAsset 数值部分。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 源表 | LC_IntangibleAssetNew |
| 导出 key | `notes_intangible_assets_new` |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 |
| 时间 | 1998-至今 |

## 3. 数据组织形式

OTIV (Object × Time × Item × Version) — 行式存储, 按 enddate 年份分区。

## 4. 主键与唯一性

业务主键: `(secu_code, enddate, itemcode, infopubldate)`

## 5. 注意事项

1. 附注数据行数因公司披露详细程度差异极大。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 28 |
| 单年行数 | 42,281 |
| 年文件数 | 28 |

## 7. 字段表

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 (83=SH, 90=SZ) |
| id | int64 | 聚源行 ID |
| companycode | int64 | 公司代码 (关联 SecuMain) |
| enddate | timestamp[us] | 报告期截止日 (YYYY-MM-DD) |
| infosource | large_string | 信息来源 |
| mark | int64 | TTM 标记 |
| itemname | large_string | 附注项目名称 |
| itemcode | int64 | 附注项目编码 |
| initialvalue | double | 初始值 |
| openingbalance | double | 期初余额 |
| calculatingsumstart | null | 期初汇总 |
| currentincrease | double | 本期增加 |
| increasebyma | null | 企业合并增加 |
| increasebywriteback | null | 转回增加 |
| increasebyotherway | null | 其他方式增加 |
| currentdecrease | double | 本期减少 |
| decreasebytransferredout | null |  |
| decreasebyamortization | null | 摊销减少 |
| decreasebyotherway | null | 其他方式减少 |
| endingbalance | double | 期末余额 |
| calculatingsumend | double | 期末汇总 |
| accumulatedamortization | double | 累计摊销 |
| residualamortizationterm | null | 剩余摊销年限 |
| getway | null | 取得方式 |
| remarks | null | 备注 |
| updatetime | timestamp[us] | 聚源更新时间 |
| jsid | int64 | JSID (聚源内部序列) |
