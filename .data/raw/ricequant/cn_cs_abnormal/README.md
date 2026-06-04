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

# cn_cs_abnormal — A股龙虎榜汇总

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_abnormal_stocks()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录每日龙虎榜（上交所/深交所异常交易股票）的汇总信息，包含异常类型、涨跌幅偏离值、成交额等，可用于识别游资炒作、异动筛选及事件驱动策略研究。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 数据概况

- **覆盖范围**: 2010-01 ~ 2026-04
- **总行数**: 205,260
- **总大小**: 约 15 MB
- **分区**: 按年 ({year}.parquet)，共 17 个文件

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_abnormal/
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
| date | datetime64[ns] | 上榜日期 |
| type | object | 异常类型代码，如 U01(日涨幅偏离值≥7%)、D01(日跌幅偏离值≥7%)、U02(连续3日涨幅偏离)等 |
| abnormal_s_date | datetime64[ns] | 异常区间起始日期 |
| abnormal_e_date | datetime64[ns] | 异常区间结束日期 |
| volume | float64 | 当日成交量 (股) |
| total_turnover | float64 | 当日成交额 (元) |
| change_rate | float64 | 当日涨跌幅 (小数形式，如 0.07 = 7%) |
| turnover_rate | float64 | 当日换手率 (小数形式) |
| amplitude | float64 | 当日振幅 (小数形式) |
| deviation | float64 | 偏离值，正值为涨幅偏离，负值为跌幅偏离 (小数形式) |
| reason | object | 上榜原因中文描述，如"日涨幅偏离值达7%" |

### 异常类型代码说明

| type 值 | 含义 |
|---------|------|
| U01 | 当日涨幅偏离值达 7% 以上 |
| D01 | 当日跌幅偏离值达 7% 以上 |
| U02 | 连续 3 个交易日内，涨幅偏离值累计达 20% 以上 |
| D02 | 连续 3 个交易日内，跌幅偏离值累计达 20% 以上 |
| U03 | 当日换手率达 20% 以上，且涨幅偏离值达 7% 以上 |

## 主键

`(secu_code, date, type)` — 同一只股票同一天可因不同异常类型出现多行。

## 已知限制

- **时间范围**: 最早从 2010 年开始，早期数据覆盖不完整
- **上市所差异**: 上交所和深交所的龙虎榜判定标准略有差异
- **部分字段为 NaN**: `change_rate`、`turnover_rate`、`amplitude` 在部分记录中为空（尤其是连续型异常 U02/D02 汇总行）
- **配额限制**: 米筐 RQData 每日流量配额 1 GB

## 使用示例

```python
import pandas as pd

# 读取某年龙虎榜数据
df = pd.read_parquet('.cache/ricequant/cn_cs_abnormal/2025.parquet')

# 筛选单日涨幅偏离（最常见的游资介入信号）
u01 = df[df['type'] == 'U01'].sort_values('date')
print(u01[['date', 'secu_code', 'deviation', 'total_turnover', 'reason']].head())

# 统计历年龙虎榜上榜次数最多的股票
all_years = pd.concat([
    pd.read_parquet(f'.cache/ricequant/cn_cs_abnormal/{y}.parquet')
    for y in range(2020, 2026)
])
top_stocks = all_years.groupby('secu_code').size().sort_values(ascending=False).head(20)
print(top_stocks)
```
