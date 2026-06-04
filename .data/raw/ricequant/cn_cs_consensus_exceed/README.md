---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: date
    symbol: secu_code
---

# cn_cs_consensus_exceed — A股业绩超预期

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `consensus.get_expect_appr_exceed()`
- **内容**: A股上市公司实际业绩与一致预期的偏离度，识别超预期/低于预期
- **频率**: 日频

## 数据概况
- **文件数**: 16 个 parquet 文件
- **总行数**: 124,946
- **总大小**: 3.6 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| date | datetime64 | 日期 |
| report_year | int64 |  |
| report_period | string |  |
| report_type | string |  |
| appraisal_result | string |  |
| info_date | datetime64 | 信息披露日 |
| forecast_profit_max | decimal128(14, 4) |  |
| forecast_profit_min | decimal128(14, 4) |  |
| forecast_profit | decimal128(15, 4) |  |
| adjust_con_profit | null |  |
| appraisal_date | datetime64 | Appraisal Date |
| appraisal_standard | int64 |  |
| con_calc_date | datetime64 | Con Calc Date |
| con_profit | decimal128(15, 4) |  |
| profit_ex_rate | decimal128(6, 4) |  |
| rice_create_tm | datetime64 |  |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_cs_consensus_exceed/")
```
