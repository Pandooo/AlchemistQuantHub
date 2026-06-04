---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
---

# hk_eq_stock_fininfo — 港股财务报表集合

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

港股上市公司四张财务报表的本地缓存: 资产负债表 (bs/)、利润分配表 (is/)、现金流量表 (cf/) 为竖表, 财务指标 (fin_index/) 为横表。多准则/多币种/财年不固定。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `HK_BalanceSheet` / `HK_IncomeStatement` / `HK_CashFlowStatement` / `HK_FinancialIndex` (table_id=692) |
| 导出脚本 | gild_export.py (keys: hk_bs / hk_is / hk_cf / hk_fin_index) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港交所上市公司 |
| 时间 | 1996/1997 至今, 按 EndDate 年度分区 |
| 频率 | 财报期 (季/半年/年度) |

## 3. 数据组织形式

| 子目录 | 形式 | 说明 |
|---|---|---|
| bs/ is/ cf/ | OTIV (竖表) | 每行 = (公司, 报告期, 科目), 需 pivot 后使用 |
| fin_index/ | OTTV (横表) | 每行 = (公司, 报告期), 53 列预聚合指标, 开箱即用 |

## 4. 目录结构

```
hk_eq_stock_fininfo/
├── README.md
├── bs/           # 资产负债表 (竖表, 24 列)
├── is/           # 利润分配表 (竖表, 22 列)
├── cf/           # 现金流量表 (竖表, 24 列)
└── fin_index/    # 财务指标 (横表, 53 列)
```

## 5. 主键与唯一性

| 子层级 | 主键 |
|---|---|
| bs/cf/ | `(companycode, enddate, projectname, itemname, ifmerged, ifadjusted, periodmark)` |
| is/ | `(companycode, enddate, projectname, ifmerged, ifadjusted, periodmark)` |
| fin_index/ | `(companycode, enddate, periodmark, ifadjusted)` |

按 secucode 算会被 JOIN 膨胀 ~16x (1 公司对应多衍生品 secucode)。

## 6. 注意事项

1. 会计准则混杂 (国际/香港/中国/美国/澳门), 跨公司聚合时按 `accountingstandards` 拆分
2. 币种混杂 (200+ 枚举), 跨公司聚合前按 `currencyunit` 折算或仅取 1100 (港元)
3. 财年不固定 (非统一 12-31), 必须配合 `periodmark` + `fiscalyear` 判断
4. bs/is/cf SQL 硬过滤 `IfMerged=1 AND IfAdjusted=2`, 不含母公司报表
5. fin_index 无 `IfMerged` 字段, 仅展示主口径; `GrowthRate` 2008 年后停止维护
6. `infopubldate` 是 PIT 版本标识, 因子构建按此过滤避免未来信息

## 7. 数据量速览

| 子目录 | 2024 年行数 | 列数 |
|---|---|---|
| bs/ | 4,440,880 | 24 |
| is/ | 6,238,823 | 22 |
| cf/ | 5,034,131 | 24 |
| fin_index/ | 113,350 | 53 |

## 5. 字段定义

**官方共 51 列, 本地导出 53 列 (其中 2 列来自 JOIN HK_SecuMain).**

