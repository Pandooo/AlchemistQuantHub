---
matrix_schema:
  ann_date_col: ex_dividend_date
  biz_date_col: ex_dividend_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: ex_dividend_date
    biz_date: ex_dividend_date
    symbol: secu_code
---

# cn_cs_split — A 股拆合股 / 送转信息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_split()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录 A 股历史上所有拆股、合股、送股、转增事件的完整信息，包含拆合比例和累积复权因子。适用于手工计算复权价格、验证复权因子数据、以及需要精确追溯历史股本变动的研究场景。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 数据概况

- **覆盖范围**: 2005-03 ~ 2026-05
- **总行数**: 10,603
- **总大小**: 0.3 MB
- **分区**: 按年（{year}.parquet），共 22 个文件

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_split/
├── 2005.parquet
├── 2006.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式） |
| ex_dividend_date | datetime64[ns] | 拆合股除权除息日（即生效交易日） |
| book_closure_date | datetime64[ns] | 股权登记日（最后一个可享受权益的交易日） |
| split_coefficient_from | int64 | 拆合前基数（通常为 10，表示"每 10 股"） |
| split_coefficient_to | float64 | 拆合后数量（如 15.0 表示"变为 15 股"，即 1.5:1 比例） |
| payable_date | datetime64[ns] | 实际派发日（通常与 date 相同） |
| cum_factor | float64 | 累积复权因子（= split_coefficient_to / split_coefficient_from） |

### 示例说明

`split_coefficient_from=10, split_coefficient_to=15` 表示每 10 股变为 15 股，即送转比例为每 10 股送 5 股，`cum_factor=1.5`。

## 主键

`(secu_code, ex_dividend_date)` — 每只股票每次拆合股事件唯一一行。

## 已知限制

- **覆盖起始 2005**: 当前数据从 2005 年起，2005 年之前的拆合股事件不在此数据集中
- **建议使用 cn_cs_adj_factor**: 拆合股信息已整合进 `cn_cs_adj_factor` 数据集（复权因子），大多数复权计算场景直接用复权因子数据集更简便；本数据集适用于需要追溯具体拆合事件细节的研究
- **不含现金股息**: 此数据集仅包含拆合股/送转事件，现金分红信息请参见 `cn_cs_dividend` 数据集
- **payable_date 与 date 通常相同**: 极少数情况下两者不同，一般以 date（除权日）为准

## 使用示例

```python
import pandas as pd, glob

# 读取全量拆合股数据
dfs = [pd.read_parquet(f) for f in sorted(glob.glob('.cache/ricequant/cn_cs_split/*.parquet'))]
df = pd.concat(dfs, ignore_index=True)

# 查看某只股票历史拆合股事件
stock = df[df['secu_code'] == '000002.SZ'].sort_values('date')
print(stock[['date', 'split_coefficient_from', 'split_coefficient_to', 'cum_factor']])

# 查询某日期区间内的送转事件（例如年报送转季节性分析）
q1_splits = df[df['date'].dt.month.isin([3, 4, 5])]
print(f'Q1-Q2 送转事件: {len(q1_splits)} 次')

# 验证复权因子 — 手动计算累积复权因子与 cn_cs_adj_factor 对比
# cum_factor 直接给出单次事件的乘数
print(df[['secu_code', 'date', 'cum_factor']].head(10))
```
