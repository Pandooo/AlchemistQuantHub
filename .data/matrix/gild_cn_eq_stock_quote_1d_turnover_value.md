# gild_cn_eq_stock_quote_1d_turnover_value

> 上游: [[raw/gild/cn_eq_stock_quote_1d/README|cn_eq_stock_quote_1d]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_quote_1d (聚源数据 A 股日频行情)
- 数据变形描述: OTV: pivot(trading_day × secu_code) → turnover_value
- 初始化时间: 2026-05-26
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v3 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_quote_1d/README|cn_eq_stock_quote_1d]]
- raw 字段: trading_day, secu_code, turnover_value
- 提取片段: raw_df.pivot(index='trading_day', columns='secu_code', values='turnover_value')

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-12-19 - 2026-06-03
- 复权方式: 不复权 (成交金额, 单位: 元)
- 频率: 1d
- 已知局限: turnover_value = 日内成交金额 (元), 含集合竞价; 停牌/无交易日为 NaN

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- .data/matrix/gild_cn_eq_stock_quote_1d_low_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_low_price
- .data/matrix/gild_cn_eq_stock_quote_1d_adj_factor.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_adj_factor
- .data/matrix/gild_cn_eq_stock_quote_1d_open_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_open_price
- .data/matrix/gild_cn_eq_stock_quote_1d_turnover_volume.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_turnover_volume
- .data/matrix/gild_cn_eq_stock_quote_1d_prev_close.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_prev_close
- .data/matrix/gild_cn_eq_stock_quote_1d_turnover_deals.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_turnover_deals
- .data/matrix/gild_cn_eq_stock_quote_1d_close_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_close_price
- .data/matrix/gild_cn_eq_stock_quote_1d_high_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_high_price
