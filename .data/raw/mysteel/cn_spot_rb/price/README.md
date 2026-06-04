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

# 螺纹钢出口 FOB 价格 (cn_spot_rb/price)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API
> 品种: 螺纹钢 (期货代码 RB, SHFE)
> 指标类型: 出口 FOB 价 (非国内现货, 口径为出口贸易)

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 2 个指标合并 (8,431 行)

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
| ID00337152 | 螺纹钢：出口：黑海产：FOB价：独联体（日） | 美元/吨 | 日 | 2005-07-01 | **2025-05-08 后停更** |
| ID00337164 | 螺纹钢：B500B：Φ20：出口：FOB价：中国（日） | 美元/吨 | 日 | 2012-06-25 | B500B Φ20 中国出口主流规格 |

## 主键

`(index_code, date)`

## 已知限制

- 黑海独联体 FOB (ID00337152) 自 2025-05-08 起停更.
- 价格单位均为美元/吨.
- **无国内现货价格**, 只有出口 FOB. 做基差需换算美元/吨 → 元/吨.

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/mysteel/cn_spot_rb/price/data.parquet')
spread = df.pivot(index='date', columns='index_code', values='value')
spread['cn_blacksea_spread'] = spread['ID00337164'] - spread['ID00337152']
```
