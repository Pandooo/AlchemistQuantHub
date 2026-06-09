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

# 澳洲/巴西铁矿石发货量 (cn_spot_i/shipment)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API (frameId=298891 / 298898)
> 品种: 铁矿石 (期货代码 I, DCE)
> 指标类型: 原产地发货/发运量

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 3 个指标合并 (2,054 行)

## 字段

| 列 | 类型 | 说明 |
|----|------|------|
| index_code | str | 钢联指标代码 |
| date | datetime64 | 观测周期末（周） |
| value | float | 发货量 (万吨) |
| publish_time | datetime64 | 钢联发布时间 |

## 指标清单

| code | 名称 | 单位 | 频度 | 起始 | 对应因子 |
|------|------|------|------|------|---------|
| ID01155776 | 铁矿：发货量：澳大利亚：FMG（周） | 万吨 | 周 | 2018-07-13 | F8 (品牌专项, 时序短) |
| ID00185761 | 铁矿：澳大利亚产：发货量合计：14个港口（周） | 万吨 | 周 | 2010-07-09 | F8 (代理主因子, 时序最长) |
| ID00185850 | 铁矿：巴西产：发货量合计：14个港口（周） | 万吨 | 周 | 2010-07-09 | F9 巴西发运 |

## 主键

`(index_code, date)`

## 备注

- F8 研报原文"FMG铁矿石发货量"。FMG 单品牌时序起于 2018-07, 早于回测起点 (2014) 约 4 年; 用澳大利亚 14 港合计作为代理能覆盖完整回测期。construct 阶段需决定单独用 FMG、单独用澳洲合计、还是两者做 robustness 对比。
- F9 巴西 14 港合计起于 2010-07, 覆盖完整回测期。

## 对应策略

- `research/timing/commodity_multifactor_timing/` F8/F9
