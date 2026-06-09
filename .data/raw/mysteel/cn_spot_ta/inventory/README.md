---
matrix_schema:
  ann_date_col: publish_time
  biz_date_col: date
  ann_time_col: publish_time
  visibility_semantics: publish_time_is_vendor_release_timestamp
  symbol_col: index_code
  form: OTV
  field_roles:
    ann_date: publish_time
    biz_date: date
    symbol: index_code
---

# PTA 库存 (cn_spot_ta/inventory)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API
> 品种: PTA (期货代码 TA, CZCE)
> 指标类型: 行业库存 (周) + 期末库存 (月)

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 2 个指标合并 (343 行)

## 字段

| 列 | 类型 | 说明 |
|----|------|------|
| index_code | str | 钢联指标代码 |
| date | datetime64 | 观测日期 (周/月频, 统计周期末) |
| value | float | 指标数值 |
| publish_time | datetime64 | 钢联发布时间 |

## 指标清单

| code | 名称 | 单位 | 频度 | 起始 | 值域 | 说明 |
|------|------|------|------|------|------|------|
| ID02088332 | PTA：行业库存：中国（周） | 万吨 | 周 | 2023-01-06 | 291~523 | 周频, 起点偏晚 (2023~), 覆盖全产业链 |
| RE00033614 | PTA：期末库存：中国（月） | 万吨 | 月 | 2012-01-31 | 73~517 | 月频但覆盖最长 (2012~), 覆盖完整回测期 |

## 主键

`(index_code, date)`

## 相关数据

- 生产毛利: 见同级 [[raw/mysteel/cn_spot_ta/margin/README|../margin/]]

## 已知限制

- **行业库存 (周)** 起始 2023-01-06, 比原文回测起点 (2019-01-01) 晚 4 年. 如需周频且覆盖完整回测期, 需向钢联申请扩展或改用月频 `RE00033614` 作为代理.
- **库存量级差异**: 钢联"行业库存"统计 PTA 全产业链 (生产+流通+下游), 量级 254-523 万吨; 原文"聚酯工厂 PTA 库存"专指聚酯工厂端持有量, 量级 20-140 万吨. 两者方向一致但绝对量不同, BB 触发率受 std/mean 比影响.
- **publish_time** 字段反映钢联数据上报时间, PIT 对齐时应使用此字段而非 `date` 字段 (避免前视).

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/mysteel/cn_spot_ta/inventory/data.parquet')
weekly = df[df['index_code']=='ID02088332'].set_index('date')['value']
monthly = df[df['index_code']=='RE00033614'].set_index('date')['value']
```
