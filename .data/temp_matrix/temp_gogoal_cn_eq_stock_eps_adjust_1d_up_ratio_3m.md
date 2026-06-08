---
temp_matrix:
  owner_code: legacy_whf_factors_daily
  rebuild_hint: .venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_stock_eps_adjust/build_eps_adjust_temp_matrices.py
  upstream_matrices:
  - ricequant_cn_eq_stock_quote_1d_close
  - ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company
  stale: false
  research_project: factor/research/panyue/legacy_whf_factors_daily
---
# temp_gogoal_cn_eq_stock_eps_adjust_1d_up_ratio_3m

> 上游: [[raw/gogoal/earnings_adjust/README|earnings_adjust]]

## 1. 来源信息
- matrix 来源: GoGoal earnings_adjust WHF legacy PEPS_UP_RATIO_3M
- matrix 类型: temp_matrix
- 数据变形描述: WHF legacy EPS adjustment up/down ratio over the latest 63 SHSZ sessions: filter earnings_adjust.current_create_date in [start,T], require forecast EPS before/after values, keep forecast years after latest visible RQ report period, select the most active forecast year per stock, keep each organ's latest EPS adjustment, compute (UP-DOWN)/(UP+DOWN)+(UP-DOWN)/10000. Strict WHF PIT should additionally filter earnings_adjust.entrytime <= next_session(T) 09:00 after raw refresh.
- 派生公式: (up_count - down_count) / (up_count + down_count) + (up_count - down_count) / 10000
- 初始化时间: 2026-06-06
- 更新时间: 2026-06-06
- 初始化用户: agent
- 当前版本: v1 (更新原因: enable legacy_whf_factors_daily PEPS_UP_RATIO_3M replication)

## 2. raw 使用描述
- 来源 raw: [[raw/gogoal/earnings_adjust/README|earnings_adjust]]
- raw 字段: report_id, stock_code, organ_id, report_year, current_create_date, previous_create_date, current_forecast_eps, previous_forecast_eps; 待重拉字段: entrytime
- 提取片段: read all yearly earnings_adjust partitions; normalize stock_code to Wind; use ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company to filter report_year after latest visible report period; apply WHF get_peps_up_ratio_3m report_id/year/organ de-dup rules

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 GoGoal EPS 盈利预测调整明细
- 时间范围: 2000-01-04 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 当前落地 [[raw/gogoal/earnings_adjust/README|earnings_adjust]] 没有旧 SQL 的 `ENTRYTIME` 字段，无法复刻 `ENTRYTIME <= next_session(T)+09:00` 过滤。; RQ close 非空列近似旧 zipline ALLSHARE mask 的股票列集合。; 该矩阵是 owner 可重建 temp matrix，不进入基础 matrix catalog。; 若用于 `PEPS_ADJUST_RETURN_3M` 这类对机构集合更敏感的因子, 必须在 GoGoal raw 重拉 `entrytime` 后重建。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[temp_matrix/temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate|temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate]]: 同源盈利预测调整明细的净利润调整率 temp matrix，不能替代 EPS up/down ratio
- [[temp_matrix/temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise|temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise]]: 同源报告预测明细的净利润超预期 temp matrix，不能替代 EPS 调整方向统计
