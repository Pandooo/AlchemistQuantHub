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

# PTA 生产毛利 (cn_spot_ta/margin)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API
> 品种: PTA (期货代码 TA, CZCE)
> 指标类型: 生产毛利 (研报术语"加工利润", 日+周双频)

## 时间语义

- `ann_date`: `publish_time` (钢联发布时间, 精确到时间戳)。
- `biz_date`: `date` (观测日或统计周期标签)。
- 注意: 部分周期/统计口径存在 `publish_time` 早于或晚于 `date` 的情况；raw_to_matrix 不得用 `date` 代替可见日。

## 文件

- `data.parquet` — 长表, 2 个指标合并 (4,123 行)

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
| ID01001963 | PTA：生产毛利：中国（日） | 元/吨 | 日 | 2013-01-02 | **策略首选**, 对应研报图 7 "ta_加工利润" |
| ID01528933 | PTA：生产毛利：中国（周） | 元/吨 | 周 | 2013-01-11 | 备用周频, 避免日频噪声 |

## 主键

`(index_code, date)`

## 相关数据

- 库存: 见同级 [[raw/mysteel/cn_spot_ta/inventory/README|../inventory/]]

## 已知限制

- 值域 -657~1,830 元/吨 (日), -575~1,692 元/吨 (周), 原文对齐情况: ✅ 完美 ("ta_"=PTA 期货代码前缀; 钢联"生产毛利"=原文"加工利润").

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/mysteel/cn_spot_ta/margin/data.parquet')
daily = df[df['index_code']=='ID01001963'].set_index('date')['value']
weekly = df[df['index_code']=='ID01528933'].set_index('date')['value']
```
