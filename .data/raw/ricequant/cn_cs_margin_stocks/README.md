---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cs_margin_stocks — 两融标的列表

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_margin_stocks()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录当前可进行融资买入或融券卖出操作的标的证券代码列表（快照）。适用于组合构建时的可行域约束（仅允许做空两融标的）、融券策略的标的筛选、以及与可充抵保证金证券清单（`cn_cs_margin_eligible`）联合使用区分两类资质。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 落盘为快照 parquet

## 数据概况

- **更新频率**: 静态快照（反映最新状态）
- **标的数量**: 4,086 只证券
- **总行数**: 4,086
- **总大小**: < 1 MB
- **分区**: 单文件快照

## 目录结构

单文件快照，无分区：

```
cn_cs_margin_stocks/
├── snapshot.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式，米筐 order_book_id 转换后） |

## 主键

`secu_code` — 每只证券唯一一行，整体为当前两融标的集合。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
- **静态快照**: 仅反映拉取时刻的最新状态，历史两融标的资格变动不保留。回测需两融资格历史数据时，应使用 iFinD EDB 或 Wind 的历史两融标的数据
- **无时间戳**: 文件内不含生效日期字段，不可直接用于时序回测中的动态过滤
- **标的数量约 4,000**: 两融标的约为全 A 股的 75-80%，主要排除流动性极差的小市值股票和问题股

## 使用示例

```python
import pandas as pd

# 读取当前两融标的列表
df = pd.read_parquet('.cache/ricequant/cn_cs_margin_stocks/snapshot.parquet')
print(f'共 {len(df)} 只两融标的')

# 用作组合构建时做空可行域约束
universe = pd.read_parquet('.cache/ricequant/cn_cs_quote_1d/2025.parquet')['secu_code'].unique()
shortable = set(df['secu_code'])
can_short = [s for s in universe if s in shortable]
print(f'全 A 股中可融券标的: {len(can_short)} 只')

# 与可充抵保证金清单对比
eligible = pd.read_parquet('.cache/ricequant/cn_cs_margin_eligible/snapshot.parquet')
margin_only = set(eligible['secu_code']) - set(df['secu_code'])
print(f'仅可充抵保证金、不可融资融券: {len(margin_only)} 只')
```
