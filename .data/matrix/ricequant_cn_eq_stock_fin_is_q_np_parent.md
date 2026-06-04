# ricequant_cn_eq_stock_fin_is_q_np_parent

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_fin is/ALL — NP parent (dual index PIT)
- 数据变形描述: OTV dual index: ann=info_date(公告日), biz=enddate(报告期)
- 初始化时间: 2026-05-19
- 更新时间: 2026-05-19
- 初始化用户: panyue
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_fin/is/ALL/README|cn_cs_fin/is/ALL]]
- raw 字段: secu_code, quarter, info_date, net_profit_parent_company
- 提取片段: quarter→enddate + pivot(info_date × enddate × code)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2010-01-01 - present
- 复权方式: 不复权
- 频率: 1q
- 已知局限: 双 index: ann_date=公告日, biz_date=报告期, 消费用 get_matrix(T=) 自动 PIT; 值为累计 NP, 拆单季在 calc 内用 biz_date.month 判断

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_fin_is_q_np_single|ricequant_cn_eq_stock_fin_is_q_np_single]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_q_np_single
- [[matrix/ricequant_cn_eq_stock_fin_is_q_infopubldate_days|ricequant_cn_eq_stock_fin_is_q_infopubldate_days]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_q_infopubldate_days
