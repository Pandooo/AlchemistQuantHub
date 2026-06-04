---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# prob_below (可能低预期信息提示表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_prob_below_stock` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| report_year | 报表年度 | int |  |
| report_quarter | 报表季度 | int |  |
| declare_date | 公告日期 | date |  |
| information_code | 信息类别代码 | varchar |  |
| information_type | 信息类别描述 | varchar |  |
| information_description | 信息描述 | varchar |  |

## 枚举值定义与算法说明

### report_quarter (报表季度)

```
数值  说明
1  一季度
2  二季度
3  三季度
4  四季度
```

### information_code (信息类别代码)

```
数值	说明
04	核心研究员评级大幅调低
09	核心研究员预期大幅调低
3008	核心研究员评级调降至派发
3009	核心研究员评级调降至卖出
33	同时调低评级
31	同时调低业绩预测
214	分析师调降（可能低预期）
216	核心研究员调降（可能低预期）
35	年报低于核心研究员预期
37	季报低于核心研究员预期
52	机构盈利下调评级不变
53	机构盈利不变评级下调
15	一致预期大幅调低
19	一致评级大幅调低
21	一致预期评级持续调低
11	低于预期(前后比较法)
13	连续低于预期
224	季报周期低于预期
210	业绩预告低于预期（年报）
212	业绩预告低于预期（季报）
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/prob_below/2024.parquet')
```
