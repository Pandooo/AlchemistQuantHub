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

# 纯碱库存 (cn_spot_sa/inventory)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API
> 品种: 纯碱 (期货代码 SA, CZCE)
> 指标类型: 厂内库存

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 1 个指标 (485 行)

## 字段

| 列 | 类型 | 说明 |
|----|------|------|
| index_code | str | 钢联指标代码 |
| date | datetime64 | 观测日期 (周频, 统计周期末) |
| value | float | 指标数值 |
| publish_time | datetime64 | 钢联发布时间 |

## 指标清单

| code | 名称 | 单位 | 频度 | 起始 | 说明 |
|------|------|------|------|------|------|
| ID00125116 | 纯碱：厂内库存：中国（周） | 万吨 | 周 | 2017-01-06 | SA 库存因子代理 (研报"社会库存"口径的厂内视角代理) |

## 主键

`(index_code, date)`

## 相关数据

- 现货价: 见同级 [[raw/mysteel/cn_spot_sa/price/README|../price/]]
- 基差: 见同级 [[raw/mysteel/cn_spot_sa/basis/README|../basis/]]

## 已知限制

- 钢联无独立"社会库存"维度, "厂内库存"为最接近代理, 口径稍窄.
- 2017 起始, 覆盖较短; 早期不可用.

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/mysteel/cn_spot_sa/inventory/data.parquet')
inv = df.set_index('date')['value']
```
