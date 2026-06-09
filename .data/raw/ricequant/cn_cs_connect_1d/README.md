---
matrix_schema:
  ann_date_col: trading_date
  biz_date_col: trading_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: trading_date
    biz_date: trading_date
    symbol: secu_code
---

# cn_cs_connect_1d — A股陆股通持股汇总

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_stock_connect()`

## 用途
记录陆股通（沪深港通北向）每日持股数量及占比，用于外资持仓因子构建、北向资金行为分析及拥挤度监控。

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_connect_1d/
├── 2017.parquet
├── 2018.parquet
├── ...
└── 2026.parquet
```

共 10 个文件，总计约 36 MB。

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 |
| date | datetime64 | 日期 |
| shares_holding | float64 | 持股数量（股） |
| holding_ratio | float64 | 持股占总股本比例 |
| adjusted_holding_ratio | float64 | 持股占自由流通股比例 |

## 主键
`(secu_code, date)`

## 已知限制
- 覆盖范围：2014～2026，共 10 个年度文件（沪股通 2014 年 11 月开通，深股通 2016 年 12 月开通）
- 早期数据仅覆盖沪股通标的，深股通标的从 2016 年底起才有记录

## 使用示例
```python
import rqdatac
rqdatac.init()

df = rqdatac.get_stock_connect(
    order_book_ids=['000001.XSHE', '600000.XSHG'],
    start_date='2020-01-01',
    end_date='2020-12-31'
)
```
