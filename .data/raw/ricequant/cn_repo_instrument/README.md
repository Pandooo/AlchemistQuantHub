---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_repo_instrument — 国债逆回购合约基础信息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

| 项目 | 说明 |
|------|------|
| 提供商 | 米筐 RQData |
| API | `rqdatac.all_instruments(type='Repo')` |
| 官方文档 | https://www.ricequant.com/doc/rqdata/python/generic-api |
| 数据类型 | 快照型 (一次性全量, 非时间序列) |

## 用途

沪深两市交易所交易的国债逆回购合约主数据。涵盖不同期限品种 (1天/2天/3天/4天/7天/14天/28天/91天/182天), 上交所代码形如 GC001, 深交所代码形如 R-001。

常用场景:
- 短期资金利率分析 (配合 `get_price` 获取回购行情)
- 货币市场研究
- 回购品种元数据查询

## 数据概况

| 维度 | 数值 |
|------|------|
| 合约数量 | 20 |
| 交易所分布 | 深交所 (XSHE) 11, 上交所 (XSHG) 9 |
| 状态分布 | Active 18, Delisted 2 |
| 上市日期范围 | 2006-05-08 ~ 2012-12-10 |
| 快照时间 | 2026-04-30 |

## 目录结构

```
cn_repo_instrument/
├── README.md            本文件
└── snapshot.parquet     全量合约快照 (20 行 × 12 列)
```

## 字段定义

| # | 字段 | 类型 | 米筐原始名 | 说明 |
|---|------|------|-----------|------|
| 1 | order_book_id | object | order_book_id | 米筐合约代码 (如 GC001.XSHG) |
| 2 | secu_code | object | — | 标准证券代码 |
| 3 | symbol | object | symbol | 合约简称 (如 GC001, R-001) |
| 4 | abbrev_symbol | object | abbrev_symbol | 缩写简称 |
| 5 | exchange | object | exchange | 交易所 (XSHE / XSHG) |
| 6 | status | object | status | 合约状态 (Active / Delisted) |
| 7 | type | object | type | 证券类型, 固定为 Repo |
| 8 | listed_date | object | listed_date | 上市日期 |
| 9 | de_listed_date | object | de_listed_date | 退市日期 (在市合约为空) |
| 10 | round_lot | int64 | round_lot | 最小交易单位 |
| 11 | trading_hours | object | trading_hours | 交易时段 |
| 12 | trading_code | object | trading_code | 交易代码 |

## 主键

`order_book_id` — 米筐体系内全局唯一合约标识。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
- 快照数据不含历史变更, 仅反映最新状态
- `de_listed_date` 仅已退市合约有值, 在市合约为空
- 回购行情 (利率/成交量) 需通过 `rqdatac.get_price()` 另行获取, 本数据集仅提供合约元信息

## 使用示例

```python
import pandas as pd

df = pd.read_parquet(".cache/ricequant/cn_repo_instrument/snapshot.parquet")

# 查看所有在市合约
active = df[df["status"] == "Active"]

# 按交易所分组
for exch, group in active.groupby("exchange"):
    print(f"\n{exch}: {len(group)} 个合约")
    print(group[["order_book_id", "symbol", "listed_date"]].to_string(index=False))
```
