---
matrix_schema:
  ann_date_col: effective_date
  biz_date_col: effective_date
  symbol_col: predecessor
  form: OTV
  field_roles:
    ann_date: effective_date
    biz_date: effective_date
    symbol: predecessor
---

# cn_cs_share_transformation — A股股份变动明细

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `get_share_transformation()`
- **内容**: A股上市公司股份性质变动记录，包含限售解禁、增减持等
- **频率**: 事件型 (快照)

## 数据概况
- **文件数**: 1 个 parquet 文件
- **总行数**: 11
- **总大小**: 0.0 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| predecessor | string |  |
| successor | string |  |
| effective_date | datetime64 | Effective Date |
| share_conversion_ratio | float64 |  |
| predecessor_delisted | bool |  |
| discretionary_execution | bool |  |
| predecessor_delisted_date | datetime64 | Predecessor Delisted Date |
| event | string |  |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_cs_share_transformation/")
```
