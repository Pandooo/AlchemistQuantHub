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

# 铁矿石进口利润 (cn_spot_i/margin)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API (frameId=630186)
> 品种: 铁矿石 (期货代码 I, DCE)
> 指标类型: 即期合约现货落地利润

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 3 个指标合并 (8,430 行)

## 字段

| 列 | 类型 | 说明 |
|----|------|------|
| index_code | str | 钢联指标代码 |
| date | datetime64 | 观测日期 |
| value | float | 利润值 (元/湿吨) |
| publish_time | datetime64 | 钢联发布时间 |

## 指标清单

| code | 名称 | 单位 | 频度 | 起始 | 备注 |
|------|------|------|------|------|------|
| ID01037437 | PB粉：即期合约：现货落地利润（日） | 元/湿吨 | 日 | 2015-08-24 | 主流澳粉代表 |
| RE00024793 | 超特粉：即期合约：现货落地利润（日） | 元/湿吨 | 日 | 2015-08-24 | 低品粉代表, 与 ID00104205 价格匹配 |
| RE00024802 | 巴混（BRBF）：即期合约：现货落地利润（日） | 元/湿吨 | 日 | 2017-01-03 | 高品粉代表, 与 ID00104214 价格匹配 |

## 主键

`(index_code, date)`

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/mysteel/cn_spot_i/margin/data.parquet')
wide = df.pivot(index='date', columns='index_code', values='value')
# 三品种均值进口利润
mean_margin = wide.mean(axis=1, skipna=True)
```

## 对应策略

- `research/timing/commodity_multifactor_timing/` F1 铁矿进口利润
