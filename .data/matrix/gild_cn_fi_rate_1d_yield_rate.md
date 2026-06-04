# gild_cn_fi_rate_1d_yield_rate

> 上游: [[raw/gild/cn_fi_rate/README|cn_fi_rate]]

## 1. 来源信息
- matrix 来源: gild.cn_fi_rate — ChinaBond CCDC yield curves
- 数据变形描述: OTV: compose curve_code + yield_type_code + years_to_maturity into curve_key, pivot end_date x curve_key -> yield_rate. Full raw history, no strategy-date slicing.
- 初始化时间: 2026-05-31
- 更新时间: 2026-06-04
- 初始化用户: codex
- 当前版本: v3 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_fi_rate/README|cn_fi_rate]]
- raw 字段: end_date, curve_code, curve_type, yield_type, yield_type_code, years_to_maturity, yield_rate, curve_key
- 提取片段: curve_key = curve{curve_code}_yt{yield_type_code}_{years_to_maturity}y; pivot(index=end_date, columns=curve_key, values=yield_rate)

## 3. 使用限制 + 数据局限
- 适用范围: ChinaBond yield curves: CGB curve_code=10 and CDB curve_code=12; all available maturities and yield types in local raw cache
- 时间范围: 2002-01-04 - 2026-06-03
- 复权方式: not applicable
- 频率: 1d
- 已知局限: yield_rate is decimal, e.g. 0.025 means 2.5%.; Policy bank curve curve_code=12 stops after 2016-08-12; 2017+ mostly treasury curve_code=10.; curve_key encodes yield_type_code: 1=YTM, 2=spot. FED model should use curve10_yt1_10y unless SPEC overrides.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
