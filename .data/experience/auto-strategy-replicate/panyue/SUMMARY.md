---
pipeline: auto-strategy-replicate
domain: strategy
user: panyue
total: 12
success: 0
failure: 8
theory: 3
method: 0
methodology: 1
last_updated: 2026-06-04
---

# panyue / auto-strategy-replicate 经验池 — 摘要

> 导航: [[../../INDEX|← 经验总索引]]

## 条目索引

| # | tag | category | 来源策略 | 文件 |
|---|---|---|---|---|
| 1 | data_consume / PIT | 失败 (critical) | garp_low_vol_dividend_growth | [[entries/mrq_vs_all_ann_date\|mrq_vs_all_ann_date]] |
| 2 | factor_spec / financial_data | 失败 (medium) | garp_low_vol_dividend_growth | [[entries/cumulative_np_single_quarter_diff\|cumulative_np_single_quarter_diff]] |
| 3 | factor_spec / coverage | 失败 (high) | garp_low_vol_dividend_growth | [[entries/structural_model_coverage_trap\|structural_model_coverage_trap]] |
| 4 | exec_constraint / rqalpha | 失败 (high) | garp_low_vol_dividend_growth | [[entries/rqalpha_dividend_split_nav_bias\|rqalpha_dividend_split_nav_bias]] |
| 5 | performance / rqalpha | 失败 (high) | garp_low_vol_dividend_growth | [[entries/rqalpha_dividend_event_performance\|rqalpha_dividend_event_performance]] |
| 6 | exec_constraint / framework | 理论 (medium) | garp_low_vol_dividend_growth | [[entries/rqalpha_commission_multiplier_calc\|rqalpha_commission_multiplier_calc]] |
| 7 | formula / factor_spec | 理论 (medium) | garp_low_vol_dividend_growth | [[entries/growth_rate_ambiguity_diff_vs_ratio\|growth_rate_ambiguity_diff_vs_ratio]] |
| 8 | methodology / debugging | 方法论 (high) | garp_low_vol_dividend_growth | [[entries/diagnosis_priority_chain\|diagnosis_priority_chain]] |
| 9 | execution / rqalpha | 失败 | limit_up_pullback_alpha | [[entries/rqalpha_open_execution_timing\|rqalpha_open_execution_timing]] |
| 10 | execution / circuit_breaker | 失败 | limit_up_pullback_alpha | [[entries/circuit_breaker_deadlock\|circuit_breaker_deadlock]] |
| 11 | execution / timing | 失败 | limit_up_pullback_alpha | [[entries/execution_timing_sensitivity\|execution_timing_sensitivity]] |
| 12 | data_consume / stock_hot | 失败 (high) | team_industry_rotation | [[entries/stock_hot_market_denominator\|stock_hot_market_denominator]] |

## 策略版本笔记

（暂无 — `factors/` 等价目录为 `strategies/`, 当前为空）

## 近期沉淀亮点

- 2026-05-23: garp_low_vol_dividend_growth 全流程复盘, 沉淀 8 条 (data_consume / factor_spec / exec_constraint / methodology)
- 2026-05-22 至 2026-05-23: limit_up_pullback_alpha 策略复现 + 多轮 align 失败, 沉淀 3 条 execution timing 类经验
- 2026-06-04: team_industry_rotation r10 Wind A 基金 T 修复, 沉淀 stock_hot 全市场市值分母陷阱
