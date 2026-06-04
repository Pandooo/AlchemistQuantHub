# gogoal_cn_eq_industry_analyst_monthly_organ_n_count

## 1. 来源信息
- matrix 来源: gogoal.report + report_author + author_acc_eval + ricequant PIT IS/BS + gild CITIC industry
- 数据变形描述: TEAM p14-p15 analyst base: bottom-up organ-stock FY1/FY2 net-profit forecast blended by published-quarter progress to FTTM, divided by RiceQuant actual TTM net profit/equity, relative to institution market benchmark, MA-smoothed before monthly delta, then top-80% coverage institution diffusion.
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v2 (更新原因: TEAM industry rotation strict analyst p14 data repair)

## 2. raw 使用描述
- 来源 raw: .data/raw/gogoal/
- raw 字段: gogoal.report: report_id, stock_code, organ_id, create_date, report_year, report_quarter, forecast_np, gogoal.report_author: report_id, author_id, is_main, rank, gogoal.author_acc_eval: author_id, stock_code, report_year, star_rating_1ym, ricequant.cn_cs_fin.is.ALL: np_parent_company_ownersTTM, ricequant.cn_cs_fin.bs.ALL: equity_parent_company
- 提取片段: build_analyst_base_matrices.py: latest six-month organ-stock-year report; FTTM net profit = FY1/FY2 blend by PIT published quarter; roe_w=sum(fttm)/sum(equity); excess_roe_w=roe_w/market_roe_w; signal=delta(MA(excess_roe_w))>0; weighted diffusion=sum(signal*w)/sum(w).

## 3. 使用限制 + 数据局限
- 适用范围: 中信一级行业 CI005001-CI005030
- 时间范围: 2006-01-25 - 2026-06-03
- 复权方式: not applicable
- 频率: monthly month-end PIT snapshot
- 已知局限: weight_i is mapped as coverage_ratio * star_rating_1ym/5; the report discloses the two dimensions but not their exact algebraic combination.; institution market benchmark is computed from stocks covered by the same institution and belonging to the available A-share universe.; FY1/FY2 weights use each stock's latest PIT financial quarter as the published-quarter proxy.; MA window used for this matrix build: 1; construct may write suffixed candidate matrices for parameter search.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_excess_np_change_weighted_ma7|gogoal_cn_eq_industry_analyst_monthly_excess_np_change_weighted_ma7]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_excess_np_change_weighted_ma7
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted_ma7|gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted_ma7]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted_ma7
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted|gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted_ma7|gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted_ma7]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted_ma7
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_excess_np_change_weighted|gogoal_cn_eq_industry_analyst_monthly_excess_np_change_weighted]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_excess_np_change_weighted
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_diffusion_equal|gogoal_cn_eq_industry_analyst_monthly_diffusion_equal]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_diffusion_equal
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_np_change_fttm_weighted|gogoal_cn_eq_industry_analyst_monthly_np_change_fttm_weighted]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_np_change_fttm_weighted
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_np_change_fttm_weighted_ma7|gogoal_cn_eq_industry_analyst_monthly_np_change_fttm_weighted_ma7]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_np_change_fttm_weighted_ma7
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_excess_roe_change_weighted|gogoal_cn_eq_industry_analyst_monthly_excess_roe_change_weighted]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_excess_roe_change_weighted
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_organ_n_count_ma7|gogoal_cn_eq_industry_analyst_monthly_organ_n_count_ma7]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_organ_n_count_ma7
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_excess_roe_change_weighted_ma7|gogoal_cn_eq_industry_analyst_monthly_excess_roe_change_weighted_ma7]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_excess_roe_change_weighted_ma7
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted|gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted
- [[matrix/gogoal_cn_eq_industry_analyst_monthly_diffusion_equal_ma7|gogoal_cn_eq_industry_analyst_monthly_diffusion_equal_ma7]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_industry_analyst_monthly_diffusion_equal_ma7
