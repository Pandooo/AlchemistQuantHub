# gild_cn_eq_stock_holdnum_ashnum

> 上游: [[raw/gild/cn_eq_stock_holdnum/README|cn_eq_stock_holdnum]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_holdnum — ashnum
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT holder-number field: ann=infopubldate, biz=enddate, value=ashnum
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_holdnum/README|cn_eq_stock_holdnum]]
- raw 字段: secucode, exchange, enddate, infopubldate, ashnum
- 提取片段: read all yearly partitions; derive wind_code=secucode+'.'+exchange; raw[['infopubldate','enddate','wind_code','ashnum']].dropna(...) -> pivot(ann=infopubldate,biz=enddate)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场股东户数
- 时间范围: 1992-01-13 - 2026-06-01
- 复权方式: 不复权
- 频率: event/report_period
- 已知局限: infopubldate 为 PIT 可见日；enddate 为统计截止日。; 本 matrix 仅作为旧版 HOLDER_NUMBER 源差异排查候选；默认消费仍优先 RiceQuant。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_stock_holdnum_shnum|gild_cn_eq_stock_holdnum_shnum]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holdnum_shnum
