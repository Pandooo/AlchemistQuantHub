# gild_cn_eq_stock_holding_stat_legacy_reportdate_qfiiholdings

> 上游: [[raw/gild/cn_eq_stock_holding_stat/README|cn_eq_stock_holding_stat]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_holding_stat legacy report-date visibility - qfiiholdings
- matrix 类型: source_normalized
- 数据变形描述: OTV legacy visibility pivot: ann=enddate, biz=enddate, value=qfiiholdings
- 派生公式: legacy audit visibility: use supplier enddate as both ann_date and biz_date only for old sample reproduction; strict PIT matrix keeps supplier visible ann_date separately.
- 初始化时间: 2026-06-08
- 更新时间: 2026-06-08
- 初始化用户: agent
- 当前版本: v5 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_holding_stat/README|cn_eq_stock_holding_stat]]
- raw 字段: secu_code, exchange, enddate, qfiiholdings
- 提取片段: trade_code=secu_code.exchange; pivot(ann=enddate,biz=enddate)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场持股统计 legacy visibility
- 时间范围: 2004-03-31 - 2026-03-31
- 复权方式: not applicable
- 频率: quarterly/legacy
- 已知局限: 仅用于旧版抽样复现审计；严格 PIT 使用 gild_cn_eq_stock_holding_stat_qfiiholdings 等专用 builder 产物。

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
- [[matrix/gild_cn_eq_stock_holding_stat_qfiiholdtnumber|gild_cn_eq_stock_holding_stat_qfiiholdtnumber]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holding_stat_qfiiholdtnumber
