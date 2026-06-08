---
temp_matrix:
  owner_code: LEGACY_WHF_FACTORS_DAILY
  rebuild_hint: .venv/bin/python3 factor/research/panyue/legacy_whf_factors_daily/exploration/roa_delta_gild_candidate_audit.py
  upstream_matrices: []
  stale: false
  research_project: factor/research/panyue/legacy_whf_factors_daily
---
# temp_gild_cn_eq_stock_profit_1d_roa_q_delta_isq_parent_bs_direct

> 上游: [[raw/gild/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_fininfo/is/q + gild.cn_eq_stock_fininfo/bs/pit
- matrix 类型: temp_matrix
- 数据变形描述: WHF ROA delta Gild candidate roa_q_delta_isq_parent_bs_direct
- 派生公式: At each smoke date T, filter infopubldate<=T and enddate<=T, keep latest PIT version per report period and stock; compute single_q(npparentcompanyowners) / direct(totalassets) at offsets Q0 and Q4, then Q0_ratio - Q4_ratio.
- 初始化时间: 
- 更新时间: 
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_fininfo/is/q/{year}.parquet + .data/raw/gild/cn_eq_stock_fininfo/bs/pit/{year}.parquet/README|{year}.parquet]]
- raw 字段: npparentcompanyowners, totalassets, enddate, infopubldate
- 提取片段: PIT latest visible report sequence per stock, WHF Growth_Ratio_Q_DELTA candidate

## 3. 使用限制 + 数据局限
- 适用范围: A share all market
- 时间范围: 2015-06-26 - 2025-07-02
- 复权方式: 不复权
- 频率: 1d
- 已知局限: Research-owned candidate matrix for WHF ROA delta smoke only; Gild finance is fallback/cross-check for this F2 migration; RQ remains primary source; currently built smoke dates: 20150626, 20150629, 20150630, 20150701, 20150702, 20180626, 20180627, 20180628, 20180629, 20180702, 20200624, 20200629, 20200630, 20200701, 20200702, 20250626, 20250627, 20250630, 20250701, 20250702; standard package must replace this with stable data pipeline or base field matrix dependencies

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_pit_oprev_qdiff_formal.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_pit_oprev_qdiff_formal
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_q_totalrev_all_versions.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_q_totalrev_all_versions
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_g_yoy_pit_oprev_cum_all_versions.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_g_yoy_pit_oprev_cum_all_versions
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_pit_totalrev_qdiff_all_versions.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_pit_totalrev_qdiff_all_versions
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_profit_1d_roa_ex_q_delta_derived_deduct_bs_direct.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_profit_1d_roa_ex_q_delta_derived_deduct_bs_direct
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_pit_oprev_qdiff_all_versions.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_pit_oprev_qdiff_all_versions
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_pit_totalrev_qdiff_formal.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_pit_totalrev_qdiff_formal
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_q_oprev_formal.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_q_oprev_formal
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_profit_1d_gpm_ttm_oprev_opcost_formal.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_profit_1d_gpm_ttm_oprev_opcost_formal
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_profit_1d_gpm_ttm_totalrev_opcost_all_versions.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_profit_1d_gpm_ttm_totalrev_opcost_all_versions
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_profit_1d_gpm_ttm_totalrev_opcost_formal.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_profit_1d_gpm_ttm_totalrev_opcost_formal
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_q_oprev_all_versions.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_q_oprev_all_versions
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_q_totalrev_formal.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_q_g_yoy_q_totalrev_formal
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_profit_1d_roa_q_delta_ispit_parent_bs_direct.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_profit_1d_roa_q_delta_ispit_parent_bs_direct
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_profit_1d_gpm_ttm_oprev_opcost_all_versions.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_profit_1d_gpm_ttm_oprev_opcost_all_versions
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_g_yoy_pit_totalrev_cum_formal.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_g_yoy_pit_totalrev_cum_formal
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_profit_1d_roa_q_delta_isq_netprofit_bs_direct.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_profit_1d_roa_q_delta_isq_netprofit_bs_direct
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_g_yoy_pit_oprev_cum_formal.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_g_yoy_pit_oprev_cum_formal
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_growth_1d_sale_g_yoy_pit_totalrev_cum_all_versions.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_growth_1d_sale_g_yoy_pit_totalrev_cum_all_versions
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_profit_1d_roa_q_delta_isq_parent_bs_avg.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_profit_1d_roa_q_delta_isq_parent_bs_avg
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_cn_eq_stock_profit_1d_roa_ex_q_delta_derived_deduct_bs_avg.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_cn_eq_stock_profit_1d_roa_ex_q_delta_derived_deduct_bs_avg
