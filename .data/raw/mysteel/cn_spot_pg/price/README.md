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

# LPG 现货价格 (cn_spot_pg/price)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API
> 品种: 液化石油气 (期货代码 PG, DCE)
> 指标类型: 民用气华东现货

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 1 个指标 (2,609 行)

## 字段

| 列 | 类型 | 说明 |
|----|------|------|
| index_code | str | 钢联指标代码 |
| date | datetime64 | 观测日期 |
| value | float | 指标数值 |
| publish_time | datetime64 | 钢联发布时间 |

## 指标清单

| code | 名称 | 单位 | 频度 | 起始 | 说明 |
|------|------|------|------|------|------|
| ID00150809 | 液化气：国产：市场高端价：江苏（日） | 元/吨 | 日 | 2019-01-26 | LPG (PG) 华东现货, 值域 2,600~7,400 |

## 主键

`(index_code, date)`

## 已知限制

- 口径为"高端价" (江苏), 非盘面 PG 主力合约对应挂牌价; 做基差需检查交割地差异.
- 频度为日历日频 (含周末); 使用时按交易日历过滤.

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/mysteel/cn_spot_pg/price/data.parquet')
series = df.set_index('date')['value']
```
