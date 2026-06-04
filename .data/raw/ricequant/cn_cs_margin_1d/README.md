---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
---

# cn_cs_margin_1d — A股融资融券

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_securities_margin()`

## 用途
记录 A 股每日融资融券余额、买入额及偿还量，用于杠杆情绪因子构建、拥挤度监控及两融事件研究。

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_margin_1d/
├── 2010.parquet
├── 2011.parquet
├── ...
└── 2026.parquet
```

共 17 个文件，总计约 222 MB。

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 |
| date | datetime64 | 日期 |
| margin_balance | float64 | 融资余额（元） |
| buy_on_margin_value | float64 | 融资买入额（元） |
| short_sell_quantity | float64 | 融券卖出量（股） |
| margin_repayment | float64 | 融资偿还额（元） |
| short_balance_quantity | float64 | 融券余量（股） |
| short_repayment_quantity | float64 | 融券偿还量（股） |
| short_balance | float64 | 融券余额（元） |
| total_balance | float64 | 融资融券余额合计（元） |

## 主键
`(secu_code, date)`

## 已知限制
- 覆盖范围：2010～2026，共 17 个年度文件（两融制度 2010 年推出，早期数据缺失）

## 使用示例
```python
import rqdatac
rqdatac.init()

df = rqdatac.get_securities_margin(
    order_book_ids=['000001.XSHE', '600000.XSHG'],
    start_date='2020-01-01',
    end_date='2020-12-31'
)
```
