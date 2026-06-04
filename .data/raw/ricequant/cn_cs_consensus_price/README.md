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

# cn_cs_consensus_price — A股分析师目标价

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_consensus_price()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录各券商分析师对 A 股的目标价预测及评级，支持季度目标价、半年目标价和一年目标价三种维度。适用于构建目标价上下空间因子、分析师情绪因子、评级驱动策略等量化应用。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 数据概况

- **覆盖范围**: 2010-01 ~ 2026-04
- **总行数**: 2,328,159
- **总大小**: 约 250 MB
- **分区**: 按年 ({year}.parquet)，共 17 个文件

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_consensus_price/
├── 2010.parquet
├── 2011.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 (000001.SZ 格式) |
| date | datetime64[ns] | 报告日期（米筐收录日，用于 point-in-time 使用） |
| institute | object | 发布机构名称（券商全称，如"广发证券"） |
| price_raw | object | 原始目标价字符串（如"17.9100"，含原始格式） |
| price_prd | object | 目标价预测期限描述（如"未来6个月"，部分为空） |
| grd_coef | int64 | 评级系数（5=买入/强烈推荐，4=增持/推荐，3=中性，2=减持，1=卖出） |
| grd_prd | object | 评级期限描述（如"1"，部分为空） |
| rice_create_tm | datetime64[ns] | 米筐数据入库时间 |
| create_tm | datetime64[ns] | 数据源原始创建时间 |
| quarter_recommendation | float64 | 季度评级（5=强烈推荐，依次递减）；多数为 NaN |
| half_year_target_price | float64 | 半年目标价 (元)；多数为 NaN |
| one_year_target_price | float64 | 一年目标价 (元)；多数为 NaN |
| half_year_recommendation | float64 | 半年期评级；多数为 NaN |
| one_year_recommendation | float64 | 一年期评级；多数为 NaN |

### 评级系数说明

| grd_coef 值 | 含义 |
|-------------|------|
| 5 | 买入 / 强烈推荐 |
| 4 | 增持 / 推荐 / 跑赢大市 |
| 3 | 中性 / 持有 |
| 2 | 减持 / 跑输大市 |
| 1 | 卖出 / 强烈卖出 |

## 主键

`(secu_code, date, institute)` — 同一机构对同一股票同一日期唯一一行。

## 已知限制

- **price_raw 为字符串**: 目标价以字符串存储（`price_raw` 字段），使用时需转换为 float，且部分记录可能为空字符串
- **半年/年度目标价稀疏**: `half_year_target_price`、`one_year_target_price` 等字段仅部分机构填写，大量为 NaN
- **Point-in-time 重要**: `date` 是收录日而非实际发报日，严格 PIT 使用需注意 1~2 天的可能滞后
- **目标价未复权**: 如遇到除权除息事件，历史目标价不会自动调整
- **评级系数映射不统一**: 不同券商的评级体系略有差异（如"跑赢大市"= 4，"推荐"= 4），米筐已做统一映射
- **配额限制**: 米筐 RQData 每日流量配额 1 GB

## 使用示例

```python
import pandas as pd
import numpy as np

# 读取某年目标价数据
df = pd.read_parquet('.cache/ricequant/cn_cs_consensus_price/2025.parquet')

# 将 price_raw 转为浮点数
df['target_price'] = pd.to_numeric(df['price_raw'], errors='coerce')

# 查询某只股票的评级和目标价分布
stock = df[df['secu_code'] == '000001.SZ'].sort_values('date')
print(stock[['date', 'institute', 'target_price', 'grd_coef']].tail(20))

# 计算目标价上下空间（需配合当日收盘价）
quote = pd.read_parquet('.cache/ricequant/cn_cs_quote_1d/2025.parquet',
                        columns=['secu_code', 'date', 'close'])
merged = df.merge(quote, on=['secu_code', 'date'], how='inner')
merged['target_price'] = pd.to_numeric(merged['price_raw'], errors='coerce')
merged['upside'] = merged['target_price'] / merged['close'] - 1

# 一致目标价（当日各机构平均值）
consensus_tp = (
    merged.groupby(['secu_code', 'date'])['target_price']
    .mean()
    .reset_index()
    .rename(columns={'target_price': 'mean_target_price'})
)
print(consensus_tp.head())
```
