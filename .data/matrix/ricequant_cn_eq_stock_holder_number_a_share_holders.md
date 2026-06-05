# ricequant_cn_eq_stock_holder_number_a_share_holders

> 上游: [[raw/ricequant/cn_cs_holder_number/README|cn_cs_holder_number]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_holder_number - a_share_holders
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT holder-number field: ann=info_date, biz=end_date
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_holder_number/README|cn_cs_holder_number]]
- raw 字段: info_date, end_date, secu_code, a_share_holders
- 提取片段: raw[['info_date','end_date','secu_code','a_share_holders']].dropna(...) -> pivot(ann=info_date,biz=end_date)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场股东户数
- 时间范围: 2003-12-31 - 2026-06-01
- 复权方式: 不复权
- 频率: event/report_period
- 已知局限: info_date 为可见日期；end_date 为数据归属期，消费层按 ann_date 做 PIT 截断。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_holder_number_share_holders|ricequant_cn_eq_stock_holder_number_share_holders]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_holder_number_share_holders
