---
temp_matrix:
  owner_code: LEGACY_WHF_FACTORS_DAILY
  rebuild_hint: .venv/bin/python3 factor/research/panyue/legacy_whf_factors_daily/exploration/build_hf_temp_matrices.py
  upstream_matrices: []
  stale: false
  research_project: factor/research/panyue/legacy_whf_factors_daily
---
# temp_manual_cn_eq_stock_hf_1d_vol_spike_moment_std_5

> 上游: [[raw/manual/cn_eq_stock_mktinfo_1min/README|cn_eq_stock_mktinfo_1min]]

## 1. 来源信息
- matrix 来源: manual.cn_eq_stock_mktinfo_1min
- matrix 类型: temp_matrix
- 数据变形描述: WHF high-frequency research temp matrix for HF_VOL_SPIKE_MOMENT_STD_5_SLHTZB
- 派生公式: Replicates tmp/to_whf high_frequency.py over the frozen manual 1min bundle; 5-day mean/std aggregation.
- 初始化时间: 
- 更新时间: 
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/manual/cn_eq_stock_mktinfo_1min/{year}/{date}.parquet/README|{date}.parquet]]
- raw 字段: ts_code, trade_time, close, high, low, vol, amount
- 提取片段: Read last 5 available 1min raw days <= T, compute legacy HF daily score, aggregate mean/std by symbol.

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2015-06-26 - 2025-07-02
- 复权方式: 不复权
- 频率: 1d
- 已知局限: manual 1min raw is a frozen user-provided bundle and has no automatic fetch/update pipeline; temp matrix is research-owned; standard入库前需迁移为稳定 owner pipeline 或替换为有源分钟数据; currently built dates: 20150626, 20150629, 20150630, 20150701, 20150702, 20180626, 20180627, 20180628, 20180629, 20180702, 20200624, 20200629, 20200630, 20200701, 20200702, 20250626, 20250627, 20250630, 20250701, 20250702

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_manual_cn_eq_stock_hf_1d_amihud_mean_5.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_manual_cn_eq_stock_hf_1d_amihud_mean_5
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_manual_cn_eq_stock_hf_1d_turnover_spike_moment_std_5.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_manual_cn_eq_stock_hf_1d_turnover_spike_moment_std_5
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_manual_cn_eq_stock_hf_1d_vol_period_std_5.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_manual_cn_eq_stock_hf_1d_vol_period_std_5
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_manual_cn_eq_stock_hf_1d_vol_period_mean_5.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_manual_cn_eq_stock_hf_1d_vol_period_mean_5
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_manual_cn_eq_stock_hf_1d_vol_spike_moment_mean_5.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_manual_cn_eq_stock_hf_1d_vol_spike_moment_mean_5
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_manual_cn_eq_stock_hf_1d_turnover_spike_moment_mean_5.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_manual_cn_eq_stock_hf_1d_turnover_spike_moment_mean_5
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_manual_cn_eq_stock_hf_1d_price_spike_moment_mean_5.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_manual_cn_eq_stock_hf_1d_price_spike_moment_mean_5
