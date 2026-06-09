---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_fut_commission_margin — 期货手续费保证金

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `futures.get_commission_margin()`
- **内容**: 期货各品种手续费和保证金比例
- **频率**: 快照型

## 数据概况
- **文件数**: 1 个 parquet 文件
- **总行数**: 7,257
- **总大小**: 0.1 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| margin_type | string |  |
| long_margin_ratio | float64 |  |
| short_margin_ratio | float64 |  |
| commission_type | string |  |
| open_commission_ratio | float64 |  |
| close_commission_ratio | float64 |  |
| close_commission_today_ratio | float64 |  |
| secu_code | string | 证券代码 |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_fut_commission_margin/")
```
