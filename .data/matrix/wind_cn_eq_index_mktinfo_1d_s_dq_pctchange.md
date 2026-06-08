# wind_cn_eq_index_mktinfo_1d_s_dq_pctchange

> 上游: [[raw/wind/cn_eq_index_mktinfo_1d/README|cn_eq_index_mktinfo_1d]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_index_mktinfo_1d - s_dq_pctchange
- matrix 类型: raw_direct
- 数据变形描述: OTV direct index market field (ann=biz=trade_dt)
- 初始化时间: 2026-06-08
- 更新时间: 2026-06-08
- 初始化用户: agent
- 当前版本: v4 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_index_mktinfo_1d/README|cn_eq_index_mktinfo_1d]]
- raw 字段: trade_dt, wind_code, s_dq_pctchange
- 提取片段: raw[['trade_dt','wind_code','s_dq_pctchange']].dropna(...) -> pivot(ann=biz=trade_dt)

## 3. 使用限制 + 数据局限
- 适用范围: Wind 指数日行情
- 时间范围: 1990-12-19 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: (暂无)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_index_mktinfo_1d_s_dq_open|wind_cn_eq_index_mktinfo_1d_s_dq_open]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_mktinfo_1d_s_dq_open
- [[matrix/wind_cn_eq_index_mktinfo_1d_s_dq_low|wind_cn_eq_index_mktinfo_1d_s_dq_low]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_mktinfo_1d_s_dq_low
- [[matrix/wind_cn_eq_index_mktinfo_1d_s_dq_high|wind_cn_eq_index_mktinfo_1d_s_dq_high]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_mktinfo_1d_s_dq_high
- [[matrix/wind_cn_eq_index_mktinfo_1d_s_dq_preclose|wind_cn_eq_index_mktinfo_1d_s_dq_preclose]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_mktinfo_1d_s_dq_preclose
- [[matrix/wind_cn_eq_index_mktinfo_1d_s_dq_close|wind_cn_eq_index_mktinfo_1d_s_dq_close]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_mktinfo_1d_s_dq_close
- [[matrix/wind_cn_eq_index_mktinfo_1d_s_dq_amount|wind_cn_eq_index_mktinfo_1d_s_dq_amount]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_mktinfo_1d_s_dq_amount
- [[matrix/wind_cn_eq_index_mktinfo_1d_s_dq_volume|wind_cn_eq_index_mktinfo_1d_s_dq_volume]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_mktinfo_1d_s_dq_volume
- [[matrix/wind_cn_eq_index_mktinfo_1d_s_dq_change|wind_cn_eq_index_mktinfo_1d_s_dq_change]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_index_mktinfo_1d_s_dq_change
