---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: _wide_indicator
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: _wide_indicator
---

# cn_macro_shibor — Shibor 银行间同业拆放利率

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RiceQuant (`rqdatac`)
- **原始来源**: 上海银行间同业拆放利率 (Shanghai Interbank Offered Rate)
- **API**: `rqdatac.get_interbank_offered_rate(start_date, end_date, fields, source='Shibor')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/generic-api

## 用途

- **短期无风险利率基准**: 隔夜/1W/3M 常作为短端无风险利率代理
- **货币政策分析**: 跟踪央行流动性投放对银行间利率的传导效果
- **利率策略**: 期限利差 (如 1Y - ON) 构建利差因子, 或作为宏观择时信号

## 数据概况

| 项目 | 值 |
|------|-----|
| 时间范围 | 2006-10 ~ 2026 |
| 文件数量 | 21 个年度 parquet 文件 |
| 数据频率 | 日度 (仅交易日) |
| 利率单位 | 年化百分比 (如 1.85 表示 1.85%/年) |
| 起始日 | 2006-10-08 (Shibor 正式发布日) |

## 目录结构

```
cn_macro_shibor/
├── README.md
├── 2006.parquet
├── 2007.parquet
├── ...
└── 2026.parquet
```

## 字段定义

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| date | datetime64[ns] | date | 交易日期 |
| ON | float64 | ON | 隔夜利率 (%) |
| 1W | float64 | 1W | 1 周利率 (%) |
| 2W | float64 | 2W | 2 周利率 (%) |
| 1M | float64 | 1M | 1 月利率 (%) |
| 3M | float64 | 3M | 3 月利率 (%) |
| 6M | float64 | 6M | 6 月利率 (%) |
| 9M | float64 | 9M | 9 月利率 (%) |
| 1Y | float64 | 1Y | 1 年利率 (%) |

## 主键

`date` (唯一, 每个交易日一行)

## 已知限制

- 数据始于 2006-10-08, 此前无 Shibor 数据
- **9M 期限在部分年份存在空值** — 该期限流动性较差, 报价行参与度不稳定
- 节假日、周末无数据 (仅覆盖交易日)
- 利率为年化百分比格式, 使用时注意是否需要除以 100 转换为小数

## 使用示例

```python
import pandas as pd

# 读取单年数据
df = pd.read_parquet('.cache/ricequant/cn_macro_shibor/2025.parquet')

# 查看隔夜和 3 个月 Shibor 走势
print(df[['date', 'ON', '3M']].sort_values('date').tail(10))

# 读取全部年份并拼接
from pathlib import Path

dfs = []
for f in sorted(Path('.cache/ricequant/cn_macro_shibor').glob('*.parquet')):
    dfs.append(pd.read_parquet(f))
shibor = pd.concat(dfs, ignore_index=True).sort_values('date')

# 计算期限利差 (1Y - ON)
shibor['spread_1Y_ON'] = shibor['1Y'] - shibor['ON']
```
