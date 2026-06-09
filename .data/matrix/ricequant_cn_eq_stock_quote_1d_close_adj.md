# ricequant_cn_eq_stock_quote_1d_close_adj

## 1. 来源信息
- matrix 来源: derived adjusted price: ricequant_cn_eq_stock_quote_1d_close * ricequant_cn_eq_stock_quote_1d_adj_factor
- matrix 类型: source_normalized
- 数据变形描述: source_normalized adjusted price derived from parent price matrix and daily adjustment-factor matrix
- 派生公式: parent price matrix * quote_1d_adj_factor aligned by calendar
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v2 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: .data/matrix/ricequant_cn_eq_stock_quote_1d_close.parquet
- raw 字段: ricequant_cn_eq_stock_quote_1d_close, ricequant_cn_eq_stock_quote_1d_adj_factor
- 提取片段: parent price * adjustment factor aligned by calendar

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2000-01-04 - 2026-06-08
- 复权方式: 后复权/复权因子口径
- 频率: 1d
- 已知局限: source_normalized matrix; parent and adjustment-factor matrices must be rebuilt first.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_quote_1d_prev_close|ricequant_cn_eq_stock_quote_1d_prev_close]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_prev_close
- [[matrix/ricequant_cn_eq_stock_quote_1d_high_adj|ricequant_cn_eq_stock_quote_1d_high_adj]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_high_adj
- [[matrix/ricequant_cn_eq_stock_quote_1d_open_adj|ricequant_cn_eq_stock_quote_1d_open_adj]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_open_adj
- [[matrix/ricequant_cn_eq_stock_quote_1d_high|ricequant_cn_eq_stock_quote_1d_high]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_high
- [[matrix/ricequant_cn_eq_stock_quote_1d_open|ricequant_cn_eq_stock_quote_1d_open]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_open
- [[matrix/ricequant_cn_eq_stock_quote_1d_close|ricequant_cn_eq_stock_quote_1d_close]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_close
- [[matrix/ricequant_cn_eq_stock_quote_1d_adj_factor|ricequant_cn_eq_stock_quote_1d_adj_factor]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_adj_factor
- [[matrix/ricequant_cn_eq_stock_quote_1d_low_adj|ricequant_cn_eq_stock_quote_1d_low_adj]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_low_adj
- [[matrix/ricequant_cn_eq_stock_quote_1d_volume|ricequant_cn_eq_stock_quote_1d_volume]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_volume
- [[matrix/ricequant_cn_eq_stock_quote_1d_limit_down|ricequant_cn_eq_stock_quote_1d_limit_down]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_limit_down
- [[matrix/ricequant_cn_eq_stock_quote_1d_limit_up|ricequant_cn_eq_stock_quote_1d_limit_up]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_limit_up
- [[matrix/ricequant_cn_eq_stock_quote_1d_low|ricequant_cn_eq_stock_quote_1d_low]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_low
- [[matrix/ricequant_cn_eq_stock_quote_1d_suspended|ricequant_cn_eq_stock_quote_1d_suspended]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_suspended
- [[matrix/ricequant_cn_eq_stock_quote_1d_total_turnover|ricequant_cn_eq_stock_quote_1d_total_turnover]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_total_turnover
