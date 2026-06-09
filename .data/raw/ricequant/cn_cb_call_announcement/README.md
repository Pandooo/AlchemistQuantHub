---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: info_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: info_date
    symbol: secu_code
---

# cn_cb_call_announcement — 可转债赎回公告

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `convertible.get_call_announcement()`
- **内容**: 可转债强制赎回公告信息
- **频率**: 事件型

## 数据概况
- **文件数**: 1 个 parquet 文件
- **总行数**: 1,594
- **总大小**: 0.1 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| info_date | datetime64 | 信息披露日 |
| update_time | datetime64 |  |
| call_price | float64 | 赎回价格 |
| if_issuer_call | bool |  |
| if_call | bool |  |
| first_info_date | datetime64 | First Info Date |
| stop_exe_start_date | datetime64 | Stop Exe Start Date |
| call_price_before_tax | float64 |  |
| stop_exe_end_date | datetime64 | Stop Exe End Date |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_cb_call_announcement/")
```
