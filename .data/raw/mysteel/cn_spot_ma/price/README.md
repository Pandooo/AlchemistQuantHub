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

# 甲醇现货价格 (cn_spot_ma/price)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API
> 品种: 甲醇 (期货代码 MA, CZCE)
> 指标类型: 市场低端价 (产地/销区)

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 3 个指标合并 (13,941 行)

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
| ID00120788 | 甲醇：国标：市场低端价：东营（日） | 元/吨 | 日 | 2012-01-04 | 鲁北代表 |
| ID00120792 | 甲醇：国标：市场低端价：内蒙古（日） | 元/吨 | 日 | 2005-08-16 | 产地 |
| ID00120752 | 甲醇：进口：市场低端价：江苏（日） | 元/吨 | 日 | 2005-08-10 | 太仓进口口径 |

## 主键

`(index_code, date)`

## 相关数据

- 运费/毛利: 见同级 [[raw/mysteel/cn_spot_ma/freight/README|../freight/]]

## 已知限制

- 江苏口径为"进口价", 非本地生产价.

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/mysteel/cn_spot_ma/price/data.parquet')
wide = df.pivot(index='date', columns='index_code', values='value')
```
