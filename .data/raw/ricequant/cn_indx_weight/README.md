---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OOTV
  object1_col: index_id
  object2_col: secu_code
  snapshot_date_col: date
  value_col: weight
  state_semantics: weight_snapshot
  missing_semantics: absence_unknown_unless_complete_snapshot
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
    object1: index_id
    object2: secu_code
    value: weight
    snapshot_date: date
---

# cn_indx_weight -- 指数成分股权重

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RiceQuant (RQData)
- **API**: `rqdatac.index_weights(order_book_id, date)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **原始返回格式**: `pandas.Series`，index 为成分股 order_book_id，values 为权重

## 用途

为量化策略提供沪深300、中证500、中证1000三只宽基指数的月度成分股权重数据，用于:

- 指数增强策略的基准权重对齐
- 组合构建时的成分约束
- 行业/风格暴露归因的权重基准

## 数据概况

| 维度 | 值 |
|------|-----|
| 覆盖指数 | 沪深300 / 中证500 / 中证1000 (3只) |
| 时间范围 | 2024-01 ~ 2026-04 |
| 采样频率 | 月频 (每月首个交易日) |
| 年度分区 | 2024 / 2025 / 2026 |
| 文件总数 | 9 个 parquet 文件 |
| 存储格式 | Apache Parquet |

## 目录结构

```
cn_indx_weight/
├── README.md
├── hs300/              # 沪深300 (000300.XSHG)
│   ├── 2024.parquet
│   ├── 2025.parquet
│   └── 2026.parquet
├── zz500/              # 中证500 (000905.XSHG)
│   ├── 2024.parquet
│   ├── 2025.parquet
│   └── 2026.parquet
└── zz1000/             # 中证1000 (000852.XSHG)
    ├── 2024.parquet
    ├── 2025.parquet
    └── 2026.parquet
```

## 字段定义

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| secu_code | object | Series.index (order_book_id) | 成分股代码，格式 000001.SZ |
| weight | float64 | Series.values | 权重百分比，0.85 表示 0.85%（非 85%） |
| date | datetime64 | 入参 date | 查询日期，每月首个交易日 |
| index_code | object | 入参 order_book_id | 指数代码，如 000300.XSHG |

## 主键

`(secu_code, date, index_code)`

唯一标识某只成分股在某个日期、某只指数中的权重记录。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是指数成分股权重快照。转 matrix 时每个日期必须作为完整权重截面，未披露成分不得沿用上一期权重；月频采样不能伪装成真实日频。
- **月频非日频**: 仅采样每月首个交易日的权重快照，无法获取日内连续权重变化；如需日频权重，聚源 (gild) 数据源可提供
- **指数覆盖有限**: 仅拉取沪深300/中证500/中证1000三只宽基指数，如需更多指数 (如中证800、上证50) 须额外调用 API 拉取
- **权重百分比格式**: 各成分股 weight 加总约为 100，使用时注意与小数格式 (0.0085) 的区分
- **成分列表独立获取**: 本数据集仅含权重，成分股列表可通过 `rqdatac.index_components(order_book_id, date)` 单独获取

## 使用示例

```python
import pandas as pd

# 读取沪深300 2025年成分权重
df = pd.read_parquet('.cache/ricequant/cn_indx_weight/hs300/2025.parquet')

# 查看最新一期前10大权重股
latest = df[df['date'] == df['date'].max()].sort_values('weight', ascending=False)
print(latest[['secu_code', 'weight']].head(10))

# 合并多指数数据
frames = []
for idx in ['hs300', 'zz500', 'zz1000']:
    tmp = pd.read_parquet(f'.cache/ricequant/cn_indx_weight/{idx}/2025.parquet')
    frames.append(tmp)
all_weights = pd.concat(frames, ignore_index=True)
```
