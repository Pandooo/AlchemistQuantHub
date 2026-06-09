---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secu_code
---

# bs/pit — 资产负债表 (PIT 多版本)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]] · [[raw/gild/cn_eq_stock_fininfo/bs/README|↑ bs]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

聚源 PIT 量化版资产负债表, 时点余额类, 含科创板。同一 (secu_code, enddate) 可有多个 infopubldate 版本 (预报/初次/修正)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 源表 | PIT_BalanceSheet |
| 导出 key | `bs` |
| LB JOIN | BulletinType(1311), IfMerged(1189), IfAdjusted(1188), IfComplete(1444), AccountingStandards(1455), InfoSourceCode(2181), EnterpriseType(1414) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 (含科创板, 不含北交所) |
| 时间 | 1990-2026 |
| 频率 | 季报级 |
| 口径 | PIT 原始 (时点余额) |

## 3. 数据组织形式

OTV `(secu_code, enddate, infopubldate)` — PIT 多版本, 按年分区。

## 4. 主键与唯一性

业务主键: `(secu_code, enddate, infopubldate)`
口径过滤: `IfMerged=1, IfAdjusted=2`

## 5. 注意事项

1. BS 是余额类, 无 Q/TTM 衍生。
2. PIT 表已内含科创板 (2026-05-18 重构)。
3. 金融机构 (enterprisetype≠99) 科目体系不同。
4. LB 派生列: bulletin_type_name, if_merged_name, enterprise_type_name, info_source_code_name。
5. 口径: IfMerged=1 + IfAdjusted=2。
6. 必须按 infopubldate ≤ signal_date 防前视。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 223 |
| 单年行数 (2025) | 21,373 |
| 年文件数 | 37 |

## 7. 字段表

### 元数据列 (23 列)

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 (83=SH, 90=SZ) |
| id | int64 | 聚源行ID |
| companycode | int64 | 公司代码 |
| infopubldate | timestamp[us] | 信息发布日期 (PIT锚点) |
| actpubltime | timestamp[us] | 实际发布时间 |
| bulletindate | timestamp[us] | 公告日期 |
| bulletintype | int64 | 公告类型 (10预报/20定期/60新准则/70临时) |
| infosourcecode | int64 | 信息来源代码 (LB=2181) |
| enddate | timestamp[us] | 报告期截止日 |
| ifmerged | int64 | 是否合并 (1=合并, 2=母公司) |
| ifadjusted | int64 | 是否调整 (2=未调整) |
| ifcomplete | int64 | 是否完整 (LB=1444) |
| enterprisetype | int64 | 企业类型 (99一般/13银行/31券商/33保险/35信托) |
| inserttime | timestamp[us] | 聚源写入时间 |
| updatetime | timestamp[us] | 聚源更新时间 |
| jsid | int64 | JSID (聚源内部序列) |
| bulletin_type_name | large_string | 公告类型名 (LB=1311派生) |
| if_merged_name | large_string | 合并名 (LB=1189派生) |
| if_adjusted_name | large_string | 调整状态名 (LB=1188派生) |
| if_complete_name | large_string | 完整标志名 (LB=1444派生) |
| enterprise_type_name | large_string | 企业类型名 (LB=1414派生) |
| info_source_code_name | large_string | 信息来源名 (LB=2181派生) |

### 业务列 (200 列)

