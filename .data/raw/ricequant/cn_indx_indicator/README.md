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

# cn_indx_indicator — 指数日频指标

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `index_indicator()`
- **内容**: 中国主要指数的日频量化指标，包含PE/PB/股息率等估值指标
- **频率**: 日频

## 数据概况
- **文件数**: 22 个 parquet 文件
- **总行数**: 806,143
- **总大小**: 41.4 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| date | datetime64 | 日期 |
| pe_ttm | float64 |  |
| pe_lyr | float64 |  |
| pb_ttm | float64 |  |
| pb_lyr | float64 |  |
| pb_lf | float64 |  |
| total_market_value | float64 |  |
| circulation_market_value | float64 |  |
| dividend_yield_ttm | float64 | 股息率 (TTM) |
| free_circulation_market_value | float64 |  |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_indx_indicator/")
```
