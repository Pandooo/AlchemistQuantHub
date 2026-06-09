---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_year
  biz_date_is_year: true
  symbol_col: industry_code
  form: OTV
  field_roles:
    ann_date: con_date
    biz_date: con_year
    symbol: industry_code
---

# sentiment_diver_citic (中信行业市场分歧度)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_diver_citic` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| industry_code | 行业代码 | varchar |  |
| industry_name | 行业名称 | varchar |  |
| industry_level | 行业级别 | int |  |
| con_date | 预测日期 | date |  |
| con_year | 预测年度 | int | 例：2007，2008 |
| eps_diver | 行业每股收益分岐度 | numeric |  |
| np_diver | 行业净利润分岐度 | numeric |  |

## 枚举值定义与算法说明

### industry_level (行业级别)

```
代码 层级
1 一级
2 二级
3 三级
```

### con_year (预测年度)

```
‘con_year'（预期年度）基准年每年5月1日进行调整，5月1日之前基准年为前年，5月1日后基准年为去年。例如：2016年4月30日，由于上市公司年报还未全部发布，则基准年为2014年；2016年5月1日起，基准年变为2015年。
```

### eps_diver (行业每股收益分岐度)

```
行业每股收益分歧度=∑（个股每股收益标准差 / (个股一致预期每股收益)）*k 其中：K为成份股权重,默认为总市值加权
```

### np_diver (行业净利润分岐度)

```
行业净利润分歧度=∑（个股净利润标准差 / (个股一致预期净利润)）*k 其中：K为成份股权重,默认为总市值加权
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/sentiment_diver_citic/2024.parquet')
```

## 已知限制

- [matrix-build 注意 2026-05-29] raw 已是行业/指数维度聚合指标，字段中的成分股/样本股含义来自 GoGoal 计算口径。转 matrix 时必须保留 index_code/industry_code/industry_level，不得把它当股票级明细重新展开。
