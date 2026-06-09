# gild_cn_eq_stock_fininfo_is_q_infopubldate_days

> 上游: [[raw/gild/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_fininfo/is/q — infopubldate days anchor
- matrix 类型: raw_direct
- 数据变形描述: OTV: value=(infopubldate - 1970-01-01).days, ann=infopubldate, biz=enddate
- 初始化时间: 2026-06-08
- 更新时间: 2026-06-08
- 初始化用户: agent
- 当前版本: v5 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_fininfo/is/q/README|q]]
- raw 字段: secucode, infopubldate, enddate, infopubldate_days
- 提取片段: infopubldate_days=(infopubldate - Timestamp('1970-01-01')).dt.days; pivot(ann=infopubldate,biz=enddate,columns=secucode)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1991-06-30 - 2026-03-31
- 复权方式: 不复权
- 频率: 1q
- 已知局限: value 为公告日距 1970-01-01 的整数天数编码；用于 PIT 安全消费 anchor。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
