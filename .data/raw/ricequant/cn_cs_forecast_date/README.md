---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: quarter
  symbol_col: secu_code
  form: OTV
  biz_date_is_quarter: true
  field_roles:
    ann_date: info_date
    biz_date: quarter
    symbol: secu_code
---

# cn_cs_forecast_date — A 股定期报告预约披露日

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_forecast_report_date()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod#定期报告预约披露日期
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet（按报告期 `info_date` 归年）
- **用途**: 记录上市公司各季报/年报的预约披露日及实际披露日，适用于财报披露时间分析、信息不对称研究、事件驱动策略（预期提前/延迟披露的异常信号）等场景。

## 目录结构

按年分区，每年一个 parquet 文件（按报告期截止日 `info_date` 归档）：

```
cn_cs_forecast_date/
├── 2012.parquet
├── 2013.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

- **覆盖范围**: 2012 ~ 2026
- **总行数**: 214,645
- **文件数量**: 15 个

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式） |
| quarter | object | 报告期，格式 `{year}q{n}`，如 `2024q1` 表示 2024 年一季报 |
| info_date | datetime64[ns] | 报告期截止日（如 2024q1 对应 2024-03-31） |
| first_forecast_date | datetime64[ns] | 第一次预约披露日（交易所公示的初始预计日） |
| first_change_date | datetime64[ns] | 第一次变更后的预约披露日（若有变更，否则为 NaT） |
| second_change_date | datetime64[ns] | 第二次变更后的预约披露日（若有第二次变更，否则为 NaT） |
| third_change_date | datetime64[ns] | 第三次变更后的预约披露日（若有第三次变更，否则为 NaT） |
| actual_info_date | datetime64[ns] | 实际披露日（公司最终公告的日期） |
| rice_create_tm | datetime64[ns] | 米筐数据入库时间（数据管道参考字段，非业务字段） |

## 主键

`(secu_code, quarter)` — 每家公司每个报告期唯一一行。

## 已知限制

- **起始时间**: 2012 年（交易所系统化收集预约日期的起始年份）；2012 年前无预约披露数据
- **历史变更记录稀疏**: 早期（2012～2014）`first_change_date` / `second_change_date` 可能因交易所未留存历史而缺失（NaT）
- **actual_info_date 可能未填**: 当前尚未实际披露的未来报告期，`actual_info_date` 为 NaT
- **仅覆盖 A 股**: 不含 B 股、港股、ETF 等非 A 股标的
- **quarter 只含四个节点**: q1（季报）/ q2（半年报）/ q3（三季报）/ q4（年报），不含临时公告

## 使用示例

```python
import pandas as pd
import os

# 读取单年数据
df = pd.read_parquet('.cache/ricequant/cn_cs_forecast_date/2024.parquet')

# 计算实际披露日与首次预约日的偏差天数（正数=延迟，负数=提前）
df['delay_days'] = (df['actual_info_date'] - df['first_forecast_date']).dt.days
print(df[['secu_code', 'quarter', 'first_forecast_date', 'actual_info_date', 'delay_days']].dropna().head(10))

# 读取全量数据，分析延迟披露分布
base = '.cache/ricequant/cn_cs_forecast_date'
all_dfs = [pd.read_parquet(f'{base}/{f}') for f in sorted(os.listdir(base)) if f.endswith('.parquet')]
full = pd.concat(all_dfs, ignore_index=True)

# 统计各季度实际披露时间分布
q4 = full[full['quarter'].str.endswith('q4')].copy()
q4['delay'] = (q4['actual_info_date'] - q4['first_forecast_date']).dt.days
print(q4.groupby(q4['info_date'].dt.year)['delay'].describe())
```
