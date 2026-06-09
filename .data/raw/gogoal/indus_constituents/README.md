---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# indus_constituents (行业成分股表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `qt_indus_constituents` | 类型: by_year | 主键: (stock_code, into_date)

缓存路径: `.cache/gogoal/indus_constituents/cn_eq_indus_constituents/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| industry_code | 行业代码 | varchar |  |
| industry_name | 行业名称 | varchar |  |
| industry_level | 行业级别 | int |  |
| standard_code | 分类标准代码 | varchar |  |
| standard_name | 分类标准名称 | varchar |  |
| into_date | 入选日期 | date |  |
| out_date | 剔除日期 | date |  |
| use_status | 是否最新成分股 | int |  |

## 枚举值定义与算法说明

### industry_name (行业名称)

```
成分股行业名称按该股票入选时的行业名称，由于行业名称变更会存在不一致的情况，如需行业名称一致需要关联行业分类标准表（qt_indus_categories）
```

### industry_level (行业级别)

```
代码 层级
1    一级
2    二级
3    三级
```

### standard_code (分类标准代码)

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

### use_status (是否最新成分股)

```
代码	名称
0	否
1	是
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/gogoal/indus_constituents/cn_eq_indus_constituents/2024.parquet')
```

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是行业成分股事件/状态表。转 matrix 前必须确认 into_date/use_status 与退出语义，先还原完整事件日行业成分状态；禁止只保留进入事件。
