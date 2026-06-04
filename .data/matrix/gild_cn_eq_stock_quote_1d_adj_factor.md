# gild_cn_eq_stock_quote_1d_adj_factor

> 上游: [[raw/gild/cn_eq_stock_quote_1d/README|cn_eq_stock_quote_1d]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_quote_1d - adj_factor
- 数据变形描述: OTV dual index (ann==biz=trading_day); full-history rebuild because recent vendor partitions can omit adj_factor
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v5 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_quote_1d/README|cn_eq_stock_quote_1d]]
- raw 字段: secu_code, trading_day, adj_factor
- 提取片段: raw[['trading_day','secu_code','adj_factor']].dropna(subset=['adj_factor']) -> pivot(ann=biz=trading_day)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 (沪深，不含北交所)
- 时间范围: 1990-12-19 - 2026-03-13
- 复权方式: adj_factor 为比例复权因子字段本身
- 频率: 1d
- 已知局限: adj_factor 由离线 merge 注入；供应商最新分区可能缺该字段，矩阵只覆盖 raw 中存在有效 adj_factor 的日期。; 不含北交所和 B 股。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/ricequant_cn_eq_stock_quote_1d_adj_factor|ricequant_cn_eq_stock_quote_1d_adj_factor]]: 不同源 (同 region/category/indicator): ricequant_cn_eq_stock_quote_1d_adj_factor

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_stock_quote_1d_low_price|gild_cn_eq_stock_quote_1d_low_price]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_low_price
- [[matrix/gild_cn_eq_stock_quote_1d_open_price|gild_cn_eq_stock_quote_1d_open_price]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_open_price
- [[matrix/gild_cn_eq_stock_quote_1d_turnover_volume|gild_cn_eq_stock_quote_1d_turnover_volume]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_turnover_volume
- [[matrix/gild_cn_eq_stock_quote_1d_prev_close|gild_cn_eq_stock_quote_1d_prev_close]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_prev_close
- [[matrix/gild_cn_eq_stock_quote_1d_turnover_deals|gild_cn_eq_stock_quote_1d_turnover_deals]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_turnover_deals
- [[matrix/gild_cn_eq_stock_quote_1d_close_price|gild_cn_eq_stock_quote_1d_close_price]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_close_price
- [[matrix/gild_cn_eq_stock_quote_1d_turnover_value|gild_cn_eq_stock_quote_1d_turnover_value]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_turnover_value
- [[matrix/gild_cn_eq_stock_quote_1d_high_price|gild_cn_eq_stock_quote_1d_high_price]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_quote_1d_high_price
