# gild_cn_eq_stock_quote_1d_turnover_deals

> 上游: [[raw/gild/cn_eq_stock_quote_1d/README|gild A 股日行情]] · 下游: [[matrix/CATALOG|Matrix CATALOG]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_quote_1d — turnover_deals
- 数据变形描述: OTV: pivot(trading_day x secu_code) -> turnover_deals
- 初始化时间: 2026-05-20
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v3 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: .data/raw/gild/cn_eq_stock_quote_1d/
- raw 字段: secu_code, trading_day, turnover_deals, exchange
- 提取片段: pivot(index=trading_day, columns=secu_code, values='turnover_deals')

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-12-19 - 2026-06-03
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 成交笔数早期可能为 0; 消费侧需处理除零; 行情类 ann_date=biz_date=trading_day

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- .data/matrix/gild_cn_eq_stock_quote_1d_low_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_low_price
- .data/matrix/gild_cn_eq_stock_quote_1d_adj_factor.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_adj_factor
- .data/matrix/gild_cn_eq_stock_quote_1d_open_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_open_price
- .data/matrix/gild_cn_eq_stock_quote_1d_turnover_volume.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_turnover_volume
- .data/matrix/gild_cn_eq_stock_quote_1d_close_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_close_price
- .data/matrix/gild_cn_eq_stock_quote_1d_high_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_high_price
