---
matrix_schema:
  symbol_col: exchange
  form: OV
  field_roles:
    symbol: exchange
---

# trade_date (交易日期表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `qt_trade_date` | 类型: snapshot | 主键: ()

缓存路径: `.data/raw/gogoal/trade_date/all.parquet/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| exchange | 市场代码 | varchar |  |
| trade_date | 交易日期 | datetime |  |
| is_trade_date | 是否交易日 | int |  |
| vtrade_date | 最后有效交易日 | datetime |  |
| ltrade_date | 上一个交易日 | datetime |  |
| ntrade_date | 下一个交易日 | datetime |  |

## 枚举值定义与算法说明

### exchange (市场代码)

```
代码	中文名
001001	上海证券交易所
001002	深圳证券交易所
```

### is_trade_date (是否交易日)

```
代码	中文名
0	否
1	是
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/trade_date/all.parquet')
```
