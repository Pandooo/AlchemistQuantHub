# gild_cn_eq_stock_quote_1d_prev_close

> 上游: [[raw/gild/cn_eq_stock_quote_1d/README|cn_eq_stock_quote_1d]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_quote_1d (聚源数据 A 股日频行情)
- 数据变形描述: OTV: pivot(trading_day × secu_code) → prev_close
- 初始化时间: 2026-05-26
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v3 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_quote_1d/README|cn_eq_stock_quote_1d]]
- raw 字段: trading_day, secu_code, prev_close
- 提取片段: raw_df.pivot(index='trading_day', columns='secu_code', values='prev_close')

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-12-19 - 2026-06-03
- 复权方式: 不复权 (交易所除权后基准价)
- 频率: 1d
- 已知局限: 前收盘为交易所除权后的基准价, 非真实前日收盘价; 除权除息日前收盘 ≠ 前一日 close

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- .data/matrix/ricequant_cn_eq_stock_quote_1d_prev_close.parquet: 不同源 (同 region/category/indicator): ricequant_cn_eq_stock_quote_1d_prev_close

### 4.2 同源其他可替代
- .data/matrix/gild_cn_eq_stock_quote_1d_low_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_low_price
- .data/matrix/gild_cn_eq_stock_quote_1d_adj_factor.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_adj_factor
- .data/matrix/gild_cn_eq_stock_quote_1d_open_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_open_price
- .data/matrix/gild_cn_eq_stock_quote_1d_turnover_volume.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_turnover_volume
- .data/matrix/gild_cn_eq_stock_quote_1d_turnover_deals.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_turnover_deals
- .data/matrix/gild_cn_eq_stock_quote_1d_close_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_close_price
- .data/matrix/gild_cn_eq_stock_quote_1d_high_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_high_price
