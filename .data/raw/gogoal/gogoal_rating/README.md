---
matrix_schema:
  symbol_col: gg_rating_code
  form: OV
  field_roles:
    symbol: gg_rating_code
---

# gogoal_rating (Go-Goal评级表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_gogoal_rating` | 类型: snapshot | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| gg_rating_code | Go-Goal评级代码 | varchar |  |
| gg_rating_content | Go-Goal评级内容 | varchar |  |
| gg_rating_strength | Go-Goal评级强度 | varchar |  |

## 枚举值定义与算法说明

### gg_rating_code (Go-Goal评级代码)

```
评级代码 评级内容 评级强度
1 卖出 0
2 减持（派发） 0.25
3 中性 0.5
5 增持（收集） 0.75
7 买入 1
0 未知 NULL
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/gogoal_rating/all.parquet')
```
