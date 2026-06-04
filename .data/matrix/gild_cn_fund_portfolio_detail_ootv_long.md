# gild_cn_fund_portfolio_detail_ootv_long

> 上游: [[raw/gild/cn_fund_portfolio_detail/README|cn_fund_portfolio_detail]]

## 1. 来源信息
- matrix 来源: gild.cn_fund_portfolio_detail — MF_StockPortfolioDetail
- matrix 类型: raw_state
- 数据变形描述: OOTV-long: all raw rows retained; index=MultiIndex(ann_date=infopubldate, biz_date=reportdate); columns keep the 13 local raw fields
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: full raw-state matrix for fund holding consumer-side filtering)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_fund_portfolio_detail/README|cn_fund_portfolio_detail]]
- raw 字段: fundcode, fundabbr, infopubldate, reportdate, serialnumber, investtype, stockcode, stockabbr, stockexchange, sharesholding, changeofsharesholding, marketvalue, ratioinnv
- 提取片段: read all yearly partitions; normalize infopubldate/reportdate; set MultiIndex(ann_date,biz_date); no fund-type or topN filtering

## 3. 使用限制 + 数据局限
- 适用范围: A 股公募基金 x A 股股票全量持仓明细
- 时间范围: 2001-12-31 - 2025-12-31
- 复权方式: 不复权
- 频率: half-year/PIT
- 已知局限: 长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径; Q2/Q4 为半年报/年报全持仓；Q1/Q3 前十大重仓需使用 cn_fund_portfolio; 未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gild_cn_fund_portfolio_quarterly_t_leading_score|gild_cn_fund_portfolio_quarterly_t_leading_score]]: 研究型聚合产物，已筛主动权益并计算 T score，不是 raw-state matrix
