---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cb_cash_flow — 可转债现金流

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `convertible.get_cash_flow()`
- **内容**: 可转债付息还本现金流明细
- **频率**: 事件型

## 数据概况
- **文件数**: 1 个 parquet 文件
- **总行数**: 4,788
- **总大小**: 0.1 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| payment_date | datetime64 | Payment Date |
| record_date | datetime64 | Record Date |
| cash_flow_pretax | float64 |  |
| principal_payment | float64 |  |
| interest_payment_pretax | float64 |  |
| payment_date_act | datetime64 |  |
| cash_flow | float64 |  |
| interest_payment | float64 |  |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_cb_cash_flow/")
```
