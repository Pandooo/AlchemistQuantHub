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

# cn_cs_connect_quota_hk_to_sh — 沪深港通额度（港股通→沪市）

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_stock_connect_quota(market='hk_to_sh')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-connect
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet
- **用途**: 记录每个交易日港股通（港股→上交所 A 股方向，即"北向资金·沪股"）的资金流向及额度余量，用于北向资金监控、外资情绪研究等场景。

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_connect_quota_hk_to_sh/
├── 2014.parquet
├── 2015.parquet
├── ...
├── 2023.parquet
├── 2024.parquet
└── README.md
```

- **覆盖范围**: 2014 ~ 2024（沪港通开通日 2014-11-17 起）
- **总行数**: 2,291
- **文件数量**: 11 个

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| datetime | datetime64[ns] | 交易日期 |
| connect | object | 通道标识，固定值 `hk_to_sh`（港股通→上交所 A 股） |
| buy_turnover | float64 | 当日买入成交额（元） |
| sell_turnover | float64 | 当日卖出成交额（元） |
| quota_balance | float64 | 当日额度余量（元），正值表示额度有剩余 |
| quota_balance_ratio | float64 | 额度余量比例（= quota_balance / 单日额度上限，无量纲） |

## 主键

`datetime` — 每个交易日唯一一行（该通道单日仅一条汇总记录）。

## 已知限制

- **起始时间**: 2014-11-17（沪港通开通日），早于此日期无数据
- **截止时间**: 当前落盘至 2024 年末，2025 年起需手动补拉
- **无股票粒度**: 本数据集为通道级汇总，不包含单只 A 股的北向持仓明细（详见 `cn_cs_connect_holding`）
- **配额制度变更**: 2016-08-16 起每日额度从 130 亿元上调至 520 亿元，历史 `quota_balance_ratio` 基准不统一
- **港股休市**: 港交所休市日不产生记录；`quota_balance_ratio` 偶尔超过 1.0 属正常（额度可当日重置）

## 使用示例

```python
import pandas as pd

# 读取单年数据
df = pd.read_parquet('.cache/ricequant/cn_cs_connect_quota_hk_to_sh/2024.parquet')

# 查看北向净买入
df = df.sort_values('datetime')
df['net_buy'] = df['buy_turnover'] - df['sell_turnover']
print(df[['datetime', 'net_buy', 'quota_balance_ratio']].tail(10))

# 读取全量数据并对比沪深两通道北向合计
import os
base = '.cache/ricequant/cn_cs_connect_quota_hk_to_sh'
all_dfs = [pd.read_parquet(f'{base}/{f}') for f in sorted(os.listdir(base)) if f.endswith('.parquet')]
full_sh = pd.concat(all_dfs, ignore_index=True).sort_values('datetime')
```
