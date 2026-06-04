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

# cn_macro_yield_curve -- 中国国债收益率曲线

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RiceQuant (`rqdatac`)
- **原始来源**: 中央国债登记结算有限责任公司 (中债登 / 中债估值)
- **API**: `rqdatac.get_yield_curve(start_date, end_date, tenor=None)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/generic-api

## 用途

- 无风险利率基准 (10Y 国债收益率为最常用代理)
- 期限利差计算 (如 10Y-1Y 利差)
- BSM 期权定价中的无风险利率参数 r
- 宏观经济周期研判 (收益率曲线形态: 陡峭/平坦/倒挂)

## 数据概况

| 项目 | 说明 |
|------|------|
| 时间范围 | 2002 ~ 2026 |
| 文件数量 | 25 个年度 parquet 文件 |
| 每文件行数 | 约 250 行 (交易日) |
| 列数 | 23 列 (1 date + 22 期限) |
| 收益率单位 | 年化百分比 (如 2.5 表示 2.5%) |

## 目录结构

```
cn_macro_yield_curve/
├── README.md
├── 2002.parquet
├── 2003.parquet
├── ...
├── 2025.parquet
└── 2026.parquet
```

按年分区存储，每个 parquet 文件包含该年所有交易日的完整收益率曲线。

## 字段定义

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| date | datetime64[ns] | index (日期) | 交易日期 |
| 0S | float64 | 0S | 隔夜 (%) |
| 1M | float64 | 1M | 1 个月 (%) |
| 2M | float64 | 2M | 2 个月 (%) |
| 3M | float64 | 3M | 3 个月 (%) |
| 6M | float64 | 6M | 6 个月 (%) |
| 9M | float64 | 9M | 9 个月 (%) |
| 1Y | float64 | 1Y | 1 年 (%) |
| 2Y | float64 | 2Y | 2 年 (%) |
| 3Y | float64 | 3Y | 3 年 (%) |
| 4Y | float64 | 4Y | 4 年 (%) |
| 5Y | float64 | 5Y | 5 年 (%) |
| 6Y | float64 | 6Y | 6 年 (%) |
| 7Y | float64 | 7Y | 7 年 (%) |
| 8Y | float64 | 8Y | 8 年 (%) |
| 9Y | float64 | 9Y | 9 年 (%) |
| 10Y | float64 | 10Y | 10 年 (%) |
| 15Y | float64 | 15Y | 15 年 (%) |
| 20Y | float64 | 20Y | 20 年 (%) |
| 30Y | float64 | 30Y | 30 年 (%) |
| 40Y | float64 | 40Y | 40 年 (%) |
| 50Y | float64 | 50Y | 50 年 (%) |

共 22 个期限列。米筐 API 中 tenor 参数与列名一致，可通过 `tenor='10Y'` 仅获取单一期限。

## 主键

`date` -- 每个交易日一行，无重复。

## 已知限制

- **早期年份 NaN**: 部分中等期限 (4Y, 6Y, 8Y, 9Y) 在 2002~2005 年左右有较多 NaN，中债登彼时未对这些期限发布插值估值
- **超长期限起始晚**: 40Y 和 50Y 数据约从 2009 年起才有值，此前全为 NaN
- **非交易日无数据**: 仅含交易日行，周末和节假日无记录
- **收益率单位为百分比**: 2.5 表示 2.5%，使用时注意是否需要除以 100 转换为小数

## 使用示例

```python
import pandas as pd

# 读取单年数据
df = pd.read_parquet('.cache/ricequant/cn_macro_yield_curve/2025.parquet')

# 10 年期国债收益率走势
curve_10y = df[['date', '10Y']].dropna().sort_values('date')
print(curve_10y.tail())

# 期限利差: 10Y - 1Y
df['spread_10y_1y'] = df['10Y'] - df['1Y']

# 合并多年数据
frames = [pd.read_parquet(f'.cache/ricequant/cn_macro_yield_curve/{y}.parquet')
          for y in range(2020, 2026)]
full = pd.concat(frames, ignore_index=True).sort_values('date')

# BSM 定价: 取最近一个交易日的 1Y 利率作为 r
r_pct = full.loc[full['date'].idxmax(), '1Y']
r = r_pct / 100  # 转换为小数
```
