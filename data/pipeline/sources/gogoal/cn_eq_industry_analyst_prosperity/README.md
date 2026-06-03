# cn_eq_industry_analyst_prosperity — TEAM 分析师景气基础矩阵

## 概述

从 GoGoal 底层卖方预测报告、报告作者、研究员准确度、RiceQuant PIT 财报实际值和 Gild 中信一级行业归属构建 TEAM 行业轮动策略的分析师景气基础矩阵。

当前入口生成:

- `.data/matrix/gogoal_cn_eq_industry_analyst_monthly_diffusion_equal.parquet`
- `.data/matrix/gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted.parquet`
- `.data/matrix/gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted.parquet`
- `.data/matrix/gogoal_cn_eq_industry_analyst_monthly_np_change_fttm_weighted.parquet`
- `.data/matrix/gogoal_cn_eq_industry_analyst_monthly_excess_roe_change_weighted.parquet`
- `.data/matrix/gogoal_cn_eq_industry_analyst_monthly_excess_np_change_weighted.parquet`
- `.data/matrix/gogoal_cn_eq_industry_analyst_monthly_organ_n_count.parquet`
- `.data/cache/panyue_strategy_team_industry_rotation/analyst_organ_industry_panel_p14_base.parquet`
- `.data/cache/panyue_strategy_team_industry_rotation/analyst_selected_organ_industry_panel_p14_base.parquet`

## 转换口径

1. 使用 `report` (`rpt_forecast_stk`) 的年度 `forecast_np`，只取 `report_quarter=4`，同一月末使用过去 6 个月内机构-股票-预测年度的最新报告。
2. 用 RiceQuant `cn_cs_fin/is/ALL.np_parent_company_ownersTTM` 和 `cn_cs_fin/bs/ALL.equity_parent_company` 获取 T 日 PIT 可见的实际 TTM 净利润与归母权益。
3. 根据每只股票最新 PIT 财报季度决定 FY1/FY2 权重，构造 `fttm_forecast_np = FY1 * w1 + FY2 * w2`。
4. 按 p14 整体法计算 `np_change_w = Σfttm / Σnetprofit_ttm - 1`、`roe_w = Σfttm / Σequity`。
5. 以同机构覆盖的全市场股票作为 market benchmark，计算 `excess_np_change_w` 和 `excess_roe_w`。
6. 对机构-行业 `excess_roe_w` / `excess_np_change_w` 做 MA 平滑后取月环比变化；默认 `ma_window=1` 仅作为 base，construct 可写 suffixed candidate matrices 搜索 MA。
7. 机构重要性 = 机构在该行业的覆盖股票数 / 该行业股票总数。
8. 预测准确性 = 主作者上一年 `author_acc_eval.star_rating_1ym / 5`，缺失回退作者年度均值，再缺失取 0.6。
9. 扩散指数 equal 版为 top 80% 覆盖机构中的上调机构占比；weighted 版按 p14 `Σ(signal_i * weight_i) / Σ(weight_i)` 聚合，其中 `weight_i = coverage_ratio * accuracy_score`。

## 使用

```bash
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_industry_analyst_prosperity/build_analyst_base_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_industry_analyst_prosperity/build_analyst_base_matrices.py
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_industry_analyst_prosperity/build_analyst_base_matrices.py --ma-window 3 --matrix-suffix ma3
```

## 已知限制

- 研报披露了 `Σ(signal_i * weight_i) / Σ(weight_i)`，但未披露 `weight_i` 两个维度的代数组合；当前按乘法映射覆盖比例和准确性。
- 机构 market benchmark 使用同机构覆盖的可用 A 股股票集合，不是 WindA 官方成分权重。
- FY1/FY2 权重使用每只股票最新 PIT 财报季度作为“已公布季报比例”代理。
- MA 窗口原文未披露；默认 base 为 `ma_window=1`，construct 阶段按用户授权进行中间结果参数搜索。
