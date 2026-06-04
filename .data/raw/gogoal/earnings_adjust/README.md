---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# earnings_adjust (报告盈利预测调整表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_earnings_adjust` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| report_id | 报告ID  | int | 对应卖方预测数据表（rpt_forecast_stk）中的report_id。
 <br/>仅针对个股报告和可信度大于4 |
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| title | 标题 | varchar |  |
| report_type | 报告类型 | int |  |
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_infomation）中的organ_id |
| organ_name | 机构简称 | varchar |  |
| author | 研究员姓名 | varchar |  |
| report_year | 预测年度 | int |  |
| current_create_date | 本次预测日期 | date |  |
| previous_create_date | 上次预测日期 | date |  |
| current_forecast_np | 本次预测净利润 | float | 归属母公司净利润 |
| previous_forecast_np | 上次预测净利润 | float | 归属母公司净利润 |
| np_adjust_rate | 预期净利润调整比率 | float | 归属母公司净利润 |
| np_adjust_mark | 预期净利润调整调整标记 | int | 归属母公司净利润 |
| current_forecast_eps | 本次预测EPS | float |  |
| previous_forecast_eps | 上次预测EPS | float |  |
| eps_adjust_rate | EPS调整比率 | float | 按股本变动摊薄后 |
| is_capital_different | 本次和上次预测股本是否有差异 | int | 本次预测日期与上次预测日期之间是否发生股本变动 |
| eps_adjust_mark | EPS 调整标记 | int | 按股本变动摊薄后 |

## 枚举值定义与算法说明

### report_type (报告类型)

```
代码 中文名
21 非个股报告
22 一般个股报告
23 深度报告
24 调研报告
25 点评报告
26 新股研究
27 简评文章
28 港股研究
98 会议纪要
```

### np_adjust_mark (预期净利润调整调整标记)

```
代码 中文名
1 未调
2 上调
3 下调
NULL 未知
```

### is_capital_different (本次和上次预测股本是否有差异)

```
代码 中文名
0 否
1 是
NULL 未知
```

### eps_adjust_mark (EPS 调整标记)

```
代码	中文名
1	未调
2	上调
3	下调
NULL	未知
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/earnings_adjust/2024.parquet')
```
