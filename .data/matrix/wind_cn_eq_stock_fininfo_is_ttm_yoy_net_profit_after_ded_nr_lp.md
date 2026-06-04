# wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp

> 上游: [[raw/wind/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_fininfo/is/TTM_YOY - net_profit_after_ded_nr_lp
- 数据变形描述: OTV PIT event: ann=ann_dt, biz=report_period; Wind TTM_YOY 扣非净利润同比增速
- 初始化时间: 2026-06-01
- 更新时间: 2026-06-01
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/is/TTM_YOY/README|TTM_YOY]]
- raw 字段: wind_code, ann_dt, report_period, net_profit_after_ded_nr_lp
- 提取片段: raw[['wind_code','ann_dt','report_period','net_profit_after_ded_nr_lp']].query('wind_code 为标准 A 股代码').dropna(subset=['ann_dt','report_period','net_profit_after_ded_nr_lp']) -> pivot(ann=ann_dt,biz=report_period)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1998-12-31 - 2026-03-31
- 复权方式: 不复权
- 频率: event
- 已知局限: Wind 原字段说明为扣非净利润 TTM 同比增速；用于替换 RiceQuant inc_net_profit_ttm 全空字段。; matrix 保留公告日与报告期双索引；日频因子消费必须在 Dependency 中声明 sparse_ffill=True。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_undistributed_profit|wind_cn_eq_stock_fininfo_bs_mrq_undistributed_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_undistributed_profit
- [[matrix/wind_cn_eq_stock_fininfo_is_q_net_profit|wind_cn_eq_stock_fininfo_is_q_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_q_net_profit
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_net_profit|wind_cn_eq_stock_fininfo_is_ttm_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_net_profit
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_se|wind_cn_eq_stock_fininfo_bs_mrq_se]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_se
