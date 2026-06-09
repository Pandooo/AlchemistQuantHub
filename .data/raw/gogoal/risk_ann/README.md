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

# risk_ann (公告风险标签)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `fin_stk_risk_ann` | 类型: by_year | 主键: (stock_code, trade_date)

缓存路径: `.cache/gogoal/risk_ann/cn_eq_risk_ann/`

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
| title | 标题 | varchar |  |
| ann_type | 监管问询类型（公告类型） | varchar |  |
| event_type | 事件类型 | varchar |  |
| holding_amount | 持股数量 | numeric |  |
| pledge_ratio | 大股东累计质押占所持有比例 | numeric |  |
| pledge_amount | 质押或冻结的股份数量 | numeric |  |
| reduce_times | 减持次数 | numeric |  |
| reduce_amount | 累计减持股数 | numeric |  |
| rank | 排序 | int |  |
| is_valid | 是否有效 | int |  |

## 枚举值定义与算法说明

### label_code (标签代码)

```
代码	中文名
SRE011001	违规诉讼
SRE013002	大股东连续减持
SRE030001	大股东质押比例高
SRE032001	信披风险
SRE036001	资产减值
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
df = pd.read_parquet('.cache/gogoal/risk_ann/cn_eq_risk_ann/2024.parquet')
```
