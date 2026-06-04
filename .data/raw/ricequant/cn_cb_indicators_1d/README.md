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

# cn_cb_indicators_1d — 可转债日度指标

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.convertible.get_indicators(order_book_id)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/convertible-bond

## 用途
可转债每日量化指标，涵盖转股溢价率、纯债价值、Greeks、双低因子等，是可转债量化策略（双低策略、溢价率套利、条款博弈）的核心因子来源。

## 数据概况
- **覆盖范围**: 全市场可转债，逐券拉取后合并存储
- **分区**: 按券代码批量拉取，合并写入统一 parquet 文件
- **主键**: `(secu_code, date)`

## 目录结构
```
cn_cb_indicators_1d/
├── README.md
└── data.parquet
```

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 可转债代码 |
| date | datetime64 | 交易日期 |
| conversion_value | float64 | 转股价值 = 正股价 / 转股价 × 100 |
| conversion_premium | float64 | 转股溢价率 = (可转债价格 - 转股价值) / 转股价值 |
| conversion_coefficient | float64 | 转股系数（每张可转债可转股数） |
| pure_bond_value | object | 纯债价值（税后，部分为字符串需转换） |
| pure_bond_value_1 | float64 | 纯债价值（税后，浮点） |
| pure_bond_value_pretax | object | 纯债价值（税前） |
| pure_bond_value_premium | object | 纯债溢价率（税后，原始） |
| pure_bond_value_premium_1 | float64 | 纯债溢价率（税后，浮点） |
| pure_bond_value_premium_pretax | object | 纯债溢价率（税前） |
| double_low_factor | float64 | 双低因子 = 可转债价格 + 转股溢价率 × 100 |
| iv | float64 | 隐含波动率 |
| delta | float64 | Delta：可转债价格对正股价格的一阶偏导 |
| gamma | float64 | Gamma：Delta 对正股价格的偏导 |
| theta | float64 | Theta：时间价值衰减 |
| vega | float64 | Vega：隐含波动率敏感度 |
| pb_ratio | float64 | 正股市净率 |
| remaining_size | float64 | 剩余规模（万元） |
| turnover_rate | float64 | 换手率 |
| yield_to_maturity | float64 | 到期收益率（税后） |
| yield_to_maturity_pretax | float64 | 到期收益率（税前） |
| yield_to_put | float64 | 到回售收益率（税后） |
| yield_to_put_pretax | float64 | 到回售收益率（税前） |
| call_status | int64 | 赎回条款触发状态（0=未触发，1=触发中，2=已公告） |
| call_trigger_price | float64 | 赎回触发价格 |
| call_qualified_days | int64 | 赎回条款已满足天数 |
| put_status | int64 | 回售条款触发状态 |
| put_trigger_price | float64 | 回售触发价格 |
| put_qualified_days | int64 | 回售条款已满足天数 |
| conversion_price_reset_status | int64 | 下修条款触发状态 |
| conversion_price_reset_trigger_price | float64 | 下修触发价格 |
| conversion_price_reset_qualified_days | int64 | 下修条款已满足天数 |
| convertible_market_cap_ratio | float64 | 可转债市值占正股市值比例 |

## 主键
`(secu_code, date)` — 每只可转债每个交易日唯一一条记录。

## 已知限制
- `pure_bond_value`、`pure_bond_value_premium`、`pure_bond_value_premium_pretax`、`pure_bond_value_pretax` 列存储为 object 类型，使用前需 `pd.to_numeric(..., errors='coerce')` 转换；`pure_bond_value_1` 和 `pure_bond_value_premium_1` 已是 float64，推荐使用后者
- Greeks 仅适用于有正股期权属性的可转债，纯债阶段数值可能为 NaN
- 试用账号历史数据可能存在截断

## 使用示例
```python
import pandas as pd

df = pd.read_parquet(
    "/path/to/.cache/ricequant/cn_cb_indicators_1d/data.parquet"
)
# 双低策略筛选：双低因子最小的前20只
latest = df[df["date"] == df["date"].max()]
top20 = latest.nsmallest(20, "double_low_factor")[
    ["secu_code", "double_low_factor", "conversion_premium", "conversion_value"]
]
```
