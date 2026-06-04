# gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score

> 上游: [[raw/gild/cn_fund_portfolio/README|cn_fund_portfolio]]

## 1. 来源信息
- matrix 来源: gild.cn_fund_portfolio + gild.cn_fund_basicinfo + gild stock valuation
- 数据变形描述: TEAM p21 leading-effect factor: stock_hot = holding fund count share - negotiable market value share; IFL raw = W(t-1) dot delta_stock_hot(t); MA3 -> industry mean(delta_w * fund t_leading_score)
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: TEAM industry rotation fund T factor data repair)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_fund_portfolio/README|cn_fund_portfolio]]
- raw 字段: fundcode, stockcode, reportdate, infopubldate, serialnumber, investtype, ratioinnv
- 提取片段: active equity funds from cn_fund_basicinfo: investmenttype=16, fundnature=1, non-FOF, non-pension, and style in stock / flexible allocation / partial-stock hybrid; duplicate share classes collapse to maincode with one representative disclosure per period; MF_KeyStockPortfolio rows keep serialnumber <= 10 and investtype in (1,2); stock hotness uses top-holding fund count share minus negotiablemv share; fund score is MA3 of previous holding weights times current stock-hotness change.

## 3. 使用限制 + 数据局限
- 适用范围: 公募主动权益基金 / 中信一级行业
- 时间范围: 2002-12-31 - 2026-03-31
- 复权方式: not applicable
- 频率: quarterly disclosure event OTV
- 已知局限: 基金基本信息为 snapshot, active equity 样本无法历史回溯基金类型迁移; 季报仅前十大重仓股, W(t-1) 仅覆盖前十大持仓权重; 基金池按用户确认的股票型、灵活配置型、偏股混合型映射到 Gild invest_style_name; 发起式基金未默认剔除; stock_hot 的流通市值占比使用 gild negotiablemv, 与报告 Wind 口径可能有供应商差异

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score|wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score]]: 不同源 (同 region/category/indicator): wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_industry_fund_portfolio_quarterly_n_count|gild_cn_eq_industry_fund_portfolio_quarterly_n_count]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_industry_fund_portfolio_quarterly_n_count
- [[matrix/gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio|gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio
