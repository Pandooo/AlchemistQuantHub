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

# cn_cb_std_discount — 可转债标准化折价率

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `convertible.get_std_discount()`
- **内容**: 可转债纯债价值、转股价值及溢价率等估值指标
- **频率**: 日频

## 数据概况
- **文件数**: 9 个 parquet 文件
- **总行数**: 75,265
- **总大小**: 0.1 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| date | datetime64 | 日期 |
| discount_factor | float64 |  |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_cb_std_discount/")
```
