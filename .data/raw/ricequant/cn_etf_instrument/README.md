---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_etf_instrument — ETF 合约基础信息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.all_instruments(type='ETF')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/generic-api
- **数据性质**: 快照型，调用时返回全量合约列表，无历史状态变更
- **快照时间**: 2026-04-30

## 用途

- ETF 合约主数据查询：代码、简称、交易所、上市/退市状态
- 关联跟踪标的指数（`underlying_order_book_id`）
- 构建 ETF 可交易池（按 status/listed_date 过滤）
- ETF 行情获取的前置：通过 `order_book_id` 调用 `get_price` 获取日线/分钟线/tick
- 场内基金五档行情和 IOPV 实时估值的入口

## 数据概况

| 维度 | 值 |
|------|-----|
| 合约数量 | 1,682 只 |
| 交易所分布 | 上交所 (XSHG) 965, 深交所 (XSHE) 717 |
| 状态分布 | Active 1,505 / Delisted 125 / Unknown 52 |
| 上市日期范围 | 2005-02-23 ~ 2026-05-08 |
| 交易制度 | T+0（`market_tplus=0`） |

## 目录结构

```
cn_etf_instrument/
├── README.md            本文件
└── snapshot.parquet     全量快照 (1,682 行 × 17 列)
```

## 字段定义

| # | 字段 | 米筐原始名 | 类型 | 说明 |
|---|------|-----------|------|------|
| 1 | order_book_id | order_book_id | string | 米筐合约代码，格式如 `510300.XSHG` |
| 2 | symbol | symbol | string | 基金简称 |
| 3 | abbrev_symbol | abbrev_symbol | string | 拼音缩写简称 |
| 4 | exchange | exchange | string | 交易所 (`XSHG` 上交所 / `XSHE` 深交所) |
| 5 | status | status | string | 合约状态 (`Active` / `Delisted` / `Unknown`) |
| 6 | type | type | string | 证券类型，固定值 `ETF` |
| 7 | listed_date | listed_date | string | 上市日期 (YYYY-MM-DD) |
| 8 | de_listed_date | de_listed_date | string | 退市日期 (YYYY-MM-DD)，未退市为空 |
| 9 | establishment_date | establishment_date | string | 基金成立日期 |
| 10 | board_type | board_type | int64 | 板块类型 |
| 11 | underlying_order_book_id | underlying_order_book_id | string | 跟踪标的指数代码 |
| 12 | underlying_name | underlying_name | string | 跟踪标的指数名称 |
| 13 | round_lot | round_lot | int64 | 最小交易单位（手） |
| 14 | least_redeem | least_redeem | float64 | 最小赎回份额 |
| 15 | market_tplus | market_tplus | int64 | T+N 交易制度 (ETF 固定为 0) |
| 16 | trading_hours | trading_hours | string | 交易时段 |
| 17 | trading_code | trading_code | string | 交易代码 |

> 注: ETF 无 `secu_code` 列，`order_book_id` 即为唯一标识。

## 主键

`order_book_id` — 每只 ETF 唯一，格式 `{数字代码}.{交易所后缀}`

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
- **快照型无历史**: 仅反映调用时刻的最新状态，无法回溯某日的合约列表
- **Unknown 状态**: 52 只合约状态为 Unknown，可能为待上市或数据缺失
- **board_type 含义不明**: 官方文档未详细说明 board_type 各数值的业务语义
- **establishment_date 与 listed_date 区别**: 成立日期为基金法律主体成立日，上市日期为交易所挂牌交易日，两者可能不同

## 使用示例

```python
import pandas as pd

# 加载快照
df = pd.read_parquet('.cache/ricequant/cn_etf_instrument/snapshot.parquet')

# 筛选当前活跃的上交所 ETF
active_sh = df[(df['status'] == 'Active') & (df['exchange'] == 'XSHG')]

# 查找跟踪沪深300的 ETF
hs300_etfs = df[df['underlying_order_book_id'] == '000300.XSHG']

# 获取某只 ETF 的行情 (需 rqdatac)
import rqdatac
rqdatac.init()
prices = rqdatac.get_price('510300.XSHG', start_date='2025-01-01', end_date='2025-12-31', fields=['close'])
```
