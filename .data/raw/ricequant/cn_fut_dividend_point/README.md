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

# cn_fut_dividend_point — 股指期货预测分红点

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `futures.get_predicted_dividend_point()`
- **内容**: 股指期货标的指数预测分红点数据
- **频率**: 日频

## 数据概况
- **文件数**: 1 个 parquet 文件
- **总行数**: 880
- **总大小**: 0.0 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| date | datetime64 | 日期 |
| dividend_points | float64 |  |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_fut_dividend_point/")
```
