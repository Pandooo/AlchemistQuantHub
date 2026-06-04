# ricequant_cn_eq_stock_quote_1d_adj_factor

> 上游: [[raw/ricequant/cn_cs_adj_factor/README|cn_cs_adj_factor]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_adj_factor - daily ffilled ex_cum_factor
- matrix 类型: raw_direct
- 数据变形描述: Event ex_cum_factor pivot -> quote calendar as-of fill
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_adj_factor/README|cn_cs_adj_factor]]
- raw 字段: secu_code, date, ex_cum_factor
- 提取片段: event pivot -> reindex quote trading calendar -> ffill -> fill missing with 1.0

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2000-01-04 - 2026-06-03
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 日历锚使用 ricequant_cn_eq_stock_quote_1d_close；future ex_dates after latest quote date are not expanded until quote data exists.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_quote_1d_close|ricequant_cn_eq_stock_quote_1d_close]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_close
