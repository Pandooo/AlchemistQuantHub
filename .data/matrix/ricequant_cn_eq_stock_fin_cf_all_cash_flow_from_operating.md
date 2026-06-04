# ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating

> 上游: [[raw/ricequant/cn_cs_fin/README|cn_cs_fin]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_fin/cf/ALL - cash_flow_from_operating_activities
- 数据变形描述: OTV dual index PIT: ann=info_date, biz=quarter parsed by pandas, value=cash_flow_from_operating_activities
- 初始化时间: 2026-06-02
- 更新时间: 2026-06-02
- 初始化用户: agent
- 当前版本: v3 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_fin/cf/ALL/README|ALL]]
- raw 字段: secu_code, quarter, info_date, cash_flow_from_operating_activities
- 提取片段: raw[['secu_code','quarter','info_date','cash_flow_from_operating_activities']].dropna(subset=['info_date','quarter','cash_flow_from_operating_activities']) -> pivot(ann=info_date,biz=quarter)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场现金流量表 PIT 全版本
- 时间范围: 2005-01-01 - 2026-01-01
- 复权方式: 不复权
- 频率: 1q
- 已知局限: 保留 RQData ALL 全版本 PIT；quarter 字符串按现有 all/ttm 矩阵语义解析为季度起始日。quarter-end 语义的 *_pit_* / is_q_* 矩阵不走本契约。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_fin_is_q_np_parent|ricequant_cn_eq_stock_fin_is_q_np_parent]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_q_np_parent
- [[matrix/ricequant_cn_eq_stock_fin_is_ttm_np_parent_company_owners|ricequant_cn_eq_stock_fin_is_ttm_np_parent_company_owners]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_ttm_np_parent_company_owners
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_total_equity|ricequant_cn_eq_stock_fin_bs_all_total_equity]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_total_equity
- [[matrix/ricequant_cn_eq_stock_fin_bs_pit_undistributed_profit|ricequant_cn_eq_stock_fin_bs_pit_undistributed_profit]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_pit_undistributed_profit
- [[matrix/ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm|ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm
- [[matrix/ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi|ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi
- [[matrix/ricequant_cn_eq_stock_fin_is_ttm_operating_revenue|ricequant_cn_eq_stock_fin_is_ttm_operating_revenue]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_ttm_operating_revenue
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_total_assets|ricequant_cn_eq_stock_fin_bs_all_total_assets]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_total_assets
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_total_liabilities|ricequant_cn_eq_stock_fin_bs_all_total_liabilities]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_total_liabilities
- [[matrix/ricequant_cn_eq_stock_fin_is_ttm_total_profit|ricequant_cn_eq_stock_fin_is_ttm_total_profit]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_ttm_total_profit
