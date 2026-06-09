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

# cf/pit — 现金流量表 (PIT 多版本)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]] · [[raw/gild/cn_eq_stock_fininfo/cf/README|↑ cf]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

聚源 PIT 量化版现金流量表, 含经营/投资/筹资三大活动 + 补充资料, 含科创板。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 源表 | PIT_CashFlowState |
| 导出 key | `cf` |
| LB JOIN | 同 BS |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 (含科创板, 不含北交所) |
| 时间 | 1997-2026 |
| 频率 | 季报级 |
| 口径 | PIT 原始 (累计+余额) |

## 3. 数据组织形式

OTV `(secu_code, enddate, infopubldate)` — PIT 多版本, 按年分区。

## 4. 主键与唯一性

业务主键: `(secu_code, enddate, infopubldate)`
口径过滤: `IfMerged=1, IfAdjusted=2`

## 5. 注意事项

1. CF 主表三大活动年初至今累计 + 补充资料仅半年报/年报。
2. PIT 表已内含科创板。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 177 |
| 单年行数 (2025) | 21,112 |
| 年文件数 | 30 |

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

### 业务列 (154 列)

| 列名 | 类型 | 说明 |
|---|---|---|
| goodssaleservicerendercash | double | 销售商品/提供劳务收到的现金 |
| netdepositincrease | double | 客户存款和同业存放款项净增加额 |
| netborrowingfromcentralbank | double | 向中央银行借款净增加额 |
| netborrowingfromfinanceco | double | 向其他金融机构拆入资金净增加额 |
| netdecloanandadvance | double | 收回贷款及垫款净减少额 |
| netdecreaseincbandib | double | 存放中央银行和同业款项净减少额 |
| netoriginalinsurancecash | double | 收到原保险合同保费取得的现金 |
| netreinsurancecash | double | 收到再保业务现金净额 |
| netinsurerdepositinvestment | double | 保户储金及投资款净增加额 |
| netincborfunds | double | 拆入资金净增加额 |
| netdecfundlending | double | 拆出资金净减少额 |
| netdecfinancialasset | double | 买入返售金融资产净减少额 |
| netdeccapresbusoper | double | 经营性应收款项净减少额 |
| netbuyback | double | 回购业务资金净增加额 |
| netcashrecinvts | double | 收到代理投资的现金净额 |
| netcashrecageuts | double | 代理交易证券收到的现金净额 |
| netdealtradingassets | double | 处置交易性金融资产净增加额 |
| netdecfinasstrapurp | double | 以交易为目的金融资产净减少额 |
| netincfinliatrapurp | double | 以交易为目的金融负债净增加额 |
| interestandcommissioncashin | double | 收取利息、手续费及佣金的现金 |
| taxlevyrefund | double | 收到的税费返还 |
| drawbackloanscanceled | double | 收回已核销贷款 |
| othercashinrelatedoperate | double | 收到其他与经营活动有关的现金 |
| specialitemsocif | double | 经营活动现金流入特殊项目 |
| adjustmentitemsocif | double | 经营活动现金流入调整项目 |
| subtotaloperatecashinflow | double | 经营活动现金流入小计 |
| goodsservicescashpaid | double | 购买商品/接受劳务支付的现金 |
| bflafvalonplchange | double | 处置以公允价值计量且变动计入当期损益的金融负债 |
| netdecborrowfromcb | double | 向中央银行借款净减少额 |
| netdecborfromfinanceco | double | 向其他金融机构拆出资金净减少额 |
| netloanandadvanceincrease | double | 发放贷款及垫款净增加额 |
| netdepositincbandib | double | 存放中央银行和同业款项净增加额 |
| originalcompensationpaid | double | 支付原保险合同赔付款项的现金 |
| policydividendcashpaid | double | 支付保单红利的现金 |
| netcashforreinsurance | double | 支付再保业务现金净额 |
| netdecinsurdpstinvest | null | 保户储金及投资款净减少额 |
| netdecborrowingcapital | double | 拆出资金净增加额(流出) |
| netlendcapital | double | (参与 拆出资金净增加额 计算) |
| netincfinancialasset | double | 以公允价值计量且其变动计入当期损益的金融工具净增加额 |
| netinccapresbusoper | double | 经营性应收款项净增加额 |
| netdecofbuyback | double | 回购业务资金净减少额 |
| netcashpaidinvts | double | 支付代理投资的现金净额 |
| netcashpayageuts | double | 代理交易证券支付的现金净额 |
| netdecdealtradeassets | double | 处置交易性金融资产净减少额 |
| netincfinasstrapurp | double | 以交易目的金融资产净增加额 |
| netdecfinliatrapurp | double | 以交易目的金融负债净减少额 |
| commissioncashpaid | double | 支付手续费的现金 |
| staffbehalfpaid | double | 支付给职工以及为职工支付的现金 |
| alltaxespaid | double | 支付的各项税费 |
| opeandadmexpforcash | double | 支付业务及管理费的现金 |
| otheroperatecashpaid | double | 支付其他与经营活动有关的现金 |
| specialitemsocof | double | 经营活动现金流出特殊项目 |
| adjustmentitemsocof | double | 经营活动现金流出调整项目 |
| subtotaloperatecashoutflow | double | 经营活动现金流出小计 |
| adjustmentitemsnocf | double | 经营活动净现金流调整项目 |
| netoperatecashflow | double | 经营活动产生的现金流量净额 |
| investwithdrawalcash | double | 收回投资收到的现金 |
| investproceeds | double | 取得投资收益收到的现金 |
| fixintanotherassetdispocash | double | 处置固定资产、无形资产和其他长期资产收回的现金净额 |
| netcashdealsubcompany | double | 处置子公司及其他营业单位收到的现金净额 |
| othercashfrominvestact | double | 收到其他与投资活动有关的现金 |
| specialitemsicif | double | 投资活动现金流入特殊项目 |
| adjustmentitemsicif | double | 投资活动现金流入调整项目 |
| subtotalinvestcashinflow | double | 投资活动现金流入小计 |
| fixintanotherassetacquicash | double | 购建固定资产、无形资产和其他长期资产支付的现金 |
| investcashpaid | double | 投资支付的现金 |
| netinccapresbusinv | double | 投资性应收款项净增加额 |
| impawnedloannetincrease | double | 质押贷款净增加额 |
| netcashfromsubcompany | double | 取得子公司及其他营业单位支付的现金净额 |
| othercashtoinvestact | double | 支付其他与投资活动有关的现金 |
| specialitemsicof | double | 投资活动现金流出特殊项目 |
| adjustmentitemsicof | double | 投资活动现金流出调整项目 |
| subtotalinvestcashoutflow | double | 投资活动现金流出小计 |
| adjustmentitemsnicf | double | 投资活动净现金流调整项目 |
| netinvestcashflow | double | 投资活动产生的现金流量净额 |
| cashfrominvest | double | 吸收投资收到的现金 |
| cashfromminosinvestsub | double | 其中:子公司吸收少数股东投资收到的现金 |
| cashfromborrowing | double | 取得借款收到的现金 |
| cashfrombondsissue | double | 发行债券收到的现金 |
| cashrecissothequins | double | 发行其他权益工具收到的现金 |
| netbuybackfin | double | 回购业务融资净额 |
| otherfinanceactcash | double | 收到其他与筹资活动有关的现金 |
| specialitemsfcif | double | 筹资活动现金流入特殊项目 |
| adjustmentitemsfcif | double | 筹资活动现金流入调整项目 |
| subtotalfinancecashinflow | double | 筹资活动现金流入小计 |
| borrowingrepayment | double | 偿还债务支付的现金 |
| dividendinterestpayment | double | 分配股利/利润/偿付利息支付的现金 |
| proceedsfromsubtominos | double | 支付给少数股东的现金 |
| netdecbuybackfin | double | 回购业务融资净减少额 |
| otherfinanceactpayment | double | 支付其他与筹资活动有关的现金 |
| specialitemsfcof | double | 筹资活动现金流出特殊项目 |
| adjustmentitemsfcof | double | 筹资活动现金流出调整项目 |
| subtotalfinancecashoutflow | double | 筹资活动现金流出小计 |
| adjustmentitemsnfcf | double | 筹资活动净现金流调整项目 |
| netfinancecashflow | double | 筹资活动产生的现金流量净额 |
| exchanratechangeeffect | double | 汇率变动对现金的影响 |
| otheritemseffectingce | null | 影响现金及等价物其他项目 |
| adjustmentitemsce | double | 现金及等价物调整项目 |
| cashequivalentincrease | double | 现金及现金等价物净增加额 |
| beginperiodcash | double | 期初现金及现金等价物余额 |
| otheritemseffectingcei | null | 影响现金等价物增加额其他项目 |
| adjustmentitemscei | double | 现金等价物增加额调整项目 |
| endperiodcashequivalent | double | 期末现金及现金等价物余额 |
| netprofit | double | 净利润 |
| assetsdepreciationreserves | double | 加:资产减值准备 |
| creditimpairmentl | double | 信用减值损失(补充) |
| fixedassetdepreciation | double | 固定资产折旧、油气资产折耗、生产性生物资产折旧 |
| usufructassetsda | double | 使用权资产折旧 |
| investpropertyda | double | 投资性房地产折旧摊销 |
| intangibleassetamortization | double | 无形资产摊销 |
| deferredexpenseamort | double | 长期待摊费用摊销 |
| deferredexpensedecreased | double | 待摊费用减少 |
| accruedexpenseadded | null | 预提费用增加 |
| fixintanotherassetdispoloss | double | 处置固定、无形资产和其他长期资产的损失 |
| fixedassetscraploss | double | 固定资产报废损失 |
| lossfromfairvaluechanges | double | 公允价值变动损失 |
| financialexpense | double | 财务费用 |
| interestincome | double | 利息收入 |
| interestexpense | double | 利息支出 |
| exchangeloss | double | 汇兑损益(补充) |
| investloss | double | 投资损失 |
| incresfunding | double | 筹资的资金净增加额 |
| incspereserves | double | 特种储备的增加额 |
| defproceedsamo | double | 递延收益摊销 |
| incestliability | double | 预计负债增加额 |
| deferedtaxassetdecrease | double | 递延所得税资产减少 |
| deferedtaxliabilityincrease | double | 递延所得税负债增加 |
| deferredtaxcredit | double | 递延所得税(补充) |
| inventorydecrease | double | 存货的减少 |
| sharepayment | double | 股份支付 |
| decreasetradeassets | double | 交易性金融资产减少 |
| decavailablesaleassets | null | 可供出售金融资产减少 |
| decreaseloan | double | 贷款减少 |
| operatereceivabledecrease | double | 经营性应收项目的减少 |
| operatepayableincrease | double | 经营性应付项目的增加 |
| others | double | 其他(废弃) |
| specialitemsnocf1 | double | 补充资料特殊项目 |
| adjustmentitemsnocf1 | double | 补充资料调整项目 |
| netoperatecashflownotes | double | 间接法-经营活动产生的现金流量净额 |
| contrastadjutmentnocf | double | 补充资料对照调整 |
| debttocaptical | double | 债务转为资本 |
| cbsexpiringwithin1y | double | 一年内到期的可转换公司债券 |
| fixedassetsfinanceleases | double | 融资租入固定资产 |
| cashatendofyear | double | 现金的期末余额 |
| cashatbeginningofyear | double | 减:现金的期初余额 |
| cashequivalentsatendofyear | double | 加:现金等价物的期末余额 |
| cashequivalentsatbeginning | double | 减:现金等价物的期初余额 |
| specialitemsc | double | 期末现金特殊项目 |
| adjustmentitemsc | double | 期末现金调整项目 |
| netincrincashandequivalents | double | 间接法-现金及现金等价物净增加额 |
| contrastadjutmentnc | double | 期末现金对照调整 |
| specialfieldremark | large_string | 特殊字段备注 |
| datamark | int64 | 数据标记 |
| updatemark | int64 | 更新标记 |
