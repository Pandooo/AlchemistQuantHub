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

# cn_cb_accrued_interest — 可转债应计利息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `convertible.get_accrued_interest_eod()`
- **内容**: 可转债每日应计利息数据
- **频率**: 日频

## 数据概况
- **文件数**: 1 个 parquet 文件
- **总行数**: 32,970
- **总大小**: 0.5 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| date | datetime64 | 日期 |
| 110067.XSHG | float64 |  |
| secu_code | string | 证券代码 |
| 110070.XSHG | float64 |  |
| 110072.XSHG | float64 |  |
| 110073.XSHG | float64 |  |
| 110074.XSHG | float64 |  |
| 110075.XSHG | float64 |  |
| 110076.XSHG | float64 |  |
| 110077.XSHG | float64 |  |
| 110081.XSHG | float64 |  |
| 110084.XSHG | float64 |  |
| 110085.XSHG | float64 |  |
| 110086.XSHG | float64 |  |
| 110087.XSHG | float64 |  |
| 110089.XSHG | float64 |  |
| 110090.XSHG | float64 |  |
| 110092.XSHG | float64 |  |
| 110093.XSHG | float64 |  |
| 110094.XSHG | float64 |  |
| 110095.XSHG | float64 |  |
| 110097.XSHG | float64 |  |
| 110098.XSHG | float64 |  |
| 110099.XSHG | float64 |  |
| 110100.XSHG | float64 |  |
| 111000.XSHG | float64 |  |
| 111001.XSHG | float64 |  |
| 111002.XSHG | float64 |  |
| 111003.XSHG | float64 |  |
| 111004.XSHG | float64 |  |
| ... | ... | ... 共 398 个字段 |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_cb_accrued_interest/")
```
