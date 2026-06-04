# gild_cn_eq_industry_fund_portfolio_quarterly_n_count

> 上游: [[raw/gild/cn_fund_portfolio/README|cn_fund_portfolio]]

## 1. 来源信息
- matrix 来源: gild.cn_fund_portfolio + gild.cn_fund_basicinfo + gild stock industry ZX1
- 数据变形描述: active equity fund key holdings -> quarter-over-quarter ratioinnv delta filtered by abs(delta)>=0.05 -> industry n_count
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: TEAM industry rotation fund flow data repair)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_fund_portfolio/README|cn_fund_portfolio]]
- raw 字段: fundcode, stockcode, reportdate, infopubldate, serialnumber, investtype, ratioinnv, sharesholding, changeofsharesholding
- 提取片段: active equity funds from cn_fund_basicinfo: investmenttype=16, fundnature=1, non-FOF, non-pension, and style in stock / flexible allocation / partial-stock hybrid; duplicate share classes collapse to maincode with one representative disclosure per period; MF_KeyStockPortfolio rows keep serialnumber <= 10 and investtype in (1,2); compare current/previous top holdings by fund-stock; new entries use previous weight 0, exits use current weight 0; map stocks to ZX1 industry by infopubldate.

## 3. 使用限制 + 数据局限
- 适用范围: 中信一级行业指数 CI005001-CI005030
- 时间范围: 2002-12-31 - 2026-03-31
- 复权方式: not applicable
- 频率: quarterly disclosure event OTV
- 已知局限: 基金基本信息为 snapshot, active equity 样本无法历史回溯基金类型迁移; 季报仅前十大重仓股, 退出前十大按本期权重 0 处理; 基金池按用户确认的股票型、灵活配置型、偏股混合型映射到 Gild invest_style_name; 发起式基金未默认剔除; 该产物只统计调仓方向, 未包含报告 p21 的基金 T(跨期领先效应)因子分数

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score|gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score
- [[matrix/gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio|gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio
