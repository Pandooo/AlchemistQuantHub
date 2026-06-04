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

# risk_delisting (退市风险标签)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `fin_stk_risk_delisting` | 类型: by_year | 主键: (stock_code, trade_date)

缓存路径: `.cache/gogoal/risk_delisting/cn_eq_risk_delisting/`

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
| change_reason | 变更原因 | varchar |  |
| notice_type | 交易提示类型 | varchar |  |
| audit_opinions | 审计意见 | varchar |  |
| is_valid | 是否有效 | int |  |

## 枚举值定义与算法说明

### label_code (标签代码)

```
代码	中文名
SRE035001	可能退市风险
SRE017001	未正常通过审计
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
df = pd.read_parquet('.cache/gogoal/risk_delisting/cn_eq_risk_delisting/2024.parquet')
```
