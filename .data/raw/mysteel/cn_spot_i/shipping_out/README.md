---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: index_code
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: index_code
---

# 铁矿石日均疏港量 (cn_spot_i/shipping_out)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API (frameId=299037)
> 品种: 铁矿石 (期货代码 I, DCE)
> 指标类型: 港口日均疏港量 (下游企业提货量)

## 文件

- `data.parquet` — 长表, 2 个指标合并 (1,193 行)

## 字段

| 列 | 类型 | 说明 |
|----|------|------|
| index_code | str | 钢联指标代码 |
| date | datetime64 | 观测周期末（周） |
| value | float | 日均疏港量 (万吨/日) |
| publish_time | datetime64 | 钢联发布时间 |

## 指标清单

| code | 名称 | 单位 | 频度 | 起始 | 备注 |
|------|------|------|------|------|------|
| ID00186099 | 铁矿：进口：日均疏港量合计：41个港口（周） | 万吨 | 周 | 2013-10-11 | 最长时序, 主因子推荐 |
| ID00186100 | 铁矿：进口：日均疏港量合计：45个港口（周） | 万吨 | 周 | 2015-12-25 | 新口径, 对比用 |

## 主键

`(index_code, date)`

## 对应策略

- `research/timing/commodity_multifactor_timing/` F2 铁矿日均疏港量
