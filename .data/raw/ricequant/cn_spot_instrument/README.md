---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_spot_instrument — 中国现货合约基础信息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

| 项目 | 说明 |
|------|------|
| **提供商** | 米筐 RQData |
| **API** | `rqdatac.all_instruments(type='Spot')` |
| **官方文档** | https://www.ricequant.com/doc/rqdata/python/generic-api |
| **数据类型** | 快照 (snapshot) |
| **快照时间** | 2026-04-30 |

## 用途

提供上海黄金交易所 (SGEX) 全部贵金属现货合约的基础属性信息，包括合约代码、交易所、合约乘数、保证金率、交易时段等。可用于：

- 现货合约筛选与枚举
- 行情获取的标的池构建（配合 `get_price(type='Spot')` 拉取现货行情）
- 合约参数查询（保证金率、合约乘数、最小交易单位）

## 数据概况

| 维度 | 数值 |
|------|------|
| **合约数量** | 19 个 |
| **交易所** | 上海黄金交易所 (SGEX) |
| **品种** | 黄金 (Au99.99 / Au99.95 / Au100g 等) + 白银 (Ag(T+D) 等) |
| **上市日期范围** | 2002-10-30 ~ 2019-10-14 |
| **列数** | 12 |

部分合约为延期交割合约 (T+D)，含保证金交易。

## 目录结构

```
cn_spot_instrument/
├── snapshot.parquet          现货合约基础信息 (19 rows × 12 cols)
└── README.md                 本文件
```

## 字段定义

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| order_book_id | object | order_book_id | 米筐合约代码 (主键) |
| secu_code | object | secu_code | 标准合约代码 |
| symbol | object | symbol | 合约简称 (如 Au99.99 / Ag(T+D)) |
| exchange | object | exchange | 交易所代码 (SGEX = 上海黄金交易所) |
| type | object | type | 合约类型 (固定为 Spot) |
| listed_date | object | listed_date | 上市日期 (2002-10-30 ~ 2019-10-14) |
| de_listed_date | object | de_listed_date | 退市日期 (在市合约为空) |
| contract_multiplier | int64 | contract_multiplier | 合约乘数 |
| margin_rate | float64 | margin_rate | 保证金率 |
| round_lot | int64 | round_lot | 最小交易单位 (手) |
| market_tplus | int64 | market_tplus | T+N 交割日 |
| trading_hours | object | trading_hours | 交易时段 |

## 主键

`order_book_id` — 米筐合约代码，唯一标识每个现货合约。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
- 仅覆盖上海黄金交易所 (SGEX)，不含其他现货交易所
- 仅贵金属品种 (黄金 + 白银)，不含大宗商品现货
- 快照型数据，不追踪合约属性的历史变更
- `de_listed_date` 对在市合约为空值，无法区分"永续合约"与"未记录退市日期"
- `listed_date` 为 object 类型字符串，使用时需转换为 datetime

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/ricequant/cn_spot_instrument/snapshot.parquet')

# 查看所有在市合约
active = df[df['de_listed_date'].isna()]
print(f"在市合约数: {len(active)}")

# 筛选黄金合约
gold = df[df['symbol'].str.startswith('Au')]
print(gold[['order_book_id', 'symbol', 'contract_multiplier', 'margin_rate']])

# 配合 rqdatac 获取现货行情
# import rqdatac
# rqdatac.get_price(gold['order_book_id'].tolist(), start_date='2025-01-01', end_date='2025-12-31')
```
