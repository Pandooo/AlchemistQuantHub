---
matrix_schema:
  ann_date_col: date
  biz_date_col: fiscal_year
  symbol_col: secu_code
  form: OTV
  biz_date_is_year: true
  field_roles:
    ann_date: date
    biz_date: fiscal_year
    symbol: secu_code
---

# cn_cs_consensus_indicator — A股盈利预测（分析师逐条）

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_consensus_indicator()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录每家券商研究员针对每只股票发布的盈利预测原始数据，包含净利润、营收、EPS、BPS、现金流等预测值，以及评级和目标价信息。与 `cn_cs_consensus_comp`（一致预期汇总）不同，本数据集保留到机构/分析师粒度，适用于研究分析师分歧度、预测准确率、情绪信号等高频因子。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 数据概况

- **覆盖范围**: 2010-01 ~ 2026-04
- **总行数**: 4,601,965
- **总大小**: 约 3 GB
- **分区**: 按年 ({year}.parquet)，共 17 个文件

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_consensus_indicator/
├── 2010.parquet
├── 2011.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

## 字段定义

### 基础信息字段

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 (000001.SZ 格式) |
| date | datetime64[ns] | 报告发布日期（该研报进入米筐库的日期，用于 point-in-time 使用） |
| institute | object | 发布机构名称（券商全称，如"中泰证券"、"浙商证券"） |
| fiscal_year | uint32 | 预测财年（如 2025 表示对 2025 年的预测） |
| report_title | object | 研报标题 |
| author | object | 分析师姓名（多人逗号分隔） |
| data_source | float16 | 数据来源标识（0=原始研报，1=数据服务商补录） |
| rice_create_tm | datetime64[ns] | 米筐数据入库时间 |
| create_tm | datetime64[ns] | 数据源原始创建时间 |
| create_time | datetime64[ns] | 研报实际撰写时间 |
| report_main_id | object | 研报主 ID（用于关联同一研报的多条预测记录） |
| share_cap_chg_date | datetime64[ns] | 每股指标对应的股本变动日期（用于还原 EPS 等每股指标） |
| summary | object | 研报核心观点摘要（全文，较长） |

### 盈利预测字段（T/T+1/T+2 三期）

命名规律：`{指标}_{t/t1/t2}` 分别对应当年、下年、下下年预测。

| 字段组 | 类型 | 说明 |
|--------|------|------|
| net_profit_{t/t1/t2} | float64 | 预测归母净利润 (元) |
| revenue_{t/t1/t2} | float64 | 预测营业收入 (元) |
| net_asset_{t/t1/t2} | float64 | 预测净资产 (元) |
| cash_from_operating_activities_{t/t1/t2} | float64 | 预测经营活动现金流量净额 (元) |
| profit_from_operation_{t/t1/t2} | float64 | 预测营业利润 (元) |
| cost_of_goods_sold_{t/t1/t2} | float64 | 预测营业成本 (元) |
| profit_before_tax_{t/t1/t2} | float64 | 预测税前利润 (元) |
| ebit_{t/t1/t2} | float64 | 预测 EBIT（息税前利润）(元) |
| ebitda_{t/t1/t2} | float64 | 预测 EBITDA (元) |
| profit_res_{t/t1/t2} | float64 | 预测未分配利润 (元) |
| operating_revenue_per_share_{t/t1/t2} | float64 | 预测每股营业收入 (元/股) |
| eps_{t/t1/t2} | float64 | 预测每股收益 EPS (元/股) |
| bps_{t/t1/t2} | float64 | 预测每股净资产 BPS (元/股) |
| operate_cash_flow_per_share_{t/t1/t2} | float64 | 预测每股经营现金流 (元/股) |

### 预测变动字段（相对上次预测的变动）

| 字段组 | 类型 | 说明 |
|--------|------|------|
| profit_chg_{t/t1/t2} | float64 | 本次净利润预测相对上次的变动额 (元) |
| grade_chg_{t/t1/t2} | float64 | 评级变动（正=上调，负=下调） |
| targ_price_chg_{t/t1/t2} | float64 | 目标价变动 (元) |
| chg_reason_{t/t1/t2} | object | 预测变动原因文字说明 |

### 评级与目标价

| 字段 | 类型 | 说明 |
|------|------|------|
| grade_coef | float64 | 评级系数（5=买入/强烈推荐，4=增持/推荐，3=中性，2=减持，1=卖出） |
| targ_price | float64 | 目标价 (元)，为分析师对该股未来 6-12 个月的价格预测 |

## 主键

`(secu_code, date, institute, fiscal_year)` — 同一机构对同一股票同一财年在同一日期仅有一条记录。

## 已知限制

- **Point-in-time 重要**: `date` 字段为米筐收录日期，严格用于 PIT（point-in-time）回测，避免未来数据泄露
- **大量稀疏字段**: 多数预测仅填写 1~2 个核心指标，其余字段为 NaN
- **summary 字段巨大**: 研报摘要全文可达数千字，全列读取内存消耗高，建议按需选列
- **data_source=1 为补录**: `data_source=1` 的记录由数据服务商回填，时效性和准确性低于原始研报（`data_source=0`）
- **fiscal_year 是预测年份非发布年份**: 不要将 fiscal_year 与 date.year 混淆，同一年度的预测可能在多年前就已发布
- **数据量大**: 69 列 × 460 万行，单年文件约 180 MB，读取时建议选列

## 使用示例

```python
import pandas as pd

# 读取某年盈利预测数据（按需选列）
cols = ['secu_code', 'date', 'institute', 'fiscal_year',
        'eps_t1', 'net_profit_t1', 'grade_coef', 'targ_price']
df = pd.read_parquet('.cache/ricequant/cn_cs_consensus_indicator/2025.parquet', columns=cols)

# 过滤原始研报（排除补录数据），只看 T+1 年预测
df_raw = df[df['date'].notna() & df['eps_t1'].notna()]

# 计算某只股票的 EPS 预测分歧度（标准差/均值）
stock = df_raw[
    (df_raw['secu_code'] == '000001.SZ') &
    (df_raw['fiscal_year'] == 2025)
]
eps_std = stock.groupby('date')['eps_t1'].std()
eps_mean = stock.groupby('date')['eps_t1'].mean()
dispersion = (eps_std / eps_mean).rename('eps_dispersion')
print(dispersion.tail(10))

# 统计各机构对某股票的评级分布
rating_dist = stock.groupby('institute')['grade_coef'].mean().sort_values()
print(rating_dist)
```
