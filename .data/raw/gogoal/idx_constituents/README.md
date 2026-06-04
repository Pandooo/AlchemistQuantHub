---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# idx_constituents (指数成分股表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `qt_idx_constituents` | 类型: by_year | 主键: (stock_code, into_date)

缓存路径: `.cache/gogoal/idx_constituents/cn_eq_idx_constituents/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| index_code | 指数代码 | varchar |  |
| index_name | 指数简称 | varchar |  |
| stock_code | 入选股票代码 | varchar |  |
| stock_name  | 股票简称 | varchar |  |
| into_date | 入选日期 | date |  |
| out_date | 剔除日期 | date |  |
| use_status | 使用状态 | int |  |
| first_entrydate | 首次入库日期 | date |  |
| out_declaredate | 剔除公告日 | date |  |
| is_valid | 是否有效 | int |  |

## 枚举值定义与算法说明

### use_status (使用状态)

```
代码 中文名
0    否
1    是
```

### is_valid (是否有效)

```
代码 中文名
0    否
1    是
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/gogoal/idx_constituents/cn_eq_idx_constituents/2024.parquet')
```

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是指数成分股事件/状态表。转 matrix 前必须确认 into_date/use_status 与退出语义，先还原完整事件日成分状态；禁止只保留进入事件。
