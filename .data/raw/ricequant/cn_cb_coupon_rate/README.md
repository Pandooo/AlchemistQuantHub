---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cb_coupon_rate — 可转债票面利率

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `convertible.get_coupon_rate_table()`
- **内容**: 可转债各年票面利率表
- **频率**: 事件型

## 数据概况
- **文件数**: 1 个 parquet 文件
- **总行数**: 6,594
- **总大小**: 0.1 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| start_date | datetime64 | Start Date |
| end_date | datetime64 | End Date |
| coupon_rate | float64 | 票面利率 |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_cb_coupon_rate/")
```
