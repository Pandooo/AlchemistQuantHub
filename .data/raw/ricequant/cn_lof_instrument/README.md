---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_lof_instrument — LOF (上市型开放式基金) 合约基础信息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.all_instruments(type='LOF')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/generic-api
- **数据类型**: 快照型 (全量覆盖, 非增量)
- **快照时间**: 2026-04-30

## 用途

LOF (Listed Open-Ended Fund) 即上市型开放式基金, 可在二级市场场内交易, 也可通过基金公司场外申赎。与 ETF 的核心区别在于 LOF 不支持实物申赎机制。

本数据集提供全市场 LOF 合约的静态基础信息, 用于:
- LOF 基金池筛选与状态过滤 (Active / Delisted / Unknown)
- 场内行情拉取的 order_book_id 查询 (配合 `rqdatac.get_price()`)
- 跟踪标的 (underlying) 关联分析
- 交易所分布与上市时间统计

## 数据概况

| 维度 | 数值 |
|------|------|
| 合约总数 | 533 只 |
| 交易所分布 | 深交所 (XSHE) 415 只 (78%), 上交所 (XSHG) 118 只 (22%) |
| 合约状态 | Active 378, Delisted 104, Unknown 51 |
| 上市日期范围 | 1998-04-07 ~ 2025-07-08 |

## 目录结构

```
cn_lof_instrument/
├── README.md             本文件
└── snapshot.parquet      全量快照 (533 行 × 18 列)
```

## 字段定义

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| order_book_id | object | order_book_id | 米筐合约代码 (如 161005.XSHE) |
| secu_code | object | secu_code | 标准基金代码 (如 161005) |
| symbol | object | symbol | 基金简称 |
| abbrev_symbol | object | abbrev_symbol | 拼音缩写简称 |
| exchange | object | exchange | 交易所 (XSHE / XSHG) |
| status | object | status | 合约状态 (Active / Delisted / Unknown) |
| type | object | type | 证券类型 (固定为 LOF) |
| listed_date | object | listed_date | 上市日期 |
| de_listed_date | object | de_listed_date | 退市日期 (在市基金为空) |
| establishment_date | object | establishment_date | 基金成立日期 |
| board_type | int64 | board_type | 板块类型 |
| underlying_order_book_id | object | underlying_order_book_id | 跟踪标的米筐代码 |
| underlying_name | object | underlying_name | 跟踪标的名称 |
| round_lot | int64 | round_lot | 最小交易单位 (手) |
| least_redeem | float64 | least_redeem | 最小赎回份额 |
| market_tplus | int64 | market_tplus | 交易 T+N 天数 |
| trading_hours | object | trading_hours | 交易时段描述 |
| trading_code | object | trading_code | 交易代码 |

## 主键

`secu_code` — 标准基金代码, 唯一标识每只 LOF 基金。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
- **快照无历史**: 仅反映拉取时刻的最新状态, 无法追溯历史变更 (如上市/退市时点的状态变迁)
- **Unknown 状态**: 51 只基金状态为 Unknown, 可能为待审批或数据源未更新
- **日期为字符串**: `listed_date` / `de_listed_date` / `establishment_date` 存储为 object 类型, 使用时需转换为 datetime
- **深交所占比高**: 深交所 LOF 占比 78%, 上交所仅 22%, 这是市场结构特征而非数据缺陷

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/ricequant/cn_lof_instrument/snapshot.parquet')

# 筛选在市 LOF
active = df[df['status'] == 'Active']  # 378 只

# 按交易所分组统计
print(df.groupby('exchange')['secu_code'].count())

# 获取某只 LOF 的行情 (配合 rqdatac)
import rqdatac
rqdatac.get_price('161005.XSHE', start_date='2025-01-01', end_date='2025-12-31')
```
