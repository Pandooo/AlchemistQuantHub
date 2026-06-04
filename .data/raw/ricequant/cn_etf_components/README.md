---
matrix_schema:
  form: PENDING
  raw_structure: no_local_raw_or_schema_unconfirmed
  matrix_conversion: blocked_until_contract_ready
  conversion_note: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择
    OTV/OOTV/OTTV/OTIV handler。
---
# cn_etf_components — ETF成分

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_raw_or_schema_unconfirmed`
- 转换状态: `blocked_until_contract_ready`
- 说明: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择 OTV/OOTV/OTTV/OTIV handler。

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.fund.get_etf_components()`

## 状态
**试用账号无权限** — 需升级至付费账号后方可拉取 ETF 成分数据。

## 预期字段
待数据拉取后补充。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是 ETF 成分快照集合。转 matrix 时每个有效日必须作为完整成分状态解释；非成员要显式落 0/NaN，禁止 sparse component 列级 ffill。
