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

# 铁矿石 DCE 基差 (cn_spot_i/basis)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API (frameId=612248)
> 品种: 铁矿石 (期货代码 I, DCE)
> 指标类型: 钢联预计算期现基差

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 1 个指标 (3,125 行)

## 字段

| 列 | 类型 | 说明 |
|----|------|------|
| index_code | str | 钢联指标代码 |
| date | datetime64 | 观测日期 |
| value | float | 基差 = 现货 - 期货主力 (元/吨) |
| publish_time | datetime64 | 钢联发布时间 |

## 指标清单

| code | 名称 | 单位 | 频度 | 起始 |
|------|------|------|------|------|
| FU00024310 | DCE：铁矿：基差（日） | 元/吨 | 日 | 2013-10-18 |

## 主键

`(index_code, date)`

## 对应策略

- `research/timing/commodity_multifactor_timing/` F10 铁矿石基差

## 备注

前缀 `FU` 表示期货金融数据系列, 由钢联预计算, 免去期现价差自算。值域历史范围 -31 ~ 571 元/吨。
