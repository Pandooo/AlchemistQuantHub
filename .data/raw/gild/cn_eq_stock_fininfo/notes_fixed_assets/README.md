---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# notes_fixed_assets — 固定资产折旧明细

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

固定资产按项目分列原值/累计折旧/减值准备/账面价值/净值的期初期末变动。STIB 合并自 LC_STIBFixedIntAssets。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 源表 | LC_FixedAssetsDepreciation |
| 导出 key | `notes_fixed_assets` |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 |
| 时间 | 2000-至今 |

## 3. 数据组织形式

OTV — 按 enddate 年份分区。

## 4. 主键与唯一性

业务主键: `(secu_code, enddate, companycode)`

## 5. 注意事项

1. 附注数据行数因公司披露详细程度差异极大。
2. STIB 数据合并自 LC_STIBFixedIntAssets (固定+无形资产并表)。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 33 |
| 单年行数 | 52,502 |
| 年文件数 | 26 |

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
| fixedassetname | large_string | 固定资产名称 |
| fixedassettype | int64 | 固定资产类型 |
| fixedassetno | int64 | 固定资产编号 |
| openingoriginalcost | double | 原值-期初 |
| currentincreaseoc | double | 原值-本期增加 |
| currentdecreaseoc | double | 原值-本期减少 |
| endingoriginalcost | double | 原值-期末 |
| openingaccudepreciation | double | 累计折旧-期初 |
| currentincreasead | double | 累计折旧-本期增加 |
| currentdecreasead | double | 累计折旧-本期减少 |
| endingaccudepreciation | double | 累计折旧-期末 |
| openingdeprereserves | double | 减值准备-期初 |
| currentincreasedr | double | 减值准备-本期增加 |
| currentdecreasedr | double | 减值准备-本期减少 |
| endingdeprereserves | double | 减值准备-期末 |
| openingbookvalue | double | 账面价值-期初 |
| currentincreasebv | double | 账面价值-本期增加 |
| currentdecreasebv | double | 账面价值-本期减少 |
| endingbookvalue | double | 账面价值-期末 |
| remarks | null | 备注 |
| updatetime | timestamp[us] | 聚源更新时间 |
| jsid | int64 | JSID (聚源内部序列) |
| openingnetvalue | double | 净值-期初 |
| currentincreasenv | double | 净值-本期增加 |
| currentdecreasenv | double | 净值-本期减少 |
| endingnetvalue | double | 净值-期末 |
