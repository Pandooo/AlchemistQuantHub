---
matrix_schema:
  ann_date_col: trade_date
  biz_date_col: trade_date
  symbol_col: stock_code
  form: OTV
  field_roles:
    ann_date: trade_date
    biz_date: trade_date
    symbol: stock_code
---

# stk_daily (股票历史行情（日频）)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `qt_stk_daily` | 类型: by_year | 主键: (stock_code, trade_date)

缓存路径: `.cache/gogoal/stk_daily/cn_eq_stk_daily/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| trade_date | 交易日期 | date |  |
| exchange | 市场代码 | varchar |  |
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| tcap | 总市值 | numeric | 单位：万元 |
| mcap | 流通市值 | numeric | 单位：万元 |
| volume | 成交量 | numeric | 单位：股 |
| amount | 成交金额 | numeric | 单位：元 |
| deals | 成交笔数 | numeric | （暂不可用） 单位：笔 |
| turnover_rate | 换手率 | numeric | % |
| change_rate | 涨跌幅 | numeric | % |
| amplitude | 振幅 | numeric | % |
| high | 最高价 | numeric | 单位：元 |
| low | 最低价 | numeric | 单位：元 |
| topen | 开盘价 | numeric | 单位：元 |
| tclose | 收盘价 | numeric | 单位：元 |
| lclose | 前收盘价 | numeric | 单位：元 |
| average | 均价 | numeric | 单位：元 |
| matiply_ratio | 后复权系数 | numeric |  |
| backward_adjratio | 连乘系数 | numeric |  |
| is_valid | 是否有效 | int |  |

## 枚举值定义与算法说明

### exchange (市场代码)

```
代码    中文名
001001 上海证券交易所
001002 深圳证券交易所
```

### matiply_ratio (后复权系数)

```
可计算后复权价
后复权价=收盘价*后复权系数
```

### backward_adjratio (连乘系数)

```
可计算前复权价
前复权价=收盘价/前复权系数
其中，前复权系数为大于该交易日的去重后的连乘系数（不等于当前交易日的连乘系数）的乘积
注：当前复权系数为空时，计算按1处理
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
df = pd.read_parquet('.cache/gogoal/stk_daily/cn_eq_stk_daily/2024.parquet')
```
