---
temp_matrix:
  owner_code: LEGACY_WHF_FACTORS_DAILY
  rebuild_hint: .venv/bin/python3 factor/research/panyue/legacy_whf_factors_daily/exploration/build_spread_bias_temp_matrices.py
  upstream_matrices:
  - ricequant_cn_eq_stock_quote_1d_close
  - ricequant_cn_eq_stock_quote_1d_prev_close
  - wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_close
  stale: false
  research_project: factor/research/panyue/legacy_whf_factors_daily
---
# temp_gild_wind_cn_eq_stock_spread_bias_1d_60

> 上游: [[raw/gild/cn_eq_stock_industry/README|cn_eq_stock_industry]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_industry + wind.cn_eq_index_basicinfo + wind.cn_eq_index_wind_industries_mktinfo_1d + ricequant.cn_cs_quote_1d
- matrix 类型: temp_matrix
- 数据变形描述: WHF SPREAD_BIAS research temp matrix for SPREAD_BIAS_60_SLHTZB
- 派生公式: Replicates tmp/to_whf technical.py SPREAD_BIAS using RQ raw close/prev_close adjustment, Gild Standard=37 CITICS 2019 level-3 industry state, and Wind CITICS level-3 industry index close. Duplicated normalized Wind level-3 index names prefer legacy old/expired index codes to match WHF index_list around the CITICS 2019 remap.
- 初始化时间: 
- 更新时间: 
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_industry/README|cn_eq_stock_industry]]
- raw 字段: gild: secucode, exchange, infopubldate, canceldate, standard, thirdindustrycode, thirdindustryname, wind basicinfo: wind_code, s_info_name, s_info_publisher, s_info_indexstyle, s_info_listdate, expire_date
- 提取片段: For each T, take the last N RQ trading days, rebuild legacy adjusted stock close from close/prev_close, map each stock to active CITICS level-3 Wind index, then return (last(log(stock)-log(index))-mean)/std(ddof=0).

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2015-06-26 - 2025-07-02
- 复权方式: 不复权
- 频率: 1d
- 已知局限: Gild Standard=37 uses infopubldate as both effective date and visible date because local RQ CITICS 2019 historical raw is not landed.; Wind CITICS level-3 index mapping coverage at build time: 276/276 current Gild thirdindustrycode values.; Duplicated normalized Wind level-3 names prefer old/expired index codes; this approximates WHF legacy index_list/AIndexDescription before current Wind marks old indices as 退市.; temp matrix is research-owned; standard入库前需迁移为稳定 owner pipeline 或改为直接可审计数据依赖。; currently built dates: 20150626, 20150629, 20150630, 20150701, 20150702, 20180626, 20180627, 20180628, 20180629, 20180702, 20200624, 20200629, 20200630, 20200701, 20200702, 20250626, 20250627, 20250630, 20250701, 20250702

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_wind_cn_eq_stock_spread_bias_1d_5.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_wind_cn_eq_stock_spread_bias_1d_5
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_wind_cn_eq_stock_spread_bias_1d_20.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_wind_cn_eq_stock_spread_bias_1d_20
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_wind_cn_eq_stock_spread_bias_1d_250.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_wind_cn_eq_stock_spread_bias_1d_250
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_wind_cn_eq_stock_spread_bias_1d_180.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_wind_cn_eq_stock_spread_bias_1d_180
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gild_wind_cn_eq_stock_spread_bias_1d_120.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gild_wind_cn_eq_stock_spread_bias_1d_120
