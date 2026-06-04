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

# cn_spot_quote_1d — 现货日线行情

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `get_price(frequency="1d")`
- **内容**: 大宗商品现货日频价格数据
- **频率**: 日频

## 数据概况
- **文件数**: 17 个 parquet 文件
- **总行数**: 51,338
- **总大小**: 1.8 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| date | datetime64 | 日期 |
| close | float64 | 收盘价 |
| total_turnover | float64 | 成交额 |
| limit_up | float64 | 涨停价 |
| low | float64 | 最低价 |
| limit_down | float64 | 跌停价 |
| open | float64 | 开盘价 |
| settlement | float64 |  |
| high | float64 | 最高价 |
| prev_settlement | float64 |  |
| prev_close | float64 | 前收盘价 |
| open_interest | float64 | 持仓量 |
| volume | float64 | 成交量 |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_spot_quote_1d/")
```