| 列名 | 类型 | 说明 |
|---|---|---|
| cashequivalents | double | 现金及存放中央银行款项 |
| cash | double | 库存现金 |
| clientdeposit | double | 客户存款 |
| depositincentralbank | double | 存放中央银行款项 |
| settlementprovi | double | 结算备付金 |
| clientprovi | double | 客户备付金 |
| lendcapital | double | 拆出资金 |
| financing | double | 融出资金 |
| depositininterbank | double | 存放同业款项 |
| depositinassociate | null | 存出资本保证金 |
| rmetal | double | 贵金属 |
| tradingassets | double | 交易性金融资产 |
| derivativeassets | double | 衍生金融资产 |
| refundabledeposit | double | 存出保证金 |
| billaccreceivable | double | 应收票据及应收账款 |
| billreceivable | double | 应收票据 |
| accountreceivable | double | 应收账款 |
| receivablesfin | double | 应收款项融资 |
| advancepayment | double | 预付款项 |
| insurancereceivables | double | 应收保费 |
| receivablesubrogationfee | null | 应收代位追偿款 |
| reinsurancereceivables | double | 应收分保账款 |
| resreirececontracts | double | 应收分保合同准备金 |
| receivableunearnedr | null | 应收分保未到期责任准备金 |
| receivableclaimsr | null | 应收分保未决赔款准备金 |
| receivablelifer | null | 应收分保寿险责任准备金 |
| receivablelthealthr | null | 应收分保长期健康险责任准备金 |
| otherreceivableed | double | 其他应收款(合计)（元） |
| otherreceivable | double | 其他应收款 |
| dividendreceivable | double | 应收股利 |
| interestreceivable | double | 应收利息 |
| finleasereceivable | double | 应收融资租赁款 |
| receivables | double | 应收款项 |
| cashdepositreceive | double | 存出保证金(应收) |
| pledgdepositreceive | double | 应收质押保证金 |
| settlementreceive | double | 应收结算款 |
| riskoflossreceive | double | 应收赔款 |
| feecommissionreceive | double | 应收手续费及佣金 |
| boughtsellbackassets | double | 买入返售金融资产 |
| inventories | double | 存货 |
| bearerbiologicalassets | null | 消耗性生物资产 |
| contractualassets | double | 合同资产 |
| agencybusassets | null | 代理业务资产 |
| holdandfsassets | double | 划分为持有待售的资产 |
| deferredexpense | null | 待摊费用 |
| insurerimpawnloan | null | 保户质押贷款 |
| noncurrentassetin1year | double | 一年内到期的非流动资产 |
| othercurrentassets | double | 其他流动资产 |
| caexceptionalitems | double | 流动资产特殊项目 |
| caadjustmentitems | double | 流动资产调整项目 |
| totalcurrentassets | double | 流动资产合计 |
| loanandadvance | double | 发放委托贷款及垫款 |
| loanandaccountreceivables | null | 贷款及应收款 |
| fixeddeposit | double | 定期存款 |
| debtinvestment | double | 债权投资(元) |
| othdebtinvestment | double | 其他债权投资(元) |
| othequityinstrument | double | 其他权益工具投资(元) |
| finassetsatfvaltoci | double | 以公允价值计量且其变动计入其他综合收益的金融资产 |
| holdtomaturityinvestments | null | 持有至到期投资 |
| holdforsaleassets | null | 可供出售金融资产 |
| othnoncurfinassets | double | 其他非流动金融资产(元) |
| subloan | null | 次级贷款 |
| longtermreceivableaccount | double | 长期应收款 |
| longtermequityinvest | double | 长期股权投资 |
| refundablecapitaldeposit | double | 存出资本保证金 |
| investmentproperty | double | 投资性房地产 |
| totalfixedasset | double | 固定资产(合计)(元) |
| fixedassets | double | 固定资产 |
| fixedassetsliquidation | double | 固定资产清理 |
| tconstruinprocess | double | 在建工程(合计)(元) |
| construinprocess | double | 在建工程 |
| constructionmaterials | double | 工程物资 |
| biologicalassets | double | 生产性生物资产 |
| pubwbiologicalassets | double | 公益性生物资产 |
| oilgasassets | double | 油气资产 |
| usufructassets | double | 使用权资产 |
| intangibleassets | double | 无形资产 |
| seatcosts | null | 其中:交易席位费 |
| developmentexpenditure | double | 开发支出 |
| goodwill | double | 商誉 |
| longdeferredexpense | double | 长期待摊费用 |
| independenceaccountassets | null | 独立账户资产 |
| deferredtaxassets | double | 递延所得税资产 |
| debtassets | null | 债权投资 |
| futurememberinvestment | null | 存出会员保证金 |
| othernoncurrentassets | double | 其他非流动资产 |
| ncaexceptionalitems | double | 非流动资产特殊项目 |
| ncaadjustmentitems | double | 非流动资产调整项目 |
| totalnoncurrentassets | double | 非流动资产合计 |
| financialinvestment | double | 其他金融投资 |
| otherassets | double | 其他资产 |
| aexceptionalitems | double | 资产特殊项目 |
| aadjustmentitems | double | 资产调整项目 |
| totalassets | double | 资产总计 |
| shorttermloan | double | 短期借款 |
| impawnedloan | null | 其中:质押借款 |
| shorttermbondpay | double | 应付短期融资款 |
| stbondspayable | double | 应付短期债券 |
| borrowingfromcentralbank | double | 向中央银行借款 |
| borrowingcapital | double | 拆入资金 |
| tradingliability | double | 交易性金融负债 |
| derivativeliability | double | 衍生金融负债 |
| notaccountspayable | double | 应付票据及应付账款 |
| notespayable | double | 应付票据 |
| accountspayable | double | 应付账款 |
| advancereceipts | double | 预收款项 |
| advanceinsurance | double | 预收保费 |
| contractliability | double | 合同负债 |
| soldbuybacksecuproceeds | double | 卖出回购金融资产款 |
| absinterdeposits | double | 吸收存款及同业存放 |
| deposit | double | 吸收存款 |
| depositofinterbank | double | 同业及其他金融机构存放款项 |
| debitofassociate | null | 应付分保账款 |
| proxysecuproceeds | double | 代理买卖证券款 |
| subissuesecuproceeds | double | 代理承销证券款 |
| salariespayable | double | 应付职工薪酬 |
| taxspayable | double | 应交税费 |
| otherpayableed | double | 其他应付款(合计)(元) |
| otherpayable | double | 其他应付款 |
| dividendpayable | double | 应付股利 |
| interestpayable | double | 应付利息 |
| payables | double | 应付款项 |
| commissionpayable | double | 应付手续费及佣金 |
| cashdepositpay | double | 存入保证金(应付) |
| pledgdepositpay | double | 应付质押保证金 |
| futureprotectfundpay | double | 代理买卖证券款 |
| reinsurancepayables | double | 应付分保账款 |
| agencybusliability | null | 代理业务负债 |
| holdandfsli | double | 划分为持有待售的负债 |
| compensationpayable | null | 应付赔付款 |
| policydividendpayable | null | 应付保单红利 |
| insurerdepositinvestment | null | 保户储金及投资款 |
| inscontractreserve | double | 保险合同准备金 |
| depositsreceived | null | 存入保证金 |
| accruedexpense | null | 预提费用 |
| deferredproceeds | null | 递延收益 |
| guarantcompensatersrv | null | 保险合同准备金 |
| guaranteereserve | double | 担保赔偿准备金 |
| futureriskreserve | double | 期货风险准备金 |
| noncurrentliabilityin1year | double | 一年内到期的非流动负债 |
| othercurrentliability | double | 其他流动负债 |
| clexceptionalitems | double | 流动负债特殊项目 |
| cladjustmentitems | double | 流动负债调整项目 |
| totalcurrentliability | double | 流动负债合计 |
| ltinscontractreserve | double | 长期保险合同准备金 |
| unearnedpremiumreserve | null | 提取未到期责任准备金 |
| outstandingclaimreserve | null | 未决赔款准备金 |
| lifeinsurancereserve | null | 寿险责任准备金 |
| lthealthinsurancelr | null | 长期健康险责任准备金 |
| longtermloan | double | 长期借款 |
| bondspayable | double | 应付债券 |
| lpreferstock | double | 优先股(负债) |
| lperpetualdebt | double | 永续债(负债) |
| leaseliabilities | double | 租赁负债 |
| ltaccountpayabletotal | double | 长期应付款(合计)(元) |
| longtermaccountpayable | double | 长期应付款 |
| specificaccountpayable | double | 专项应付款 |
| finleasespayable | null | 长期应付融资租赁款 |
| longsalariespay | double | 长期应付职工薪酬 |
| estimateliability | double | 预计负债 |
| longdeferincome | double | 长期递延收益 |
| independenceliability | double | 独立账户负债 |
| deferredtaxliability | double | 递延所得税负债 |
| othernoncurrentliability | double | 其他非流动负债 |
| nclexceptionalitems | double | 非流动负债特殊项目 |
| ncladjustmentitems | double | 非流动负债调整项目 |
| totalnoncurrentliability | double | 非流动负债合计 |
| otherliability | double | 其他负债 |
| lexceptionalitems | double | 负债特殊项目 |
| ladjustmentitems | double | 负债调整项目 |
| totalliability | double | 负债合计 |
| paidincapital | double | 实收资本(股本) |
| otherequityinstruments | double | 其他权益工具 |
| epreferstock | double | 其他权益工具:优先股 |
| eperpetualdebt | double | 其他权益工具:永续债 |
| capitalreservefund | double | 资本公积金 |
| treasurystock | double | 库存股 |
| othercompositeincome | double | 其他综合收益 |
| specificreserves | double | 专项储备 |
| surplusreservefund | double | 盈余公积金 |
| ordinaryriskreservefund | double | 一般风险准备 |
| traderiskrsrvfd | double | 一般风险准备 |
| otherreserves | null | 其他储备 |
| retainedprofit | double | 未分配利润 |
| foreigncurrencyreportconvdiff | null | 外币报表折算差额 |
| uncertainedinvestmentloss | null | 未确认投资损失 |
| seexceptionalitems | double | 归属母公司权益特殊项目 |
| seadjustmentitems | double | 归属母公司权益调整项目 |
| sewithoutmi | double | 股东权益合计(不含少数股东权益) |
| secparentcompanyowners | double | 归属于母公司所有者权益特殊调整 |
| minorityinterests | double | 少数股东权益 |
| tseexceptionalitems | null | 所有者权益特殊项目 |
| otheritemseffectingse | double | 影响所有者权益其他项目 |
| totalshareholderequity | double | 股东权益合计(含少数股东权益) |
| leexceptionalitems | null | 负债和权益特殊项目 |
| leadjustmentitems | double | 负债和权益调整项目 |
| totalliabilityandequity | double | 负债及股东权益总计 |
| specialfieldremark | large_string | 特殊字段备注 |
| datamark | int64 | 数据标记 |
| updatemark | int64 | 更新标记 |
