---
matrix_schema:
  form: PENDING
  raw_structure: no_local_raw_or_schema_unconfirmed
  matrix_conversion: blocked_until_contract_ready
  conversion_note: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择
    OTV/OOTV/OTTV/OTIV handler。
---
# cn_fund_industry_allocation — 基金行业配置

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_raw_or_schema_unconfirmed`
- 转换状态: `blocked_until_contract_ready`
- 说明: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择 OTV/OOTV/OTTV/OTIV handler。

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.fund.get_industry_allocation()`

## 状态
**试用账号无权限** — 需升级至付费账号后方可拉取基金行业配置数据。

## 预期字段
待数据拉取后补充。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是基金 x 行业 x 报告期配置。转 matrix 时必须保留基金/行业维度和报告期/PIT；不得把非披露期缺失 ffill 成日频真实配置。
