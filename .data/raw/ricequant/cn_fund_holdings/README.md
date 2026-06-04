---
matrix_schema:
  form: PENDING
  raw_structure: no_local_raw_or_schema_unconfirmed
  matrix_conversion: blocked_until_contract_ready
  conversion_note: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择
    OTV/OOTV/OTTV/OTIV handler。
---
# cn_fund_holdings — 基金持仓

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_raw_or_schema_unconfirmed`
- 转换状态: `blocked_until_contract_ready`
- 说明: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择 OTV/OOTV/OTTV/OTIV handler。

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.fund.get_holdings()`

## 状态
**试用账号无权限** — 需升级至付费账号后方可拉取基金持仓数据。

## 预期字段
待数据拉取后补充。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是基金 x 证券 x 报告期持仓。转 matrix 时必须保留基金维度和报告期/PIT；缺席不等于 0，除非已明确该报告期为完整持仓快照。
