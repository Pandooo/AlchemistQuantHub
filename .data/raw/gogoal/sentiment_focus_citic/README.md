---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_date
  symbol_col: industry_code
  form: OTV
  field_roles:
    ann_date: con_date
    biz_date: con_date
    symbol: industry_code
---

# sentiment_focus_citic (中信行业市场关注度)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_focus_citic` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| industry_code | 行业代码 | varchar |  |
| industry_name | 行业名称 | varchar |  |
| industry_level | 行业级别 | int |  |
| con_date | 预测日期 | date |  |
| relative_report_num_10d | 行业10日相对报告量 | numeric |  |
| relative_report_num_25d | 行业25日相对报告量 | numeric |  |
| relative_report_num_75d | 行业75日相对报告量 | numeric |  |

## 枚举值定义与算法说明

### industry_level (行业级别)

```
代码 层级
1 一级
2 二级
3 三级
```

### relative_report_num_10d (行业10日相对报告量)

```
算法说明：行业N日相对报告量=Mean(行业内“个股相对报告量”)。
”个股相对报告量“取自行业成份股N日个股相对报告数加总
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/sentiment_focus_citic/2024.parquet')
```

## 已知限制

- [matrix-build 注意 2026-05-29] raw 已是行业/指数维度聚合指标，字段中的成分股/样本股含义来自 GoGoal 计算口径。转 matrix 时必须保留 index_code/industry_code/industry_level，不得把它当股票级明细重新展开。
