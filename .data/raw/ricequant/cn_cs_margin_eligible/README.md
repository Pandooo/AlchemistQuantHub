---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cs_margin_eligible — 融资融券可充抵保证金证券清单

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_eligible_securities_margin()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录当前可用于充抵两融保证金的证券代码列表（快照）。适用于两融风控模型、组合构建时的保证金比例计算、以及与两融标的列表（`cn_cs_margin_stocks`）联合使用，区分"可充抵保证金"与"可融资融券标的"两类资质。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 落盘为快照 parquet

## 数据概况

- **更新频率**: 静态快照（反映最新状态）
- **标的数量**: 7,074 只证券
- **总行数**: 7,074
- **总大小**: < 1 MB
- **分区**: 单文件快照

## 目录结构

单文件快照，无分区：

```
cn_cs_margin_eligible/
├── snapshot.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式，米筐 order_book_id 转换后） |

## 主键

`secu_code` — 每只证券唯一一行，整体为当前可充抵保证金的证券集合。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
- **静态快照**: 仅反映拉取时刻的最新状态，历史变更轨迹不保留。如需历史变更，需配合调用 API 的时间参数分批拉取
- **无时间戳**: 文件内不含生效日期字段，无法直接用于时间序列回测；回测时需用 iFinD 或 Wind 的历史两融资格数据
- **范围含 ETF/债券**: 可充抵保证金证券不限于 A 股，可能包含 ETF、债券等品种，使用时需按需过滤

## 使用示例

```python
import pandas as pd

# 读取当前可充抵保证金证券清单
df = pd.read_parquet('.cache/ricequant/cn_cs_margin_eligible/snapshot.parquet')
print(f'共 {len(df)} 只可充抵保证金证券')

# 筛选 A 股 (SH/SZ)
ashare = df[df['secu_code'].str.endswith(('.SH', '.SZ'))]
print(f'其中 A 股: {len(ashare)} 只')

# 与两融标的列表取交集
margin_stocks = pd.read_parquet('.cache/ricequant/cn_cs_margin_stocks/snapshot.parquet')
both = set(df['secu_code']) & set(margin_stocks['secu_code'])
print(f'同时具备两融标的资质: {len(both)} 只')
```
