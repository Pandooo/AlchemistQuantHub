---
matrix_schema:
  ann_date_col: datetime
  biz_date_col: datetime
  symbol_col: connect
  form: OTV
  field_roles:
    ann_date: datetime
    biz_date: datetime
    symbol: connect
---

# cn_cs_connect_quota_hk_to_sz — 沪深港通额度（港股通→深市）

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_stock_connect_quota(market='hk_to_sz')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-connect
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet
- **用途**: 记录每个交易日港股通（港股→深交所 A 股方向，即"北向资金·深股"）的资金流向及额度余量，用于北向资金监控、外资偏好研究等场景。配合 `hk_to_sh` 可合并为全市场北向资金总量。

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_connect_quota_hk_to_sz/
├── 2016.parquet
├── 2017.parquet
├── ...
├── 2023.parquet
├── 2024.parquet
└── README.md
```

- **覆盖范围**: 2016 ~ 2024（深港通开通日 2016-12-05 起）
- **总行数**: 1,806
- **文件数量**: 9 个

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| datetime | datetime64[ns] | 交易日期 |
| connect | object | 通道标识，固定值 `hk_to_sz`（港股通→深交所 A 股） |
| buy_turnover | float64 | 当日买入成交额（元） |
| sell_turnover | float64 | 当日卖出成交额（元） |
| quota_balance | float64 | 当日额度余量（元），正值表示额度有剩余 |
| quota_balance_ratio | float64 | 额度余量比例（= quota_balance / 单日额度上限，无量纲），偶尔超 1.0 属正常 |

## 主键

`datetime` — 每个交易日唯一一行（该通道单日仅一条汇总记录）。

## 已知限制

- **起始时间**: 2016-12-05（深港通开通日），早于此日期无数据
- **截止时间**: 当前落盘至 2024 年末，2025 年起需手动补拉
- **无股票粒度**: 本数据集为通道级汇总，不含单只 A 股的北向持仓明细（详见 `cn_cs_connect_holding`）
- **`quota_balance_ratio` > 1.0**: 港股通额度可当日重置，少数日期实测比例略超 1.0，属交易所机制正常现象
- **港股休市**: 港交所休市日不产生记录

## 使用示例

```python
import pandas as pd
import os

# 读取单年数据
df = pd.read_parquet('.cache/ricequant/cn_cs_connect_quota_hk_to_sz/2024.parquet')
df = df.sort_values('datetime')
df['net_buy'] = df['buy_turnover'] - df['sell_turnover']
print(df[['datetime', 'net_buy', 'quota_balance_ratio']].tail(10))

# 合并沪深两通道北向资金，计算全市场北向净买入
base_sh = '.cache/ricequant/cn_cs_connect_quota_hk_to_sh'
base_sz = '.cache/ricequant/cn_cs_connect_quota_hk_to_sz'

sh = pd.concat([pd.read_parquet(f'{base_sh}/{f}') for f in sorted(os.listdir(base_sh)) if f.endswith('.parquet')])
sz = pd.concat([pd.read_parquet(f'{base_sz}/{f}') for f in sorted(os.listdir(base_sz)) if f.endswith('.parquet')])

combined = pd.concat([sh, sz])
north_flow = combined.groupby('datetime')[['buy_turnover', 'sell_turnover']].sum()
north_flow['net_north'] = north_flow['buy_turnover'] - north_flow['sell_turnover']
```
