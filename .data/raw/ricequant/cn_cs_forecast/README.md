---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: end_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: end_date
    symbol: secu_code
---

# cn_cs_forecast — A股业绩预告

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.performance_forecast(order_book_id)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/financial-statements
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 用途

A 股上市公司业绩预告数据，包含预告类型、业绩变动区间及净利润预估范围。业绩预告在正式财报前披露，是量化策略捕捉盈利预期修正、事件驱动信号的核心数据源。可用于构建盈利惊喜 (Earnings Surprise) 因子及业绩预告事件研究。

## 数据概况

- **覆盖范围**: 2000 ~ 2026 (约 25 年)
- **分区**: 按年 ({year}.parquet)，共 25 个文件
- **主键**: `(secu_code, end_date, info_date)`

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_forecast/
├── 2000.parquet
├── 2001.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 (000001.SZ 格式) |
| end_date | datetime64[ns] | 预告所属报告期截止日期 |
| info_date | datetime64[ns] | 业绩预告披露日期 (信息可用日期) |
| rice_create_tm | datetime64[ns] | 米筐数据入库时间戳 |
| forecast_type | object | 预告类型 (如: 预增、预减、扭亏、首亏、续亏、略增、略减等) |
| forecast_description | object | 预告原文描述 |
| forecast_growth_rate_floor | float64 | 预告净利润增速下限 (%) |
| forecast_growth_rate_ceiling | float64 | 预告净利润增速上限 (%) |
| forecast_earning_floor | float64 | 预告归母净利润下限 (元) |
| forecast_earning_ceiling | float64 | 预告归母净利润上限 (元) |
| forecast_np_floor | float64 | 预告净利润下限 (元) |
| forecast_np_ceiling | float64 | 预告净利润上限 (元) |
| forecast_eps_floor | float64 | 预告每股收益下限 (元/股) |
| forecast_eps_ceiling | float64 | 预告每股收益上限 (元/股) |
| net_profit_yoy_const_forecast | float64 | 同比增速 (定量一致预测，%) |
| forecast_ne_floor | float64 | 预告扣非净利润下限 (元) |
| forecast_ne_ceiling | float64 | 预告扣非净利润上限 (元) |

## 主键

`(secu_code, end_date, info_date)` — 同一报告期若有多次更新预告，则 info_date 不同，可取最新一条。

## 已知限制

- **区间字段大量为空**: 上限/下限字段覆盖率不均，早年数据中仅有 `forecast_type` 和 `forecast_description` 有值
- **预告类型标准化**: `forecast_type` 为中文字符串，需自行映射为正负信号 (预增/扭亏 → 正向；首亏/预减 → 负向)
- **非强制披露**: 非所有公司均需发布业绩预告，覆盖面有限；创业板等早年强制披露要求不同

## 使用示例

```python
import pandas as pd

# 读取业绩预告数据
df = pd.read_parquet('.cache/ricequant/cn_cs_forecast/2024.parquet')

# PIT 过滤：只取已披露的预告
cutoff = pd.Timestamp('2024-10-31')
available = df[df['info_date'] <= cutoff]

# 构建预告方向信号
positive_types = ['预增', '扭亏', '略增', '续盈']
negative_types = ['预减', '首亏', '续亏', '略减']
available = available.copy()
available['forecast_signal'] = available['forecast_type'].map(
    lambda t: 1 if any(x in str(t) for x in positive_types)
    else (-1 if any(x in str(t) for x in negative_types) else 0)
)

# 取每股最新预告 (按 info_date 最近)
latest = (available.sort_values('info_date')
          .groupby(['secu_code', 'end_date'])
          .last()
          .reset_index())
print(latest[['secu_code', 'end_date', 'forecast_type', 'forecast_growth_rate_floor',
              'forecast_growth_rate_ceiling', 'forecast_signal']].head(10))
```
