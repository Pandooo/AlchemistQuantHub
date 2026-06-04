---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# report_capital (报告股本表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_report_capital` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| report_id | 报告ID | int | 对应卖方预测数据表（rpt_forecast_stk）中的report_id字段 |
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| title | 标题 | varchar |  |
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_information）中的organ_id |
| organ_name | 机构简称 | varchar |  |
| author | 研究员姓名 | varchar |  |
| create_date | 撰写日期 | date |  |
| report_year | 预测年度 | int |  |
| report_capital | 报告股本 | float |  |
| real_capital | 财报股本 | float | 最新期财报披露的股本 |
| is_capital_change | 是否预测有股本变动 | int |  |

## 枚举值定义与算法说明

### report_capital (报告股本)

```
1、参考报告中给出的详细股本录入；如考虑增发、重组等股本变动情况，先按研究员考虑变动后的股本录入，研究员给出来的考虑为区间性股本按大的股本来录入；研究员未给出变动股本数时，再依据事件公告推算变动后的股本录入。
2、新股按发行后股本摘录。
3、报告无任何参考时，直接调取报告当日股本录入
```

### is_capital_change (是否预测有股本变动)

```
代码 中文名
0 预期无股本变动，或研究员预期的股本变动已经完成，报告对应EPS已按报告日股本进行摊薄调整处理
1 预期有股本变动，表示未来可能面临增发、债转股等事件，因此最新股本与预测年股本可能存在差异，并造成EPS摊薄差异
NULL 未知
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/report_capital/2024.parquet')
```
