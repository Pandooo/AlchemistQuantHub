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
# temp_ricequant_cn_eq_stock_industry_1d_sw1_static_firstindustrycode

## 1. 来源信息
- matrix 来源: RiceQuant index_components SW1 latest snapshot
- matrix 类型: temp_matrix
- 数据变形描述: temp matrix for RiceQuant static SW1 industry code: use latest RQ SW1 industry assignment as a static classification on every trading day, matching old SINGLE_FACTORS_DAILY simple_neutralization_d which joined mkt.cn_eq_stock_basicinfo_all without a date dimension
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
- 时间范围: 1990-12-19 - 2026-06-08
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 用于基础因子五口径 post_processing 的旧静态行业口径复现；matrix 名按数据语义命名，不绑定研究项目名; 故意不做 PIT 行业截断；旧脚本使用无日期维度的 basicinfo_all 静态行业; 公式内部需要 PIT 行业的因子仍直接依赖 RQ SW1 base matrix

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
