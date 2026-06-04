# gild_cn_eq_stock_quote_1d_turnover_volume

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_quote_1d — turnover_volume
- 数据变形描述: OTV: pivot(trading_day × secu_code) → turnover_volume
- 初始化时间: 2026-05-19
- 更新时间: 2026-06-04
- 初始化用户: panyue
- 当前版本: v3 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: .data/raw/gild/cn_eq_stock_quote_1d/
- raw 字段: secu_code, secu_abbr, exchange, trading_day, prev_close, open_price, high_price, low_price, close_price, turnover_volume, turnover_value, turnover_deals, adj_factor
- 提取片段: pivot(index=<ann_date>, columns=<symbol>, values='turnover_volume')

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-12-19 - 2026-06-03
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 双 index (ann_date, biz_date) — 行情类 ann==biz

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- .data/matrix/gild_cn_eq_stock_quote_1d_low_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_low_price
- .data/matrix/gild_cn_eq_stock_quote_1d_adj_factor.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_adj_factor
- .data/matrix/gild_cn_eq_stock_quote_1d_open_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_open_price
- .data/matrix/gild_cn_eq_stock_quote_1d_close_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_close_price
- .data/matrix/gild_cn_eq_stock_quote_1d_high_price.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_high_price
