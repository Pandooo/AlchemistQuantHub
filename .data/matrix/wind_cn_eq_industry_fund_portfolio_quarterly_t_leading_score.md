# wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score

> 上游: [[raw/wind/cn_fund_stock_portfolio/README|cn_fund_stock_portfolio]]

## 1. 来源信息
- matrix 来源: wind.cn_fund_stock_portfolio + wind.cn_fund_basicinfo + wind stock valuation
- 数据变形描述: TEAM p21 strategy-derived leading-effect factor: stock_hot = holding fund count share - Wind market value share; IFL raw = W(t-1) dot delta_stock_hot(t); MA3 -> industry mean(delta_w * fund t_leading_score)
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: TEAM strict Wind fund T factor data repair)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_fund_stock_portfolio/README|cn_fund_stock_portfolio]]
- raw 字段: wind_code, s_info_stockwindcode, f_prt_enddate, ann_date, f_prt_stkvaluetonav, f_prt_stkvalue, f_prt_stkquantity
- 提取片段: active equity funds from Wind cn_fund_basicinfo option A: f_info_type=契约型开放式, is_indexfund!=1, f_info_isinitial=1, and stock type / flexible allocation / text contains 偏股; collapse duplicate share classes by initial-share flag; for each fund disclosure keep top 10 stocks by f_prt_stkvaluetonav; stock hotness uses holding fund count share minus all-market wind s_dq_mv share; fund score is MA3 of previous top-holding weights times current stock-hotness change; industry score is mean(delta_w * fund_score).

## 3. 使用限制 + 数据局限
- 适用范围: Wind A 方案公募主动权益基金 / 中信一级行业
- 时间范围: 2003-06-30 - 2026-03-31
- 复权方式: not applicable
- 频率: quarterly disclosure event OTV
- 已知局限: 这是 TEAM 策略派生矩阵, 不是基础 raw-state matrix; 基础事实源为 wind_cn_fund_stock_portfolio_ootv_long; 基金基本信息为 snapshot, active equity 样本无法历史回溯基金类型迁移; Wind 持仓表缺少 Gild serialnumber, 前十大重仓用本期持仓占净值比例排序取得; Wind 未提供 Gild maincode, 重复份额治理使用 f_info_isinitial=1; stock_hot 市值占比使用 Wind s_dq_mv, 是否等同原文流通市值需在 align 审查

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score|gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score]]: 不同源 (同 region/category/indicator): gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score

### 4.2 同源其他可替代
- (待 agent 补充)
