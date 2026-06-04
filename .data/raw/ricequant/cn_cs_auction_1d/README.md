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

# cn_cs_auction_1d — A股盘后固定价格交易

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_auction_info()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录 A 股盘后固定价格交易（收盘后以当日收盘价撮合的交易）的每日成交数据。盘后固定价格交易于 2019 年 8 月起正式推出（沪深交易所），该数据可用于评估尾盘供需、大宗资金流入流出分析。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 数据概况

- **覆盖范围**: 2019-08 ~ 2026-04（制度推出日起）
- **总行数**: 1,581,947
- **总大小**: 约 60 MB
- **分区**: 按年 ({year}.parquet)，共 8 个文件

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_auction_1d/
├── 2019.parquet
├── 2020.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 (000001.SZ 格式) |
| date | datetime64[ns] | 交易日期 |
| close | float64 | 盘后固定价格交易成交价，等于当日收盘价 (元) |
| volume | float64 | 盘后固定价格交易成交量 (股)；当日无盘后成交时为 0 |
| total_turnover | float64 | 盘后固定价格交易成交额 (元)；当日无盘后成交时为 0 |

## 主键

`(secu_code, date)` — 每只股票每个交易日唯一一行。

## 已知限制

- **制度起始限制**: 盘后固定价格交易于 2019-08-09 正式推出，此前无此数据
- **零成交普遍**: 大量股票的盘后成交量/成交额为 0，表示当日没有盘后撮合成功
- **价格无价值信息**: `close` 字段固定等于当日收盘价，无独立价格发现功能
- **北交所不含**: 该机制仅适用于沪深交易所股票
- **配额限制**: 米筐 RQData 每日流量配额 1 GB

## 使用示例

```python
import pandas as pd

# 读取某年盘后固定价格交易数据
df = pd.read_parquet('.cache/ricequant/cn_cs_auction_1d/2025.parquet')

# 过滤有实际盘后成交的记录
active = df[df['volume'] > 0].copy()
print(f"有盘后成交的记录数: {len(active)}, 占比: {len(active)/len(df):.1%}")

# 查看盘后成交额最大的日期
top = active.sort_values('total_turnover', ascending=False).head(10)
print(top[['date', 'secu_code', 'close', 'volume', 'total_turnover']])

# 计算盘后成交占正常交易的比例（需配合 cn_cs_quote_1d）
quote = pd.read_parquet('.cache/ricequant/cn_cs_quote_1d/2025.parquet')
merged = quote.merge(df[['secu_code', 'date', 'total_turnover']],
                     on=['secu_code', 'date'], suffixes=('', '_auction'))
merged['auction_ratio'] = merged['total_turnover_auction'] / merged['total_turnover']
print(merged[['secu_code', 'date', 'auction_ratio']].describe())
```
