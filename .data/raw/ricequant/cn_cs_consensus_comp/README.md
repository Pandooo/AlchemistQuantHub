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

# cn_cs_consensus_comp — A股一致预期综合指标

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_consensus_comp_indicators()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 汇总多家券商研究员的盈利预测，形成每日更新的一致预期综合值，包括营收、净利润、EPS、净资产、现金流、ROE、PE/PB/PS 等估值指标及其同比增速，适用于构建分析师预期因子、基本面量化策略及选股模型。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 数据概况

- **覆盖范围**: 2010-01 ~ 2023-12
- **总行数**: 6,582,572
- **总大小**: 约 2.5 GB
- **分区**: 按年 ({year}.parquet)，共 14 个文件

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_consensus_comp/
├── 2010.parquet
├── 2011.parquet
├── ...
├── 2022.parquet
├── 2023.parquet
└── README.md
```

## 字段定义

### 基础字段

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 (000001.SZ 格式) |
| date | datetime64[ns] | 数据日期（每个交易日更新） |
| report_year_t | int64 | 当期财年（T 年），如 2021 表示 2021 年年报数据 |
| rice_create_tm | datetime64[ns] | 米筐数据入库时间 |
| create_tm | datetime64[ns] | 数据源原始创建时间 |

### 当期实际值（T 年已发布财务数据）

| 字段 | 类型 | 说明 |
|------|------|------|
| comp_operating_revenue_t | float64 | T 年营业收入实际值 (元) |
| comp_net_profit_t | float64 | T 年归母净利润实际值 (元) |
| comp_eps_t | float64 | T 年每股收益实际值 (元/股) |
| comp_net_asset_t | float64 | T 年净资产实际值 (元) |
| comp_cash_flow_t | float64 | T 年经营现金流实际值 (元) |
| comp_roe_t | float64 | T 年 ROE 实际值 (小数形式) |
| comp_pe_t | float64 | T 年市盈率 (基于实际值，倍) |
| comp_ps_t | float64 | T 年市销率 (基于实际值，倍) |
| comp_pb_t | float64 | T 年市净率 (基于实际值，倍) |
| comp_peg | float64 | T 年 PEG 比率 |
| comp_operating_revenue_growth_ratio_t | float64 | T 年营收同比增速 (小数形式) |
| comp_net_profit_growth_ratio_t | float64 | T 年归母净利润同比增速 (小数形式) |

### 一致预期值（T+1、T+2、T+3 年预测及滚动 FTM）

以下字段命名规律：`comp_con_{指标}_{期}` 其中期为 t1/t2/t3/ftm（ftm = Forward Twelve Months 未来 12 个月滚动）。

| 字段组 | 类型 | 说明 |
|--------|------|------|
| comp_con_operating_revenue_{t1/t2/t3/ftm} | float64 | 预测营业收入 (元) |
| comp_con_net_profit_{t1/t2/t3/ftm} | float64 | 预测归母净利润 (元) |
| comp_con_eps_{t1/t2/t3/ftm} | float64 | 预测每股收益 (元/股) |
| comp_con_net_asset_{t1/t2/t3/ftm} | float64 | 预测净资产 (元) |
| comp_con_cash_flow_{t1/t2/t3/ftm} | float64 | 预测经营现金流 (元) |
| comp_con_roe_{t1/t2/t3/ftm} | float64 | 预测 ROE (小数形式) |
| comp_con_pe_{t1/t2/t3/ftm} | float64 | 预测市盈率 (倍) |
| comp_con_ps_{t1/t2/t3/ftm} | float64 | 预测市销率 (倍) |
| comp_con_pb_{t1/t2/t3/ftm} | float64 | 预测市净率 (倍) |
| comp_con_operating_revenue_growth_ratio_{t1/t2/t3/ftm} | float64 | 预测营收同比增速 (小数形式) |
| comp_con_net_profit_growth_ratio_{t1/t2/t3/ftm} | float64 | 预测归母净利润同比增速 (小数形式) |
| con_grd_coef | float64 | 一致评级系数（分析师买入/增持/中性/减持/卖出的加权均值，5=买入，1=卖出） |
| con_targ_price | float64 | 一致目标价 (元) |

### 当年预测值（ty 系列，基于当年预测汇总）

| 字段 | 类型 | 说明 |
|------|------|------|
| ty_profit_{t1/t2/t3/ftm} | float64 | 当年口径预测归母净利润 (元) |
| ty_eps_{t1/t2/t3/ftm} | float64 | 当年口径预测每股收益 (元/股) |

## 主键

`(secu_code, date)` — 每只股票每个交易日唯一一行。

## 已知限制

- **时间范围**: 覆盖至 2023 年末，2024 年及以后数据未采集（可能受米筐试用配额限制）
- **覆盖率偏低**: 仅有分析师覆盖的股票才有一致预期数据，小市值/冷门股大量缺失
- **FTM 口径**: ftm（未来 12 个月滚动）字段的计算方法为按财年权重插值，与 t1 的日历年口径不同
- **数据量大**: 71 列 × 660 万行，单年文件约 180 MB，读取全量时请按列筛选
- **配额限制**: 米筐 RQData 每日流量配额 1 GB

## 使用示例

```python
import pandas as pd

# 读取某年一致预期综合数据（按需选列，避免全列读取过慢）
cols = ['secu_code', 'date', 'comp_con_eps_t1', 'comp_con_net_profit_t1',
        'comp_con_net_profit_growth_ratio_t1', 'con_grd_coef', 'con_targ_price']
df = pd.read_parquet('.cache/ricequant/cn_cs_consensus_comp/2023.parquet', columns=cols)

# 查询某只股票的一致预期 EPS 趋势
stock = df[df['secu_code'] == '000001.SZ'].sort_values('date')
print(stock[['date', 'comp_con_eps_t1', 'con_grd_coef', 'con_targ_price']].tail(10))

# 构建分析师预期上调因子（EPS 变动率）
df_sorted = df.sort_values(['secu_code', 'date'])
df_sorted['eps_revision'] = df_sorted.groupby('secu_code')['comp_con_eps_t1'].pct_change(20)
print(df_sorted[['secu_code', 'date', 'eps_revision']].dropna().head())
```
