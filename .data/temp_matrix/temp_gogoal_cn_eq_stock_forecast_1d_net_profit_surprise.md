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
# temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise

> 上游: [[raw/gogoal/report/README|report]]

## 1. 来源信息
- matrix 来源: GoGoal report detail + RQ PIT income statement net_profit_parent_company
- matrix 类型: temp_matrix
- 数据变形描述: temp matrix for GoGoal net profit surprise: keep GoGoal report organ-level forecast_np detail, filter annual report forecasts with reliability, classify FY1 by legacy get_fy annual disclosure boundary, join RQ PIT first-visible parent net profit by report period, take each organ's last forecast between previous and current report announcement, average organ forecasts, split annual forecast into quarterly expected net profit, and daily ffill(limit=200). Strict WHF UEPERC used GoGoal report.entrytime together with create_date and a Wind actual-profit mixed chain; this matrix is not a full WHF UEPERC reproduction.
- 初始化时间: 
- 更新时间: 
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gogoal/report/README|report]]
- raw 字段: report.stock_code, report.create_date, report.report_year, report.report_quarter, report.reliability, report.organ_id, report.forecast_np, ricequant net_profit_parent_company ann_date/biz_date, ricequant trading calendar, gild annual disclosure anchor for legacy get_fy; 待重拉字段: report.entrytime
- 提取片段: build_temp_matrices.py::build_ueperc

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 GoGoal 年度归母净利润预测超预期 legacy visibility
- 时间范围: 2007-04-12 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 用于基础因子 UEPERC 的候选口径复现；matrix 名按数据语义命名，不绑定研究项目名; GoGoal forecast 使用 raw 明细，避免 by-year forecast_np matrix 对同日多机构报告的提前聚合; 当前上游 [[raw/gogoal/report/README|report]] 缺 `entrytime`, 只能用 `create_date` 近似预测可见性；财报真实值使用 RQ PIT first-visible 归母净利润 YTD 重构单季值；旧 WHF 源为 Wind 正式财报/快报/预告混合实际值，仍需单独审计供应商和处理链差异。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[temp_matrix/temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate|temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate]]: 同源盈利预测调整率 temp matrix，不能替代 UEPERC 的报告预测超预期明细。
