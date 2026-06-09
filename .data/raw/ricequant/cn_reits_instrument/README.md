---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_reits_instrument — 中国公募 REITs 合约基础信息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.all_instruments(type='REITs')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/generic-api

## 用途

中国公募 REITs (Real Estate Investment Trusts, 不动产投资信托基金) 全市场合约清单。用于构建 REITs 品种的可投资域 (universe)、获取底层资产信息、过滤交易状态、以及通过 `order_book_id` 拉取行情数据 (`rqdatac.get_price`)。

## 数据概况

| 维度 | 值 |
|------|-----|
| 数据类型 | 快照 (snapshot) |
| 快照时间 | 2026-04-30 |
| 合约总数 | 82 只 |
| 交易所分布 | 上交所 (XSHG) 55 / 深交所 (XSHE) 27 |
| 状态分布 | Active 81 / Unknown 1 |
| 上市日期范围 | 2021-06-21 ~ 2026-04-29 |
| 底层资产类型 | 产业园区 / 仓储物流 / 高速公路 / 污水处理 / 保障房 / 能源等 |

中国公募 REITs 市场始于 2021-06-21 (首批 9 只上市)。

## 目录结构

```
cn_reits_instrument/
├── README.md             本文件
└── snapshot.parquet      全量合约快照 (82 行 × 18 列)
```

## 字段定义

| # | 字段 | 类型 | 米筐原始名 | 说明 |
|---|------|------|-----------|------|
| 1 | order_book_id | object | order_book_id | 米筐合约代码 (如 508000.XSHG) |
| 2 | secu_code | object | secu_code | 证券代码 (纯数字, 如 508000) |
| 3 | symbol | object | symbol | 基金全称 |
| 4 | abbrev_symbol | object | abbrev_symbol | 基金简称缩写 |
| 5 | exchange | object | exchange | 交易所 (XSHG=上交所, XSHE=深交所) |
| 6 | status | object | status | 合约状态 (Active / Unknown) |
| 7 | type | object | type | 品种类型, 固定值 REITs |
| 8 | listed_date | object | listed_date | 上市日期 (YYYY-MM-DD) |
| 9 | de_listed_date | object | de_listed_date | 退市日期 (YYYY-MM-DD, 在市为空) |
| 10 | establishment_date | object | establishment_date | 基金成立日期 |
| 11 | board_type | int64 | board_type | 板块类型 (整型编码) |
| 12 | underlying_order_book_id | object | underlying_order_book_id | 底层资产合约代码 |
| 13 | underlying_name | object | underlying_name | 底层资产名称 (描述底层资产项目) |
| 14 | round_lot | int64 | round_lot | 最小交易单位 (手) |
| 15 | least_redeem | float64 | least_redeem | 最小赎回份额 |
| 16 | market_tplus | int64 | market_tplus | T+N 交易制度 |
| 17 | trading_hours | object | trading_hours | 交易时段 |
| 18 | trading_code | object | trading_code | 交易代码 |

## 主键

`order_book_id` — 米筐体系内全局唯一合约标识。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
- 快照型数据, 不含历史变更记录 (如历史上市/退市事件需另行拉取)
- `status=Unknown` 的 1 只合约可能为新上市尚未激活或数据延迟
- `de_listed_date` 对在市合约为空值, 非空表示已退市
- `board_type` 为整型编码, 具体含义参见米筐文档
- REITs 底层资产类型未独立成字段, 需从 `underlying_name` 文本解析

## 使用示例

```python
import pandas as pd

# 加载快照
df = pd.read_parquet('.cache/ricequant/cn_reits_instrument/snapshot.parquet')

# 筛选在市合约
active = df[df['status'] == 'Active']

# 按交易所统计
print(active.groupby('exchange').size())

# 获取底层资产为高速公路的 REITs
highway = df[df['underlying_name'].str.contains('高速', na=False)]

# 用 order_book_id 拉取行情
import rqdatac
rqdatac.get_price(
    highway['order_book_id'].tolist(),
    start_date='2024-01-01',
    end_date='2024-12-31',
    fields=['close', 'volume'],
)
```
