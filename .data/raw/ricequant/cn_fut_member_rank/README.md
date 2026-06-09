---
matrix_schema:
  form: PENDING
  raw_structure: no_local_raw_or_schema_unconfirmed
  matrix_conversion: blocked_until_contract_ready
  conversion_note: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择
    OTV/OOTV/OTTV/OTIV handler。
---
# cn_fut_member_rank — 期货会员持仓排名

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_raw_or_schema_unconfirmed`
- 转换状态: `blocked_until_contract_ready`
- 说明: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择 OTV/OOTV/OTTV/OTIV handler。

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.futures.get_member_rank()`

## 状态
**试用账号无权限** — 需升级至付费账号后方可拉取期货会员持仓排名数据。

## 预期字段
待数据拉取后补充。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是期货会员持仓排名 TopN 截面。转 matrix 时必须保留方向/排名/会员维度或先做明确聚合；缺席不等于 0 或退出。
