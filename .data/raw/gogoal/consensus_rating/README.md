---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_date
  symbol_col: stock_code
  form: OTV
  field_roles:
    ann_date: con_date
    biz_date: con_date
    symbol: stock_code
---

# consensus_rating (个股一致预期评级表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `con_rating_stk` | 类型: by_year | 主键: (stock_code, con_date, con_year)

缓存路径: `.cache/gogoal/consensus_rating/cn_eq_consensus_rating/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| con_date | 一致预期日期 | date |  |
| con_rating_strength | 一致预期评级强度 | float | 数值越大，买入信号越强 |
| con_rating_type | 一致预期评级分类 | int |  |

## 枚举值定义与算法说明

### con_rating_strength (一致预期评级强度)

```
指标注释：一） 用卖方“Go-Goal评级”，买入、增持、中性、减持、卖出赋予分值分别为：1、0.75、0.5、0.25、0，形成“go-goal评级强度”值数列； 
 二） 以” Go-Goal评级强度”值为数列，每个机构只取最新一个有效的评级强度，用一致预期加权算法计算每天的个股“一致预期评级强度”值，推算逻辑为： 
 （1）90天内3家以上加权计算（数据类型1） 注：一致预期净利润和EPS为5家以上; 
 （2）90天内1~2家加权计算（数据类型为2） 
 （3）120天内无评级，记录为“n.a”（数据类型3），只在计算起始日计算； 
 （4）沿用计算（数据类型为4），只覆盖（3）；注：沿用统计日前一天数据；
算法说明：机构影响力和发布时间影响力双重加权计算;
```

### con_rating_type (一致预期评级分类)

```
值定义 说明
1 90天内3家以上加权计算
2 90天内1~2家加权计算
3 120天内无评级，记录为NULL，只在计算起始日计算
4 沿用计算
NULL 未知（个股上市之前的冗余数据，可剔除）
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/gogoal/consensus_rating/cn_eq_consensus_rating/2024.parquet')
```
