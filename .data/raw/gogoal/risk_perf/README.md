---
matrix_schema:
  ann_date_col: trade_date
  biz_date_col: report_date
  symbol_col: stock_code
  form: OTV
  field_roles:
    ann_date: trade_date
    biz_date: report_date
    symbol: stock_code
---

# risk_perf (业绩风险标签)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `fin_stk_risk_perf` | 类型: by_year | 主键: (stock_code, trade_date)

缓存路径: `.cache/gogoal/risk_perf/cn_eq_risk_perf/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| label_item | 标签项 | varchar |  |
| label_name | 标签项名称 | varchar |  |
| label_code | 标签代码 | varchar |  |
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| trade_date | 统计日 | datetime |  |
| report_date | 报表期 | date |  |
| np_ceiling_rate | 净利润上限增速 | numeric |  |
| np_floor_rate | 净利润下限增速 | numeric |  |
| np_rate_ceiling_rate | 本次净利润增速上限较上次净利润增速上限的增长幅度 | numeric |  |
| np_rate_floor_rate | 本次净利润增速下限较上次净利润增速下限的增长幅度 | numeric |  |
| con_np_d3 | 发布日前3个交易日一致预期净利润 | numeric |  |
| np_ceiling | 净利润上限 | numeric |  |
| np_floor | 净利润下限 | numeric |  |
| np_express | 快报净利润 | numeric |  |
| radar_code | 雷达信息代码 | varchar |  |
| radar_name | 雷达信息代码名称 | varchar |  |
| is_valid | 是否有效 | int |  |

## 枚举值定义与算法说明

### label_code (标签代码)

```
代码	中文名
SRP001001	业绩低于预期
SRP006002	业绩预告小幅下调
SRP006003	业绩预告大幅下调
SRP035003	业绩预告低于预期
SRP036003	业绩快报低于预期
```

### is_valid (是否有效)

```
代码 中文名
0 否
1 是
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/gogoal/risk_perf/cn_eq_risk_perf/2024.parquet')
```
