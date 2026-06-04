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

# 聚乙烯现货价格 (cn_spot_l/price)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API
> 品种: 聚乙烯 (期货代码 L, DCE; 含 LDPE + LLDPE 双品类)
> 指标类型: 临沂地区现货 / 自提价

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 2 个指标合并 (4,378 行)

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
| ID01025865 | LDPE：薄膜料：2426H：市场价：临沂：大庆石化（日） | 元/吨 | 日 | 2019-09-03 | LDPE 代表 |
| ID00399714 | LLDPE：薄膜料：7042：自提价：临沂：中煤榆林（日） | 元/吨 | 日 | 2015-06-24 | LLDPE 代表; 口径"自提价" |

## 主键

`(index_code, date)`

## 已知限制

- LDPE 2426H (ID01025865) 起始日 2019-09-03, 早于原文图 14 时间轴起点 2020.
- LLDPE 口径为"自提价" (临沂主要流通口径), 与"市场价"数量级接近.

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/mysteel/cn_spot_l/price/data.parquet')
spread = df.pivot(index='date', columns='index_code', values='value')
spread['ldpe_lldpe_spread'] = spread['ID01025865'] - spread['ID00399714']
```
