---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
---

# cn_cs_quote_1d — A股日线行情 (未复权)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_price(frequency='1d', adjust_type='none')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **Bar 数据字段文档**: https://www.ricequant.com/doc/rqdata/python/generic-api#bar-数据
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 用途

A 股全市场日度 OHLCV 行情数据，未复权价格。适用于量化策略回测、因子构建、涨跌停判断等场景。使用时需配合 `cn_cs_adj_factor` 数据集进行前复权或后复权计算。

## 数据概况

- **覆盖范围**: 2005-01 ~ 2026-04
- **标的数量**: ~5200 只 A 股 (逐年增加，2005 年 ~1400 只 → 2026 年 ~5200 只)
- **总行数**: 15,742,986
- **总大小**: 413 MB
- **分区**: 按年 ({year}.parquet)，共 22 个文件

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_quote_1d/
├── 2005.parquet
├── 2006.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| secu_code | object | order_book_id (转换后) | 证券代码 (000001.SZ 格式，由米筐 order_book_id 转换) |
| date | datetime64[ns] | date (index) | 交易日期 |
| open | float64 | open | 开盘价 (未复权，元) |
| high | float64 | high | 最高价 (未复权，元) |
| low | float64 | low | 最低价 (未复权，元) |
| close | float64 | close | 收盘价 (未复权，元) |
| prev_close | float64 | prev_close | 前收盘价 (交易所披露的原始昨收价，元) |
| volume | float64 | volume | 成交量 (股) |
| total_turnover | float64 | total_turnover | 成交额 (元) |
| num_trades | float64 | num_trades | 成交笔数 |
| limit_up | float64 | limit_up | 涨停价 (元) |
| limit_down | float64 | limit_down | 跌停价 (元) |

## 主键

`(secu_code, date)` — 每只股票每个交易日唯一一行。

## 已知限制

- **未复权价格**: `adjust_type='none'`，所有价格字段均为未复权原始价格，需配合 `cn_cs_adj_factor` 数据集做前/后复权计算
- **prev_close 不可复权**: prev_close 是交易所披露的原始昨收价，米筐官方文档明确说明复权方法对该字段无效
- **停牌日无记录**: `get_price` 默认 `skip_suspended=True`，停牌日不产生行情记录；判断是否停牌需配合 `is_suspended` API
- **num_trades 历史缺失**: 成交笔数 (num_trades) 仅 2021-06-25 起可用，之前日期该字段为 NaN
- **不含 B 股**: 取数参数 `type='CS'` 仅覆盖 A 股，不包含 B 股标的
- **配额限制**: 米筐 RQData 每日流量配额 1 GB，全量初始化需多日分批完成

## 使用示例

```python
import pandas as pd

# 读取单年数据
df = pd.read_parquet('.cache/ricequant/cn_cs_quote_1d/2025.parquet')

# 取某只股票全年行情
stock = df[df['secu_code'] == '000001.SZ'].sort_values('date')
print(stock[['date', 'open', 'close', 'volume']].head())

# 配合复权因子计算后复权价
adj = pd.read_parquet('.cache/ricequant/cn_cs_adj_factor/2025.parquet')
merged = df.merge(adj[['secu_code', 'date', 'adj_factor']], on=['secu_code', 'date'], how='left')
merged['close_adj'] = merged['close'] * merged['adj_factor']
```
