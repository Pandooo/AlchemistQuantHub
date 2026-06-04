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

# cn_cs_consensus_momentum — A股一致预期动量

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `consensus (custom_handler)`
- **内容**: A股卖方一致预期变动趋势，反映分析师预期修正方向和幅度
- **频率**: 日频

## 数据概况
- **文件数**: 3 个 parquet 文件
- **总行数**: 324,264
- **总大小**: 32.1 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| date | datetime64 | 日期 |
| fiscal_year | int64 |  |
| report_period | string |  |
| report_range | int64 |  |
| profit_chg_1w | float64 |  |
| profit_chg_1w_rank | int64 |  |
| profit_chg_1w_sco | float64 |  |
| profit_chg_2w | float64 |  |
| profit_chg_2w_rank | int64 |  |
| profit_chg_2w_sco | float64 |  |
| profit_chg_1m | float64 |  |
| profit_chg_1m_rank | int64 |  |
| profit_chg_1m_sco | float64 |  |
| profit_chg_2m | float64 |  |
| profit_chg_2m_rank | int64 |  |
| profit_chg_2m_sco | float64 |  |
| profit_chg_3m | float64 |  |
| profit_chg_3m_rank | int64 |  |
| profit_chg_3m_sco | float64 |  |
| op_reven_chg_1w | float64 |  |
| op_reven_chg_1w_rank | int64 |  |
| op_reven_chg_1w_sco | float64 |  |
| op_reven_chg_2w | float64 |  |
| op_reven_chg_2w_rank | int64 |  |
| op_reven_chg_2w_sco | float64 |  |
| op_reven_chg_1m | float64 |  |
| op_reven_chg_1m_rank | int64 |  |
| op_reven_chg_1m_sco | float64 |  |
| op_reven_chg_2m | float64 |  |
| ... | ... | ... 共 55 个字段 |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_cs_consensus_momentum/")
```
