# gild_cn_fund_portfolio_ootv_long

> 上游: [[raw/gild/cn_fund_portfolio/README|cn_fund_portfolio]]

## 1. 来源信息
- matrix 来源: gild.cn_fund_portfolio — MF_KeyStockPortfolio
- matrix 类型: raw_state
- 数据变形描述: OOTV-long: all raw rows retained; index=MultiIndex(ann_date=infopubldate, biz_date=reportdate); columns keep the 13 local raw fields
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: full raw-state matrix for key fund holding consumer-side filtering)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_fund_portfolio/README|cn_fund_portfolio]]
- raw 字段: fundcode, fundabbr, infopubldate, reportdate, serialnumber, investtype, stockcode, stockabbr, stockexchange, sharesholding, changeofsharesholding, marketvalue, ratioinnv
- 提取片段: read all yearly partitions; normalize infopubldate/reportdate; set MultiIndex(ann_date,biz_date); no fund-type, topN, or stock filtering

## 3. 使用限制 + 数据局限
- 适用范围: A 股公募基金 x A 股股票季报前十大持仓披露
- 时间范围: 2001-12-31 - 2026-06-02
- 复权方式: 不复权
- 频率: quarterly/PIT
- 已知局限: 长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径; Q1/Q3 与 Q2/Q4 均为季报前十大重仓披露，不是半年报/年报全持仓; 基金类型、主动权益筛选、初始基金筛选、topN、聚合、季度均价乘法均在消费侧实现; 未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/gild_cn_fund_portfolio_detail_ootv_long|gild_cn_fund_portfolio_detail_ootv_long]]: Gild 半年报/年报全持仓明细长表
- [[matrix/wind_cn_fund_stock_portfolio_ootv_long|wind_cn_fund_stock_portfolio_ootv_long]]: Wind 公募基金股票持仓长表

### 4.2 同源其他可替代
- (待 agent 补充)
