# gild_cn_fund_herding_top100_n_count

> 上游: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

## 1. 来源信息
- matrix 来源: gild.cn_fund_portfolio_detail → 持仓变动基金数 N(i,t)=B+S (top100)
- 数据变形描述: 聚合: 基金持仓跨期比较 → 股票级 B/S 统计 (top100), infopubldate PIT ffill
- 初始化时间: 2026-05-18
- 更新时间: 2026-05-18
- 初始化用户: panyue
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_fund_portfolio_detail/README|gild/cn_fund_portfolio_detail]]
- raw 字段: fundcode, reportdate, infopubldate, serialnumber, stockcode, sharesholding
- 提取片段: cross-period B/S → N, top_n=top100, ffill by infopubldate

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2002-08-30 - 2026-05-12
- 复权方式: 不复权
- 频率: 1d (半年频 ffill)
- 已知局限: 半年更新, 日频前填充; stockcode 6 位无后缀; [SUSPECT 2026-05-29] 该 matrix 疑似把半年度稀疏买卖统计按列长期前填, 新披露期无统计值的股票可能被旧值延续, 重构前不建议作为新研究首选

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- .data/matrix/gild_cn_fund_herding_top100_buy_ratio.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_fund_herding_top100_buy_ratio
