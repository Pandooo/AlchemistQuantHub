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

# cn_cs_performance — A股财务快报

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.current_performance(order_book_id)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/financial-statements
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 用途

A 股上市公司财务快报数据，包含主要财务指标的绝对值及同比增速。财务快报早于正式年报/季报披露，是量化策略捕捉盈利预期修正的重要数据源。覆盖营收、利润、现金流、ROE 等核心指标及其同比变动率。

## 数据概况

- **覆盖范围**: 2003 ~ 2026 (约 22 年)
- **分区**: 按年 ({year}.parquet)，共 22 个文件
- **行数规模**: 约 292 行/年 (快报披露量相对有限)
- **主键**: `(secu_code, end_date, info_date)`

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_performance/
├── 2003.parquet
├── 2004.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 (000001.SZ 格式) |
| end_date | datetime64[ns] | 报告期结束日期 |
| info_date | datetime64[ns] | 快报披露日期 (信息可用日期) |
| rice_create_tm | datetime64[ns] | 米筐数据入库时间戳 |
| operating_revenue | float64 | 营业收入 (元) |
| gross_profit | float64 | 毛利润 (元) |
| operating_profit | float64 | 营业利润 (元) |
| total_profit | float64 | 利润总额 (元) |
| np_parent_owners | float64 | 归属于母公司净利润 (元) |
| net_profit_cut | float64 | 扣非净利润 (元) |
| net_operate_cashflow | float64 | 经营活动现金流量净额 (元) |
| total_assets | float64 | 资产总计 (元) |
| se_parent_owners | float64 | 归属于母公司股东权益 (元) |
| se_without_minority | float64 | 归属于母公司所有者权益 (不含少数股东权益，元) |
| total_shares | float64 | 总股本 (股) |
| basic_eps | float64 | 基本每股收益 (元/股) |
| eps_weighted | float64 | 加权基本每股收益 (元/股) |
| eps_cut_epscut | float64 | 扣非基本每股收益 (元/股) |
| eps_cut_weighted | float64 | 扣非加权每股收益 (元/股) |
| roe | float64 | 净资产收益率 (%) |
| roe_weighted | float64 | 加权净资产收益率 (%) |
| roe_cut | float64 | 扣非净资产收益率 (%) |
| roe_cut_weighted | float64 | 扣非加权净资产收益率 (%) |
| net_operate_cashflow_per_share | float64 | 每股经营现金流 (元/股) |
| equity_per_share | float64 | 每股净资产 (元/股) |
| operating_revenue_yoy | float64 | 营业收入同比增速 (%) |
| gross_profit_yoy | float64 | 毛利润同比增速 (%) |
| operating_profit_yoy | float64 | 营业利润同比增速 (%) |
| total_profit_yoy | float64 | 利润总额同比增速 (%) |
| np_parent_minority_pany_yoy | float64 | 归属于母公司净利润同比增速 (%) |
| ne_t_minority_ty_yoy | float64 | 扣非净利润同比增速 (%) |
| net_operate_cash_flow_yoy | float64 | 经营活动现金流量净额同比增速 (%) |
| total_assets_to_opening | float64 | 总资产较期初增幅 (%) |
| se_without_minority_to_opening | float64 | 归属于母公司所有者权益较期初增幅 (%) |
| basic_eps_yoy | float64 | 基本每股收益同比增速 (%) |
| eps_weighted_yoy | float64 | 加权基本每股收益同比增速 (%) |
| eps_cut_yoy | float64 | 扣非基本每股收益同比增速 (%) |
| eps_cut_weighted_yoy | float64 | 扣非加权每股收益同比增速 (%) |
| roe_yoy | float64 | ROE 同比增速 (%) |
| roe_weighted_yoy | float64 | 加权 ROE 同比增速 (%) |
| roe_cut_yoy | float64 | 扣非 ROE 同比增速 (%) |
| roe_cut_weighted_yoy | float64 | 扣非加权 ROE 同比增速 (%) |
| net_operate_cash_flow_per_share_yoy | float64 | 每股经营现金流同比增速 (%) |
| net_asset_psto_opening | float64 | 每股净资产较期初增幅 (%) |

## 主键

`(secu_code, end_date, info_date)` — 同一报告期若有多次更正披露，则 info_date 不同。

## 已知限制

- **覆盖面有限**: 并非所有上市公司均披露财务快报，每年约 292 条记录，覆盖率较低
- **先于正式财报**: 快报数据为预估值，可能与后续正式财报存在差异，需结合 `cn_cs_fin_pit` 使用
- **同比字段依赖上年数据**: 若上年同期数据缺失，则同比增速字段为 NaN

## 使用示例

```python
import pandas as pd

# 读取财务快报数据
df = pd.read_parquet('.cache/ricequant/cn_cs_performance/2024.parquet')

# 按披露日期过滤 (PIT 语义)
cutoff = pd.Timestamp('2024-04-30')
available = df[df['info_date'] <= cutoff]

# 筛选年报快报 (end_date 为 12-31)
annual = available[available['end_date'].dt.month == 12]

# 找出净利润高增长标的
high_growth = annual[annual['np_parent_minority_pany_yoy'] > 50].sort_values(
    'np_parent_minority_pany_yoy', ascending=False
)
print(high_growth[['secu_code', 'end_date', 'info_date', 'np_parent_owners', 'np_parent_minority_pany_yoy']].head(10))
```
