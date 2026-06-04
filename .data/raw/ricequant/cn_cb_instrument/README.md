---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cb_instrument — 沪深可转债合约基础信息（快照型）

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.all_instruments(type='Convertible')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/convertible-mod
- **快照时间**: 2026-04-30

## 用途

- 构建可转债全市场 universe（在市/历史全覆盖）
- 通过 `stock_code` 字段关联正股，支持转债-正股联合分析（如转股溢价率套利、正股驱动因子迁移）
- 作为衍生指标查询的入口：先从本表获取 `order_book_id`，再调用 `convertible.get_indicators()` 拉取转股溢价率/YTM/纯债价值/双低等 40+ 衍生指标
- 转股价历史追溯：配合 `convertible.get_conversion_price()` 获取下修/强赎触发点

## 数据概况

- **合约数量**: 1139 只
- **交易所**: 深交所 (XSHE) 591, 上交所 (XSHG) 548
- **状态**: Delisted 787, Active 343, Unknown 9
- **上市日期范围**: 1993-02-10 ~ 2026-05-07
- **最早上市**: 1993-02-10（中国可转债市场起步期）
- **退市原因**: 大部分为转股退出或到期赎回

## 目录结构

```
cn_cb_instrument/
├── README.md               本文件
└── all.parquet              全量合约快照 (1139 行 × 14 列)
```

## 字段定义

字段名即米筐 `all_instruments(type='Convertible')` 返回的原始名，未做重命名。

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| order_book_id | string | 同名 | 米筐标准代码（如 110000.XSHG） |
| secu_code | string | (派生) | 标准代码（由 order_book_id 转换） |
| symbol | string | 同名 | 转债简称 |
| exchange | string | 同名 | 交易所（XSHE / XSHG） |
| status | string | 同名 | 状态（Active / Delisted / Unknown） |
| type | string | 同名 | 类型（固定值 Convertible） |
| listed_date | string | 同名 | 上市日期 |
| de_listed_date | string | 同名 | 退市日期（在市转债为空） |
| maturity_date | string | 同名 | 到期日（一般为 5-6 年期） |
| stock_code | string | 同名 | 正股代码（如 000001.XSHE） |
| round_lot | int64 | 同名 | 最小交易单位 |
| market_tplus | int64 | 同名 | T+N 交易制度 |
| trading_hours | string | 同名 | 交易时段 |
| trading_code | string | 同名 | 交易代码 |

## 主键

`order_book_id`（米筐体系唯一标识）；`secu_code` 亦可作为业务键。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
- **快照型数据，不含历史状态变更** — 仅反映最新一次拉取时的合约状态，无法追溯某只转债在特定历史时点的 status/maturity_date 等字段变化
- **衍生指标不在本表** — 转股溢价率、YTM、纯债价值、双低值等核心量化指标需额外调用 `convertible.get_indicators()`（40+ 指标），本表仅提供合约静态信息
- **转股价历史不在本表** — 下修/强赎等事件导致的转股价变更需调用 `convertible.get_conversion_price()`
- **Unknown 状态** — 9 只转债状态为 Unknown，可能为数据源暂未更新或特殊状态转债

## 使用示例

```python
import pandas as pd

# 加载全量合约
df = pd.read_parquet('.cache/ricequant/cn_cb_instrument/all.parquet')

# 筛选在市转债
active = df[df['status'] == 'Active']  # 343 只

# 转债-正股关联
stock_bond_map = df[['order_book_id', 'stock_code', 'symbol']].dropna(subset=['stock_code'])

# 配合 rqdatac 拉取衍生指标
import rqdatac
rqdatac.init()
# 获取转股溢价率、YTM、双低等 40+ 指标
indicators = rqdatac.convertible.get_indicators(
    order_book_ids=active['order_book_id'].tolist(),
    start_date='2026-01-01',
    end_date='2026-04-30'
)
# 获取转股价历史
conv_price = rqdatac.convertible.get_conversion_price('110000.XSHG')
```
