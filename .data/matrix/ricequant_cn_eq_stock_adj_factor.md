# ricequant_cn_eq_stock_adj_factor

> 上游: [[raw/ricequant/cn_cs_adj_factor/README|cn_cs_adj_factor]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_adj_factor - ex_cum_factor PIT event
- 数据变形描述: OTV PIT event pivot (ann=announcement_date, biz=ex_date/date)
- 初始化时间: 2026-06-02
- 更新时间: 2026-06-02
- 初始化用户: agent
- 当前版本: v6 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_adj_factor/README|cn_cs_adj_factor]]
- raw 字段: secu_code, announcement_date, date, ex_cum_factor
- 提取片段: raw[['announcement_date','date','secu_code','ex_cum_factor']] -> pivot(index=[announcement_date,date])

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1991-02-26 - 2026-06-02
- 复权方式: 不复权
- 频率: event
- 已知局限: 只保留公司行为事件日；日频消费需依赖专门的日历展开 matrix。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
