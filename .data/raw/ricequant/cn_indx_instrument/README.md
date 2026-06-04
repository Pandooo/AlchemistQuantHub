---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_indx_instrument — 中国指数合约基础信息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.all_instruments(type='INDX')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/generic-api

## 用途

提供 A 股及衍生指数的合约级元数据，用于:

- 按 `order_book_id` 检索指数基本信息 (名称、交易所、状态)
- 获取指数基准日期和基点 (如沪深300基准日 2004-12-31, 基点 1000)
- 筛选 Active/Delisted 指数，区分交易所指数与非交易所内部指数
- 作为 `get_price()` / `index_components()` / `index_weights()` 等行情和成分接口的 ID 索引

## 数据概况

| 维度 | 值 |
|------|-----|
| 合约数量 | 7,835 |
| 文件 | `snapshot.parquet` |
| 数据类型 | 快照 (全量静态，非时序) |
| 快照时间 | 2026-04-30 |
| 交易所分布 | 无标识 6,350 / 上交所(XSHG) 1,035 / 深交所(XSHE) 450 |
| 状态分布 | Active 7,083 / Delisted 654 (另有少量其他状态) |

## 目录结构

```
cn_indx_instrument/
├── README.md              本文件
└── snapshot.parquet        全量快照 (7,835 行 × 15 列)
```

## 字段定义

| # | 字段名 | 米筐原始名 | 类型 | 说明 | 示例 |
|---|--------|-----------|------|------|------|
| 1 | order_book_id | order_book_id | object | 米筐合约代码 | 000300.XSHG |
| 2 | symbol | symbol | object | 指数中文简称 | 沪深300 |
| 3 | abbrev_symbol | abbrev_symbol | object | 拼音缩写 | HS300 |
| 4 | exchange | exchange | object | 交易所代码 (XSHG/XSHE/空) | XSHG |
| 5 | status | status | object | 合约状态 | Active / Delisted |
| 6 | type | type | object | 合约类型，固定为 INDX | INDX |
| 7 | listed_date | listed_date | object | 发布日期 | 2005-04-08 |
| 8 | de_listed_date | de_listed_date | object | 终止日期 (Active 为空) | 0000-00-00 |
| 9 | base_date | base_date | object | 指数基准日期 | 2004-12-31 |
| 10 | base_point | base_point | float64 | 指数基点值 | 100.0 / 1000.0 |
| 11 | index | index | float64 | 指数序号 | — |
| 12 | underlying_symbol | underlying_symbol | object | 底层标的代码 | — |
| 13 | round_lot | round_lot | float64 | 最小交易单位 | 1.0 |
| 14 | market_tplus | market_tplus | float64 | T+N 交易制度 | 0.0 / 1.0 |
| 15 | trading_hours | trading_hours | object | 交易时段描述 | — |

## 主键

`order_book_id` — 全局唯一，格式为 `{数字代码}.{交易所后缀}`。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
1. **exchange 为空占比 81%**: 7,835 个指数中 6,350 个 exchange 字段为空，这些是米筐内部编制的非交易所指数，无法通过交易所行情接口获取
2. **快照无历史版本**: 仅反映最新状态，无法回溯某一历史时点的指数列表变化 (如新增/退市时间线)
3. **日期字段为字符串**: `listed_date` / `de_listed_date` / `base_date` 均为 object 类型，使用时需手动转换为 datetime
4. **部分字段稀疏**: `abbrev_symbol`、`underlying_symbol`、`trading_hours` 等字段在大量记录中为空

## 使用示例

```python
import pandas as pd

# 加载快照
df = pd.read_parquet('.cache/ricequant/cn_indx_instrument/snapshot.parquet')

# 筛选上交所活跃指数
shg_active = df[(df['exchange'] == 'XSHG') & (df['status'] == 'Active')]

# 查找沪深300基本信息
hs300 = df[df['order_book_id'] == '000300.XSHG']
print(hs300[['symbol', 'base_date', 'base_point']])
# symbol: 沪深300, base_date: 2004-12-31, base_point: 1000.0

# 获取所有交易所指数 (排除内部指数)
exchange_indices = df[df['exchange'].notna() & (df['exchange'] != '')]
```
