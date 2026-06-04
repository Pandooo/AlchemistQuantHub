# wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event

> 上游: [[raw/wind/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_fininfo/is/MRQ — AShareIncome announcement event
- 数据变形描述: OTV sparse announcement event: ann_dt x wind_code -> 1
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: legacy_single_factors_daily AOG strict Wind event source)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/is/MRQ/README|MRQ]]
- raw 字段: wind_code, ann_dt
- 提取片段: drop duplicate wind_code/ann_dt; set event=1.0

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-12-31 - 2026-06-04
- 复权方式: 不复权
- 频率: sparse_event
- 已知局限: 仅使用 statement_type=408001000 合并本期; Wind 财务 raw 会将修正报告合入历史版本; 本 matrix 仅作为 legacy AOG 公告事件口径输入

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_undistributed_profit|wind_cn_eq_stock_fininfo_bs_mrq_undistributed_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_undistributed_profit
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp|wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp
- [[matrix/wind_cn_eq_stock_fininfo_is_q_net_profit|wind_cn_eq_stock_fininfo_is_q_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_q_net_profit
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_net_profit|wind_cn_eq_stock_fininfo_is_ttm_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_net_profit
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_se|wind_cn_eq_stock_fininfo_bs_mrq_se]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_se
