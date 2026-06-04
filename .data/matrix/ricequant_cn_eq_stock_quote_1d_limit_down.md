# ricequant_cn_eq_stock_quote_1d_limit_down

> 上游: [[raw/ricequant/cn_cs_quote_1d/README|cn_cs_quote_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_quote_1d — raw field limit_down
- 数据变形描述: OTV: raw limit_down -> pivot(date x secu_code); no business-state derivation
- 初始化时间: 2026-06-03
- 更新时间: 2026-06-03
- 初始化用户: agent
- 当前版本: v2 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_quote_1d/README|cn_cs_quote_1d]]
- raw 字段: date, secu_code, limit_down
- 提取片段: raw[['date','secu_code','limit_down']] -> pivot(ann=biz=date, sym=secu_code, val='limit_down')

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2000-01-04 - 2026-06-02
- 复权方式: not adjusted
- 频率: 1d
- 已知局限: raw 字段直落 matrix；涨跌停/一字板/可交易性判断必须在 factor/strategy 消费端基于 close/open/high/low/limit_up/limit_down/volume 显式实现。; 停牌日可能无 cn_cs_quote_1d 行情记录；缺失不在 matrix 层前向填充。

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
- [[matrix/ricequant_cn_eq_stock_quote_1d_close_adj|ricequant_cn_eq_stock_quote_1d_close_adj]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_close_adj
- [[matrix/ricequant_cn_eq_stock_quote_1d_limit_up|ricequant_cn_eq_stock_quote_1d_limit_up]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_limit_up
- [[matrix/ricequant_cn_eq_stock_quote_1d_low|ricequant_cn_eq_stock_quote_1d_low]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_low
- [[matrix/ricequant_cn_eq_stock_quote_1d_suspended|ricequant_cn_eq_stock_quote_1d_suspended]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_suspended
- [[matrix/ricequant_cn_eq_stock_quote_1d_total_turnover|ricequant_cn_eq_stock_quote_1d_total_turnover]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_total_turnover
