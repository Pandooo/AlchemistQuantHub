# gild_cn_eq_stock_holding_stat_legacy_reportdate_fundsholdings

> 上游: [[raw/gild/cn_eq_stock_holding_stat/README|cn_eq_stock_holding_stat]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_holding_stat — fundsholdings legacy reportdate visibility
- matrix 类型: source_normalized
- 数据变形描述: OTV source_normalized: retain supplier fundsholdings field; use enddate as legacy replication visibility date because historical source ann_date is database insertion/update time only
- 派生公式: legacy_ann_date = enddate; value = raw fundsholdings without aggregation beyond duplicate keep-last in OTV handler
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_holding_stat/README|cn_eq_stock_holding_stat]]
- raw 字段: secu_code, enddate, fundsholdings
- 提取片段: raw[['secu_code','enddate','fundsholdings']]; legacy_ann_date=enddate; pivot(ann=legacy_ann_date,biz=enddate,sym=secu_code,val=fundsholdings)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1991-12-31 - 2026-03-31
- 复权方式: 不复权
- 频率: quarterly/PIT-legacy
- 已知局限: 仅用于 legacy_single_factors_daily FUND_MKTCAP_CHG 旧样本复现；严格 PIT 机构持股统计应使用原 ann_date 口径。; 聚源历史 ann_date 为入库/更新时间，2015 旧样本无法按严格 ann_date 可见。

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
- [[matrix/gild_cn_eq_stock_holding_stat_qfiiholdtnumber|gild_cn_eq_stock_holding_stat_qfiiholdtnumber]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_holding_stat_qfiiholdtnumber