| 列名(官方)               | 列名(本地)              | 类型 (官方)      | 可空 | 中文名                          | 备注                       | 是否导出 |
|-------------------------|------------------------|-----------------|------|-------------------------------|---------------------------|---------|
| —                       | secucode               | varchar (JOIN)  | N    | 证券代码                       | HK_SecuMain.SecuCode      | ✅      |
| —                       | secuabbr               | varchar (JOIN)  | N    | 证券简称                       | HK_SecuMain.SecuAbbr      | ✅      |
| ID                      | id                     | number(19)      | N    | ID                            |                           | ✅      |
| CompanyCode             | companycode            | number(10)      | N    | 公司代码                       | [注1]                      | ✅      |
| InfoPublDate            | infopubldate           | date            | Y    | 最新信息发布日期               |                           | ✅      |
| InfoSource              | infosource             | varchar2(100)   | Y    | 信息来源                       |                           | ✅      |
| ReportTypeCode          | reporttypecode         | number(10)      | Y    | 报表类型代码                   | [注2]                      | ✅      |
| AbstrPublDate           | abstrpubldate          | date            | Y    | 摘要发布日期                   | **本地 object 类型 (含脏数据)** | ✅ |
| PerformancePublDate     | performancepubldate    | date            | Y    | 业绩公告发布日期               |                           | ✅      |
| PeriodicReportPublDate  | periodicreportpubldate | date            | Y    | 定期报告发布日期               |                           | ✅      |
| ChangePublDate          | changepubldate         | date            | Y    | 更正日期                       | **本地 object 类型**       | ✅      |
| IfAdjusted              | ifadjusted             | number(10)      | Y    | 调整标志                       | [注3] SQL 已过滤=2          | ✅      |
| EndDate                 | enddate                | date            | Y    | 截止日期                       |                           | ✅      |
| PeriodMark              | periodmark             | number(10)      | Y    | 日期标志                       | [注4] 注: 本表含 90-季度    | ✅      |
| FinancialYear           | financialyear          | date            | Y    | 财政年度                       | [注5] 报告期对应财年的年结日 | ✅      |
| Currency                | currency               | number(10)      | Y    | 货币单位                       | [注6] 1100-港币 (本表仅港币) | ✅      |
| OpinionType             | opiniontype            | number(10)      | Y    | 核数师意见类型                 | [注7]                      | ✅      |
| EPSBasic                | epsbasic               | number(18,8)    | Y    | 每股基本盈利(元)              | [注8] 公告值, 未列报则空    | ✅      |
| EPS                     | eps                    | number(18,8)    | Y    | 每股摊薄盈利(元)              | [注9]                      | ✅      |
| TotalAssets             | totalassets            | number(19,4)    | Y    | 总资产(元)                    |                           | ✅      |
| NoncurrentAssets        | noncurrentassets       | number(19,4)    | Y    | 非流动资产(元)                |                           | ✅      |
| CurrentAssets           | currentassets          | number(19,4)    | Y    | 流动资产(元)                  |                           | ✅      |
| CurrentLiability        | currentliability       | number(19,4)    | Y    | 流动负债(元)                  |                           | ✅      |
| NonurrentLiability      | nonurrentliability     | number(19,4)    | Y    | 非流动负债(元)                | **官方拼写 "Nonurrent" (无 c), 本地保留原样** | ✅ |
| TotalLiability          | totalliability         | number(19,4)    | Y    | 总负债(元)                    |                           | ✅      |
| MinorityInterests       | minorityinterests      | number(19,4)    | Y    | 少数股东权益(元)              |                           | ✅      |
| TotalShareholderEquity  | totalshareholderequity | number(19,4)    | Y    | 股东权益/资产净值(元)         |                           | ✅      |
| ShareCapital            | sharecapital           | number(19,4)    | Y    | 股本(元)                      |                           | ✅      |
| Reserves                | reserves               | number(19,4)    | Y    | 储备(元)                      |                           | ✅      |
| OperatingIncome         | operatingincome        | number(19,4)    | Y    | 营业额/银行经营收入(元)       |                           | ✅      |
| OperatingProfit         | operatingprofit        | number(19,4)    | Y    | 经营溢利(元)                  |                           | ✅      |
| FinancialExpense        | financialexpense       | number(19,4)    | Y    | 融资成本/财务费用(元)         |                           | ✅      |
| AffiliatedComapnyprofit | affiliatedcomapnyprofit| number(19,4)    | Y    | 应占联营公司溢利(元)          | **官方拼写 "Comapny" (typo), 本地保留** | ✅ |
| CooperateBusinessProfit | cooperatebusinessprofit| number(19,4)    | Y    | 应占共同控制实体之溢利(合营)(元) |                       | ✅      |
| EarningBeforeTax        | earningbeforetax       | number(19,4)    | Y    | 除税前溢利(元)                |                           | ✅      |
| TaxExpense              | taxexpense             | number(19,4)    | Y    | 税项(元)                      |                           | ✅      |
| EarningAfterTax         | earningaftertax        | number(19,4)    | Y    | 除税后溢利(元)                |                           | ✅      |
| MinorityProfit          | minorityprofit         | number(19,4)    | Y    | 少数股东损益(元)              |                           | ✅      |
| ProfitToShareholders    | profittoshareholders   | number(19,4)    | Y    | 股东应占溢利净额(扣税及少数权益后)(元) |                  | ✅      |
| GrowthRate              | growthrate             | number(18,8)    | Y    | 相对上期增减                   | [注10] **2008 年后停止维护**; **本地 object 类型** | ✅ |
| Dividend                | dividend               | number(19,4)    | Y    | 股息(元)                      |                           | ✅      |
| SpecialItemProfit       | specialitemprofit      | number(19,4)    | Y    | 非经常性项目收益(元)          |                           | ✅      |
| ProfitExSpecialItem     | profitexspecialitem    | number(19,4)    | Y    | 扣除非经常性项目后溢利(元)    |                           | ✅      |
| NetOperateCashFlow      | netoperatecashflow     | number(19,4)    | Y    | 经营业务现金流量净额(元)      |                           | ✅      |
| NetInvestCashFlow       | netinvestcashflow      | number(19,4)    | Y    | 投资活动现金流量净额(元)      |                           | ✅      |
| NetFinanceCashFlow      | netfinancecashflow     | number(19,4)    | Y    | 融资活动现金流量净额(元)      |                           | ✅      |
| NetCashFlow             | netcashflow            | number(19,4)    | Y    | 现金流量净额(元)              |                           | ✅      |
| CashEquivalentBeginPer  | cashequivalentbeginper | number(19,4)    | Y    | 期初现金及现金等价物(元)      |                           | ✅      |
| EffectOfFERChanges      | effectofferchanges     | number(19,4)    | Y    | 外币汇率转换影响(元)          |                           | ✅      |
| CashEquivalentEndPer    | cashequivalentendper   | number(19,4)    | Y    | 期末现金及现金等价物(元)      |                           | ✅      |
| InsertTime              | inserttime             | date            | Y    | 发布时间                       |                           | ✅      |
| XGRQ                    | xgrq                   | date            | N    | 修改日期                       |                           | ✅      |
| JSID                    | jsid                   | number(19)      | N    | JSID                          |                           | ✅      |

> ★ SQL 端硬过滤 `IfAdjusted=2`, 本地仅含未调整版本.
> ★ **本表无 `IfMerged`** (与 BS/IS/CF 竖表不同) — HK_FinancialIndex 仅展示主口径.
