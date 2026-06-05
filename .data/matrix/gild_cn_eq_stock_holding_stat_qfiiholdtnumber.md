# gild_cn_eq_stock_holding_stat_qfiiholdtnumber

> 上游: [[raw/gild/cn_eq_stock_holding_stat/README|cn_eq_stock_holding_stat]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_holding_stat — qfiiholdtnumber
- matrix 类型: raw_direct
- 数据变形描述: OTV: pivot MultiIndex(ann_date,enddate) x secu_code -> supplier QFII statistic field
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v1 (更新原因: enable legacy_single_factors_daily QFII_MKTCAP replication)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_holding_stat/README|cn_eq_stock_holding_stat]]
- raw 字段: secu_code, ann_date, enddate, source_jsid, jsid, qfiiholdtnumber
- 提取片段: read all yearly partitions; sort by secu_code,enddate,ann_date,source_jsid,jsid; pivot field=qfiiholdtnumber

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1991-12-31 - 2026-03-31
- 复权方式: 不复权
- 频率: quarterly/PIT
- 已知局限: raw 来源为 LC_StockHoldingSt 主表-only，科创板 688/689 覆盖不完整; 字段为聚源供应商统计口径，不是逐持有人明细二次聚合; 不在 matrix 层乘价格；消费端决定使用数量、比例或金额口径

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_stock_holding_stat_qfiiholdprop|gild_cn_eq_stock_holding_stat_qfiiholdprop]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holding_stat_qfiiholdprop
- [[matrix/gild_cn_eq_stock_holding_stat_qfiiholdingsnum|gild_cn_eq_stock_holding_stat_qfiiholdingsnum]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holding_stat_qfiiholdingsnum
- [[matrix/gild_cn_eq_stock_holding_stat_qfiiholdingsa|gild_cn_eq_stock_holding_stat_qfiiholdingsa]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holding_stat_qfiiholdingsa
- [[matrix/gild_cn_eq_stock_holding_stat_qfiiholdingst|gild_cn_eq_stock_holding_stat_qfiiholdingst]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holding_stat_qfiiholdingst
- [[matrix/gild_cn_eq_stock_holding_stat_qfiiholdanum|gild_cn_eq_stock_holding_stat_qfiiholdanum]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holding_stat_qfiiholdanum
- [[matrix/gild_cn_eq_stock_holding_stat_qfiiholdings|gild_cn_eq_stock_holding_stat_qfiiholdings]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holding_stat_qfiiholdings
- [[matrix/gild_cn_eq_stock_holding_stat_qfiiholdpropa|gild_cn_eq_stock_holding_stat_qfiiholdpropa]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holding_stat_qfiiholdpropa
- [[matrix/gild_cn_eq_stock_holding_stat_qfiiholdpropt|gild_cn_eq_stock_holding_stat_qfiiholdpropt]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holding_stat_qfiiholdpropt
- [[matrix/gild_cn_eq_stock_holding_stat_legacy_reportdate_qfiiholdings|gild_cn_eq_stock_holding_stat_legacy_reportdate_qfiiholdings]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holding_stat_legacy_reportdate_qfiiholdings
