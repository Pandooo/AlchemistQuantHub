---
temp_matrix:
  owner_code: legacy_single_factors_daily
  rebuild_hint: .venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/exploration/build_temp_matrices.py
    --factors NP_ADJUST
  upstream_matrices:
  - gild_cn_eq_stock_fininfo_is_q_infopubldate_days
  - ricequant_cn_cs_basicinfo_listed_date
  stale: false
---
# temp_legacy_single_factors_daily_np_adjust_1d

> 上游: [[raw/gogoal/earnings_adjust/README|earnings_adjust]]

## 1. 来源信息
- matrix 来源: GoGoal earnings_adjust/report detail + annual disclosure anchor
- matrix 类型: temp_matrix
- 数据变形描述: temp_matrix for legacy NP_ADJUST: join rpt_earnings_adjust with rpt_forecast_stk annual reports, classify FY1 by annual disclosure dates, take 1-month median np_adjust_rate by stock, then daily ffill(limit=20)
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gogoal/earnings_adjust/README|earnings_adjust]]
- raw 字段: earnings_adjust.report_id, earnings_adjust.stock_code, earnings_adjust.report_year, earnings_adjust.np_adjust_rate, report.create_date, report.report_quarter, gild infopubldate annual anchor, ricequant listed_date
- 提取片段: build_temp_matrices.py::build_np_adjust

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 GoGoal 盈利预测调整明细
- 时间范围: 2006-01-04 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 仅供 legacy_single_factors_daily.NP_ADJUST 复现使用; 复刻旧 get_fy 中 current-ann-only 分支未纳入的行为

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_fund_mktcap_chg_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_fund_mktcap_chg_1d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_ueperc_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_ueperc_1d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_sw1_static_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_sw1_static_1d
