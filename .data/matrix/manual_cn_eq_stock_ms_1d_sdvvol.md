# manual_cn_eq_stock_ms_1d_sdvvol

> 上游: [[raw/manual/cn_eq_stock_mktinfo_1min/README|cn_eq_stock_mktinfo_1min]] · 下游: [[matrix/CATALOG|Matrix CATALOG]]

## 1. 来源信息
- matrix 来源: manual cn_eq_stock_mktinfo_1min
- 数据变形描述: 1min daily aggregation to ms feature sdvvol
- 初始化时间: 2026-05-24
- 更新时间: 2026-05-24
- 初始化用户: codex
- 当前版本: r1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/manual/cn_eq_stock_mktinfo_1min/README|cn_eq_stock_mktinfo_1min]]
- raw 字段: ts_code, trade_time, open, close, high, low, vol, amount
- 提取片段: data/pipeline/sources/internal/cn_eq_stock_ms_1d/build_ms_matrices.py

## 3. 使用限制 + 数据局限
- 适用范围: A股全市场
- 时间范围: 2010-01-04 - 2026-03-13
- 复权方式: 不复权; 特征为日内结构, factor.py 与 day rawbar 分开标准化
- 频率: 1d
- 已知局限: manual frozen snapshot, no programmatic refresh; feature list is a report-informed r1 reconstruction of disclosed ms feature families; raw starts from 2010, later than the report's 2006 stated start for day/ms

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- .data/matrix/manual_cn_eq_stock_ms_1d_ret_kurt.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_ret_kurt
- .data/matrix/manual_cn_eq_stock_ms_1d_corr_ret_vol.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_corr_ret_vol
- .data/matrix/manual_cn_eq_stock_ms_1d_ret_skew.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_ret_skew
- .data/matrix/manual_cn_eq_stock_ms_1d_volume_morning_pct.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_volume_morning_pct
- .data/matrix/manual_cn_eq_stock_ms_1d_upper_shadow.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_upper_shadow
- .data/matrix/manual_cn_eq_stock_ms_1d_corr_ret_dvol.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_corr_ret_dvol
- .data/matrix/manual_cn_eq_stock_ms_1d_vwap_close_ratio.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_vwap_close_ratio
- .data/matrix/manual_cn_eq_stock_ms_1d_high_low_range.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_high_low_range
- .data/matrix/manual_cn_eq_stock_ms_1d_body_pct.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_body_pct
- .data/matrix/manual_cn_eq_stock_ms_1d_up_vol_ratio.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_up_vol_ratio
- .data/matrix/manual_cn_eq_stock_ms_1d_jump_count.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_jump_count
- .data/matrix/manual_cn_eq_stock_ms_1d_sdvhhi.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_sdvhhi
- .data/matrix/manual_cn_eq_stock_ms_1d_ret_std.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_ret_std
- .data/matrix/manual_cn_eq_stock_ms_1d_extreme_ret_sum.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_extreme_ret_sum
- .data/matrix/manual_cn_eq_stock_ms_1d_volume_std.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_volume_std
- .data/matrix/manual_cn_eq_stock_ms_1d_volume_mean.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_volume_mean
- .data/matrix/manual_cn_eq_stock_ms_1d_overnight_ret.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_overnight_ret
- .data/matrix/manual_cn_eq_stock_ms_1d_lower_shadow.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_lower_shadow
- .data/matrix/manual_cn_eq_stock_ms_1d_volume_close_pct.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_volume_close_pct
- .data/matrix/manual_cn_eq_stock_ms_1d_ret_mean.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_ret_mean
- .data/matrix/manual_cn_eq_stock_ms_1d_intraday_ret.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_ms_1d_intraday_ret
