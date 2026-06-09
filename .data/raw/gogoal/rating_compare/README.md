---
matrix_schema:
  symbol_col: organ_id
  form: OV
  field_roles:
    symbol: organ_id
---

# rating_compare (卖方评级对照表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_rating_compare` | 类型: snapshot | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_infomation）中的organ_id |
| organ_name | 机构简称 | varchar | 对应机构信息表（rpt_organ_infomation）中的organ_name |
| organ_rating_code | 卖方评级代码 | varchar |  |
| organ_rating_content | 卖方评级内容 | varchar |  |
| gg_rating_code | Go-Goal评级代码 | varchar | 对应Go-Goal评级表（rpt_gogoal_rating）中的gg_rating_code |
| gg_rating_content | Go-Goal评级内容 | varchar |  |

## 枚举值定义与算法说明

### gg_rating_code (Go-Goal评级代码)

```
评级代码 评级内容
1 卖出
2 减持（派发）
3 中性
5 增持（收集）
7 买入
0 未知
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/rating_compare/all.parquet')
```
