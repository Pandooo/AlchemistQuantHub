# wind_cn_eq_index_wind_industries_mktinfo_1d_mv_total

> 上游: [[raw/wind/cn_eq_index_wind_industries_mktinfo_1d/README|cn_eq_index_wind_industries_mktinfo_1d]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_index_wind_industries_mktinfo_1d — mv_total
- matrix 类型: raw_direct
- 数据变形描述: OTV dual-index pivot trade_dt x wind_code -> mv_total
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: legacy_single_factors_daily Wind industry return quote field group)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_index_wind_industries_mktinfo_1d/README|cn_eq_index_wind_industries_mktinfo_1d]]
- raw 字段: wind_code, trade_dt, mv_total
- 提取片段: read all yearly partitions <= current year; pivot field=mv_total

## 3. 使用限制 + 数据局限
- 适用范围: Wind 自编行业/主题/宽基等指数全量
- 时间范围: 1990-01-04 - 2026-06-03
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 该 raw 是 Wind 自编行业/主题等指数行情, 不含 801xxx.SI 申万一级代码; 行情类双 index 为 ann_date == biz_date == trade_dt

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_high|wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_high]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_high
- [[matrix/wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_amount|wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_amount]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_amount
- [[matrix/wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_open|wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_open]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_open
- [[matrix/wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_low|wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_low]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_low
- [[matrix/wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_change|wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_change]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_change
- [[matrix/wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_close|wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_close]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_close
- [[matrix/wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_preclose|wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_preclose]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_preclose
- [[matrix/wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_volume|wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_volume]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_volume
- [[matrix/wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_pctchange|wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_pctchange]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_pctchange
