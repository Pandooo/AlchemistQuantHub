---
matrix_schema:
  form: PENDING
  raw_structure: no_local_raw_or_schema_unconfirmed
  matrix_conversion: blocked_until_contract_ready
  conversion_note: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择
    OTV/OOTV/OTTV/OTIV handler。
---
# cn_fund_manager — 基金经理

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_raw_or_schema_unconfirmed`
- 转换状态: `blocked_until_contract_ready`
- 说明: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择 OTV/OOTV/OTTV/OTIV handler。

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.fund.get_manager()`

## 状态
**试用账号无权限** — 需升级至付费账号后方可拉取基金经理数据。

## 预期字段
待数据拉取后补充。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是基金经理任职关系。转 matrix 时应按任职区间还原状态；经理离任必须显式反映，不能仅保留上任事件后 ffill。
