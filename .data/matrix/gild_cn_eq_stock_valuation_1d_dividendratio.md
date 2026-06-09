# gild_cn_eq_stock_valuation_1d_dividendratio

> 上游: [[raw/gild/cn_eq_stock_valuation_1d/README|cn_eq_stock_valuation_1d]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_valuation_1d — dividendratio
- matrix 类型: raw_direct
- 数据变形描述: OTV dual-index pivot tradingday x secucode -> dividendratio
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v2 (更新原因: refresh stale valuation matrix for TEAM fund T factor)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_valuation_1d/README|cn_eq_stock_valuation_1d]]
- raw 字段: secucode, tradingday, dividendratio
- 提取片段: read all yearly partitions <= 2026; pivot field=dividendratio

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-12-01 - 2026-06-03
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 聚源原始单位为元; 2027 future placeholder partition excluded; 双 index (ann_date,biz_date), 行情类 ann==biz

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_stock_valuation_1d_totalmv|gild_cn_eq_stock_valuation_1d_totalmv]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_valuation_1d_totalmv
- [[matrix/gild_cn_eq_stock_valuation_1d_pb|gild_cn_eq_stock_valuation_1d_pb]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_valuation_1d_pb
- [[matrix/gild_cn_eq_stock_valuation_1d_negotiablemv|gild_cn_eq_stock_valuation_1d_negotiablemv]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_valuation_1d_negotiablemv
- [[matrix/gild_cn_eq_stock_valuation_1d_pe|gild_cn_eq_stock_valuation_1d_pe]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_valuation_1d_pe
