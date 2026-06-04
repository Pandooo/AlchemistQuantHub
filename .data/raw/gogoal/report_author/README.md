---
matrix_schema:
  symbol_col: report_id
  form: OV
  field_roles:
    symbol: report_id
---

# report_author (研报与研究员对应表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_report_author` | 类型: snapshot | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| report_id | 报告ID | int | 对应卖方预测数据表（rpt_forecast_stk）中的report_id |
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_infomation）中的organ_id |
| organ_name | 机构简称 | varchar |  |
| author_id | 研究员ID | int |  |
| author | 研究员姓名 | varchar |  |
| is_main | 是否主撰写人 | int |  |
| rank | 作者位序 | int | 第几作者 2010年11月23日启用 |
| author_number | 作者数量 | int |  |

## 枚举值定义与算法说明

### is_main (是否主撰写人)

```
代码 中文名
0 否
1 是
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/report_author/all.parquet')
```
