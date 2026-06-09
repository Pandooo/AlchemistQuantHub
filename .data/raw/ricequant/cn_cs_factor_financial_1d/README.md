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

# cn_cs_factor_financial_1d — A股财务衍生因子 (日度)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]] · [[raw/ricequant/cn_cs_factor/FIELD_INDEX|因子库字段全集]]
> 下游: [[matrix/catalog|matrix catalog]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_factor(codes, factors, start_date, end_date)`
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet
- **字段审计**: 2026-06-03 通过 `rqdatac.get_all_factor_names()` 校验，当前 30 个业务字段均在 live 因子名中；ROIC 三项与 EPS 加速度候选两项通过 `backfill-fields` 按目标指标并回本数据集

## 用途

A 股全市场日度财务衍生因子数据，由米筐基于财务报表与行情预计算。当前 raw 选取盈利质量、自由现金流、偿债能力、估值补充、成长类字段，并补齐基本面重构复现所需的 MRQ/TTM 财务字段，作为 matrix 层和标准因子维护的候选上游。

## 动态因子补齐流程

米筐 `get_factor` 因子库的 live 全量字段名见 [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor FIELD_INDEX]]。本 raw 只是当前已落地的 curated subset；如果业务需要任何尚未出现在本 raw 的字段对应全量 matrix，必须先通过 `auto-data:ricequant` 在 raw 配置中补齐并落地该字段，再通过 matrix-build 转为 matrix，最后才能在因子/策略中消费。字段进入 `data/pipeline/sources/ricequant/config.yaml` 并完成 raw 落地后，会自动跟随 RiceQuant 增量更新机制持续维护。

## 数据概况

- **覆盖范围**: 2005 ~ 2026
- **分区**: 按年 ({year}.parquet)，共 22 个文件
- **总行数**: 15,877,808
- **总大小**: 547.45 MB
- **主键**: `(secu_code, date)`

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 (000001.SZ 格式) |
| date | datetime64[ns] | 交易日期 |
| ebit | float64 | EBIT，息税前利润 |
| ebitda | float64 | EBITDA，息税折旧摊销前利润 |
| fcff | float64 | 企业自由现金流 |
| fcfe | float64 | 股权自由现金流 |
| return_on_invested_capital | float64 | 投入资本回报率 |
| return_on_invested_capital_lyr | float64 | 投入资本回报率 LYR 口径 |
| return_on_invested_capital_ttm | float64 | 投入资本回报率 TTM 口径 |
| ocf_to_debt | float64 | 经营现金流与债务比 |
| operating_cash_flow_per_share | float64 | 每股经营活动现金流 |
| debt_to_asset_ratio | float64 | 资产负债率 |
| current_ratio | float64 | 流动比率 |
| quick_ratio | float64 | 速动比率 |
| debt_to_equity_ratio | float64 | 产权比率 / 债务权益比 |
| pe_ratio_lyr | float64 | 市盈率 LYR |
| pb_ratio_ttm | float64 | 市净率 TTM |
| pcf_ratio_lyr | float64 | 市现率 LYR |
| pcf_ratio_ttm | float64 | 市现率 TTM |
| ev_to_ebitda | float64 | 企业价值 / EBITDA |
| inc_revenue | float64 | 营业收入增长率 |
| operating_profit_growth_ratio_ttm | float64 | 营业利润 TTM 同比增速 |
| net_profit_growth_ratio_ttm | float64 | 净利润 TTM 同比增速 |
| net_asset_growth_ratio_lyr | float64 | 净资产 LYR 同比增速 |
| net_profit_parent_company_mrq_0 | float64 | 归母净利润 MRQ 口径 |
| net_profit_parent_company_ttm_0 | float64 | 归母净利润 TTM 口径 |
| operating_revenue_mrq_0 | float64 | 营业收入 MRQ 口径 |
| cash_flow_from_operating_activities_mrq_0 | float64 | 经营活动现金流净额 MRQ 口径 |
| cash_equivalent_mrq_0 | float64 | 现金及现金等价物 MRQ 口径 |
| dividend_amount_ttm0 | float64 | 分红金额 TTM0 口径 |
| adjusted_earnings_per_share | float64 | 扣非每股收益候选口径 |
| adjusted_fully_diluted_earnings_per_share | float64 | 扣非全面摊薄每股收益候选口径 |

## 已知限制

- **日频预计算因子**: 字段由米筐按交易日预计算，PIT 口径以米筐实现为准
- **口径差异**: `ebit`、`fcff`、`fcfe` 等字段可能与 Wind/GILD 自建公式存在差异；跨源对比需先读对应 raw/matrix 元数据
- **空值**: 上市时间较短、行业口径特殊或财报披露不足的股票可能为空
