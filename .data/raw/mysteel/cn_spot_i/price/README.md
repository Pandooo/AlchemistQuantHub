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

# 铁矿石现货价格 (cn_spot_i/price)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API
> 品种: 铁矿石 (期货代码 I, DCE)
> 指标类型: 现货价格

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 2 个指标合并 (6,107 行)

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
| ID00104214 | 巴混（BRBF）：62.5%Fe：品牌价格：青岛港：淡水河谷（日） | 元/湿吨 | 日 | 2015-09-01 | 高品粉矿代表 |
| ID00104205 | 超特粉：56.5%Fe：品牌价格：青岛港：FMG（日） | 元/湿吨 | 日 | 2012-06-07 | 低品粉矿代表 |

## 主键

`(index_code, date)`

## 已知限制

- 价格单位为元/湿吨, 与期货交割标的 (干吨) 需做湿度换算.

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/mysteel/cn_spot_i/price/data.parquet')
spread = df.pivot(index='date', columns='index_code', values='value')
spread['grade_spread'] = spread['ID00104214'] - spread['ID00104205']
```
