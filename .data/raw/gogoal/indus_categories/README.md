---
matrix_schema:
  symbol_col: industry_code
  form: OV
  field_roles:
    symbol: industry_code
---

# indus_categories (行业分类标准表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `qt_indus_categories` | 类型: snapshot | 主键: ()

缓存路径: `.data/raw/gogoal/indus_categories/all.parquet/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| standard_code | 行业分类标准代码 | varchar |  |
| standard_name | 行业分类标准名称 | varchar |  |
| industry_code | 行业代码 | varchar |  |
| industry_name | 行业名称 | varchar |  |
| industry_level | 行业级别 | int |  |
| industry_price_code | 行业行情代码 | varchar |  |
| use_status | 使用状态 | int |  |

## 枚举值定义与算法说明

### standard_code (行业分类标准代码)

```
代码 名称
444 申银万国二级行业
464 申银万国一级行业
424 申银万国三级行业
504 GICS一级行业
504 GICS二级行业
905 中信证券一级行业
905 中信证券二级行业
906 中信证券三级行业
908 中金一级行业
908 中金二级行业
908 中金三级行业
```

### industry_level (行业级别)

```
代码 层级
1    一级
2    二级
3    三级
```

### industry_price_code (行业行情代码)

```
对应行业行情查询代码，只提供申万一二级行业和GICS行业指数代码和行情代码的对应情况。
```

### use_status (使用状态)

```
代码 中文名
0    未使用
1    使用中
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/indus_categories/all.parquet')
```
