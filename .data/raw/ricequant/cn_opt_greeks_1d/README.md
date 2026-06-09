---
matrix_schema:
  form: PENDING
  raw_structure: no_local_raw_or_schema_unconfirmed
  matrix_conversion: blocked_until_contract_ready
  conversion_note: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择
    OTV/OOTV/OTTV/OTIV handler。
---
# cn_opt_greeks_1d — 期权希腊字母

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_raw_or_schema_unconfirmed`
- 转换状态: `blocked_until_contract_ready`
- 说明: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择 OTV/OOTV/OTTV/OTIV handler。

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.options.get_greeks()`

## 状态
**试用账号无权限** — 需升级至付费账号后方可拉取期权希腊字母数据。

## 预期字段
待数据拉取后补充。
