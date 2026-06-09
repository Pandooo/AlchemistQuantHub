---
matrix_schema:
  ann_date_col: announcement_date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: announcement_date
    biz_date: date
    symbol: secu_code
---

# cn_cs_adj_factor — A股复权因子

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **API**: `rqdatac.get_ex_factor(order_book_ids, start_date, end_date)`
- **提供商**: 米筐 RQData
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod

## 用途

为 A股日线行情数据提供除权除息复权因子，用于计算前复权价和后复权价。典型场景包括：

- **复权价格计算**: 将未复权收盘价转换为前复权或后复权价格，消除分红送股导致的价格跳变
- **收益率回测**: 配合 `cn_cs_quote_1d` 日线行情数据，计算真实投资收益率
- **因子构建**: 在需要连续可比价格序列的因子计算中，提供复权调整基础

## 数据概况

- **覆盖范围**: 1991-02-26 ~ 2026-05-25 (按除权除息事件；1990 年无本地非空分区)
- **文件数量**: 36 个年度 parquet 文件
- **总行数**: 55,680 (仅含有除权除息事件的记录，非逐日)
- **总大小**: ~1.5 MB
- **分区方式**: 按年 (`{year}.parquet`)

## 目录结构

```
cn_cs_adj_factor/
├── README.md
├── 1991.parquet
├── 1992.parquet
├── ...
├── 2025.parquet
└── 2026.parquet
```

## 字段定义

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| secu_code | object (string) | order_book_id | 标准证券代码 (如 000001.SZ) |
| date | datetime64[ns] | ex_date | 除权除息日 |
| ex_factor | float64 | ex_factor | 单次复权因子 (本次除权除息的调整比例) |
| ex_cum_factor | float64 | ex_cum_factor | 累计复权因子 (自上市以来的累计调整比例) |
| ex_end_date | datetime64[ns] | ex_end_date | 复权截止日 |
| announcement_date | datetime64[ns] | announcement_date | 公告日期 |

## 主键

`(secu_code, date)`

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
1. **非逐日数据**: 仅在除权除息日有记录，大部分交易日无对应行。与日线行情合并时需要按 `secu_code` 分组做 forward fill 对齐到每个交易日
2. **新股首日缺失**: 新股上市首日可能无复权因子记录，需要在使用时做缺失值处理 (通常默认 `ex_cum_factor = 1.0`)
3. **事件驱动稀疏性**: 部分股票可能全历史无除权除息事件 (如长期不分红的股票)，在该数据集中完全不出现
4. **累计基准依赖全历史**: `ex_cum_factor` 是自上市以来累计复权因子，不能从 2005 年截断拉取；否则 2005 年前已有公司行为但 2005 后才再次除权的股票，会在 2005 到下一次事件前被误填为 1.0

## 使用示例

复权价格计算公式：

- **前复权**: `close × ex_cum_factor / 最新 ex_cum_factor`
- **后复权**: `close × ex_cum_factor`

```python
import pandas as pd

# 读取复权因子 (全量)
adj = pd.read_parquet('.cache/ricequant/cn_cs_adj_factor/')

# 读取日线行情 (示例: 2025年)
quote = pd.read_parquet('.cache/ricequant/cn_cs_quote_1d/2025.parquet')

# 合并 (left join, 大部分交易日无复权事件)
merged = quote.merge(
    adj[['secu_code', 'date', 'ex_cum_factor']],
    on=['secu_code', 'date'],
    how='left'
)

# forward fill: 将稀疏的复权因子填充到每个交易日
merged['ex_cum_factor'] = merged.groupby('secu_code')['ex_cum_factor'].ffill()

# 计算后复权价
merged['close_adj'] = merged['close'] * merged['ex_cum_factor']
```
