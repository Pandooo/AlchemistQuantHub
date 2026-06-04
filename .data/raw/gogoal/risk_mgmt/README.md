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

# risk_mgmt (经营风险标签)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `fin_stk_risk_mgmt` | 类型: by_year | 主键: (stock_code, trade_date)

缓存路径: `.cache/gogoal/risk_mgmt/cn_eq_risk_mgmt/`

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
| inv_na | 存货/净资产 | numeric |  |
| goodwill_na | 商誉/净资产 | numeric |  |
| other_rec_na | 其他应收款（合计）/净资产 | numeric |  |
| score | 确定性总评分 | numeric |  |
| debt_asset_ratio | 最新财报资产负债率 | numeric |  |
| int_multiplier | 已获利息倍数 | numeric |  |
| quick_ratio | 速动比率 | numeric |  |
| profit_score | 业绩评分 | numeric |  |
| is_valid | 是否有效 | int |  |

## 枚举值定义与算法说明

### label_code (标签代码)

```
代码	中文名
SRS027001	流动性偏紧
SRS028001	较高杠杆
SRS029001	资产减值风险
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
df = pd.read_parquet('.cache/gogoal/risk_mgmt/cn_eq_risk_mgmt/2024.parquet')
```
