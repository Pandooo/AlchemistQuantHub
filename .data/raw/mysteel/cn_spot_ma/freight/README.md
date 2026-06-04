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

# 甲醇运费+贸易毛利 (cn_spot_ma/freight)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API
> 品种: 甲醇 (期货代码 MA, CZCE)
> 指标类型: 汽车运费 + 汽船运输贸易毛利 (毛利可反推运费)

## 文件

- `data.parquet` — 长表, 3 个指标合并 (5,739 行)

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
| ID01232920 | 甲醇：汽车运输：运费价格：达拉特旗→东营（日） | 元/吨 | 日 | 2017-04-28 | 内蒙→鲁北 |
| ID01232946 | 甲醇：汽车运输：运费价格：乌审旗→东营（日） | 元/吨 | 日 | 2020-03-23 | 内蒙→鲁北 |
| ID01373287 | 甲醇：汽船运输：贸易毛利：内蒙古→华东（日） | 元/吨 | 日 | 2018-05-14 | 贸易毛利, 可反推运费 |

## 主键

`(index_code, date)`

## 相关数据

- 市场价: 见同级 [[raw/mysteel/cn_spot_ma/price/README|../price/]]

## 已知限制

- 内蒙→太仓无直达运费线路, 仅有"贸易毛利"反推.
- 2014-2020 段运费数据部分缺失, 需用固定值/回归填充.
- ID01373287 严格意义是"贸易毛利"而非纯运费, 按"可反推运费"语义归类到 freight/; 单独研究毛利可直接引用.

## 使用示例

```python
import pandas as pd
freight = pd.read_parquet('.cache/mysteel/cn_spot_ma/freight/data.parquet')
price = pd.read_parquet('.cache/mysteel/cn_spot_ma/price/data.parquet')
# 结合 price + freight 计算产销地利润空间
```
