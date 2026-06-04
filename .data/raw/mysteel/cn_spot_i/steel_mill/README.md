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

# 247 家样本钢厂生产状况 (cn_spot_i/steel_mill)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API (frameId=809031 / 462583)
> 维度: Mysteel 247 家钢铁企业周度调研
> 指标类型: 铁水产量 / 高炉开工率 / 产能利用率 / 盈利率

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 4 个指标合并 (2,864 行)

## 字段

| 列 | 类型 | 说明 |
|----|------|------|
| index_code | str | 钢联指标代码 |
| date | datetime64 | 调研周期末（周） |
| value | float | 指标值 |
| publish_time | datetime64 | 钢联发布时间 |

## 指标清单

| code | 名称 | 单位 | 频度 | 起始 | 对应因子 |
|------|------|------|------|------|---------|
| ID00184088 | 247家钢铁企业：铁水：日均产量：中国（周） | 万吨 | 周 | 2012-08-03 | F3 铁水产量 |
| ID00183109 | 247家钢铁企业：高炉开工率：中国（周） | 百分比 | 周 | 2012-08-03 | F4 高炉开工率 |
| ID00183114 | 247家钢铁企业：高炉产能利用率：中国（周） | 百分比 | 周 | 2012-08-03 | F5 高炉产能利用率 |
| ID00183126 | 247家钢铁企业：盈利率：中国（周） | 百分比 | 周 | 2012-08-03 | Bonus (原文 p7 隐含) |

## 主键

`(index_code, date)`

## 对应策略

- `research/timing/commodity_multifactor_timing/` F3/F4/F5 + Bonus
