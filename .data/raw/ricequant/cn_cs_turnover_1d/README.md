---
matrix_schema:
  ann_date_col: tradedate
  biz_date_col: tradedate
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: tradedate
    biz_date: tradedate
    symbol: secu_code
---

# cn_cs_turnover_1d — A股换手率

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_turnover_rate()`

## 用途
记录 A 股多周期换手率数据，用于流动性因子构建、拥挤度评估及交易活跃度分析。

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_turnover_1d/
├── 2005.parquet
├── 2006.parquet
├── ...
└── 2026.parquet
```

共 27 个文件，总计约 476 MB。

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 |
| tradedate | datetime64 | 交易日期 |
| today | float64 | 当日换手率 |
| week | float64 | 周换手率 |
| month | float64 | 月换手率 |
| year | float64 | 年换手率 |
| current_year | float64 | 年初至今换手率 |

## 主键
`(secu_code, tradedate)`

## 已知限制
- 覆盖范围：2000-01-04 ~ 2026-05-25，共 27 个年度文件
- 2026-05-26 起按 RQData 新返回结构落盘，历史分区已全量 replace 为同一 schema

## 使用示例
```python
import rqdatac
rqdatac.init()

df = rqdatac.get_turnover_rate(
    order_book_ids=['000001.XSHE', '600000.XSHG'],
    start_date='2020-01-01',
    end_date='2020-12-31',
    fields=['today', 'week', 'month', 'year']
)
```
