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

# 纯碱现货价格 (cn_spot_sa/price)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API
> 品种: 纯碱 (期货代码 SA, CZCE)
> 指标类型: 华东重碱现货 (市场价)

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 1 个指标 (4,200 行)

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
| ID00395021 | 纯碱：重质：市场价：华东地区（日） | 元/吨 | 日 | 2009-06-26 | SA 华东现货主流口径 (备选); 2026 值域 ~1,250, 早期峰值 3,650 |

## 主键

`(index_code, date)`

## 相关数据

- 基差: 见同级 [[raw/mysteel/cn_spot_sa/basis/README|../basis/]] (CZCE 预计算基差, FU00024313)
- 库存: 见同级 [[raw/mysteel/cn_spot_sa/inventory/README|../inventory/]]

## 已知限制

- 原研报图 21 所用口径量级约 2800~3800 元/吨 (2023-2024), 与本指标近期值域差异较大, **不一定为原文主流口径**. Case 3 直接使用预计算基差 `FU00024313` (见 `../basis/`), 本指标仅备查.

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/mysteel/cn_spot_sa/price/data.parquet')
series = df.set_index('date')['value']
```
