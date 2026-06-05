---
temp_matrix:
  owner_code: legacy_single_factors_daily
  rebuild_hint: .venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/exploration/build_temp_matrices.py
    --factors <FACTOR_CODE>
  upstream_matrices:
  - ricequant_cn_eq_stock_industry_sw1_firstindustrycode
  - ricequant_cn_all_market_trading_calendar_1d_is_open
  stale: false
---
# temp_legacy_single_factors_daily_sw1_static_1d

## 1. 来源信息
- matrix 来源: RiceQuant index_components SW1 latest snapshot
- matrix 类型: temp_matrix
- 数据变形描述: temp_matrix for legacy post_processing: use latest RQ SW1 industry assignment as a static classification on every trading day, matching old SINGLE_FACTORS_DAILY simple_neutralization_d which joined mkt.cn_eq_stock_basicinfo_all without a date dimension
- 初始化时间: 
- 更新时间: 
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: .data/matrix/ricequant_cn_eq_stock_industry_sw1_firstindustrycode.parquet
- raw 字段: latest stock -> SW1 firstindustrycode state
- 提取片段: build_temp_matrices.py::build_static_sw1

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 legacy static SW1 classification
- 时间范围: 1990-12-19 - 2015-07-02
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 仅供 legacy_single_factors_daily 五口径 post_processing 复现使用; 故意不做 PIT 行业截断；旧脚本使用无日期维度的 basicinfo_all 静态行业; 公式内部需要 PIT 行业的因子仍直接依赖 RQ SW1 base matrix

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_np_adjust_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_np_adjust_1d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_fund_mktcap_chg_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_fund_mktcap_chg_1d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_ueperc_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_ueperc_1d
