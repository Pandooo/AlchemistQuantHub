---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# prob_excess (可能超预期信息提示表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_prob_excess_stock` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| report_year | 报告年度 | int |  |
| report_quarter | 报表季度 | int |  |
| declare_date | 公告日期 | date |  |
| information_code | 信息类别代码 | int |  |
| information_type | 信息类别描述 | varchar |  |
| information_description | 信息描述 | varchar |  |

## 枚举值定义与算法说明

### report_quarter (报表季度)

```
数值 说明
1 一季度
2 二季度
3 三季度
4 年度
```

### information_code (信息类别代码)

```
数值 说明
215 核心研究员调升
213 分析师调升
209 业绩预告超预期（年报）
211 业绩预告超预期（季报）
2011 文本标题超预期
2012 文本摘要超预期
229 本期财报业绩同比增速超年度一致预期业绩同比增速
230 本次预告业绩同比增速超年度一致预期业绩同比增速
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/prob_excess/2024.parquet')
```
