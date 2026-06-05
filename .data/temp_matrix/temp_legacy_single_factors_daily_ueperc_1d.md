---
temp_matrix:
  owner_code: legacy_single_factors_daily
  rebuild_hint: .venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/exploration/build_temp_matrices.py
    --factors UEPERC
  upstream_matrices:
  - ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company
  - ricequant_cn_all_market_trading_calendar_1d_is_open
  - ricequant_cn_cs_basicinfo_listed_date
  - gild_cn_eq_stock_fininfo_is_q_infopubldate_days
  - ricequant_cn_eq_stock_quote_1d_close_adj
  stale: false
---
# temp_legacy_single_factors_daily_ueperc_1d

> 上游: [[raw/gogoal/report/README|report]]

## 1. 来源信息
- matrix 来源: GoGoal report detail + RQ PIT income statement net_profit_parent_company
- matrix 类型: temp_matrix
- 数据变形描述: temp_matrix for legacy UEPERC: keep GoGoal report organ-level forecast_np detail, filter annual report forecasts with reliability, classify FY1 by legacy get_fy annual disclosure boundary, join RQ PIT first-visible parent net profit by report period, take each organ's last forecast between previous and current report announcement, average organ forecasts, split annual forecast into quarterly expected net profit, and daily ffill(limit=200)
- 初始化时间: 
- 更新时间: 
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gogoal/report/README|report]]
- raw 字段: report.stock_code, report.create_date, report.report_year, report.report_quarter, report.reliability, report.organ_id, report.forecast_np, ricequant net_profit_parent_company ann_date/biz_date, ricequant trading calendar, gild annual disclosure anchor for legacy get_fy
- 提取片段: build_temp_matrices.py::build_ueperc

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 GoGoal 年度归母净利润预测超预期 legacy visibility
- 时间范围: 2007-04-12 - 2015-07-02
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 仅供 legacy_single_factors_daily.UEPERC 复现使用; GoGoal forecast 使用 raw 明细，避免 by-year forecast_np matrix 对同日多机构报告的提前聚合; 财报真实值使用 RQ PIT first-visible 归母净利润 YTD 重构单季值；旧源为 Wind/MKT 财务指标，仍可能存在供应商差异

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_np_adjust_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_np_adjust_1d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_fund_mktcap_chg_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_fund_mktcap_chg_1d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_sw1_static_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_sw1_static_1d
