# cn_eq_stock_fininfo 字段索引

> 导航: [[raw/gild/README|← 聚源]]

> 汇总 cn_eq_stock_fininfo 下所有子表的字段信息。各子表完整字段表见对应子目录 README。

## [[raw/gild/cn_eq_stock_fininfo/bs/pit/README|bs/pit]]— 资产负债表 PIT

来源: PIT_BalanceSheet
主键: `(secu_code, enddate, infopubldate)`
列数: 223 (元数据 21 + 业务 202)

关键业务列:

| 列名 | 说明 |
|---|---|
| cashequivalents | 货币资金 |
| totalcurrentassets | 流动资产合计 |
| totalassets | 资产总计 |
| totalshareholderequity | 所有者权益合计 |

> 其余 198 业务列见 [[raw/gild/cn_eq_stock_fininfo/bs/pit/README|`bs/pit/README.md`]]

## [[raw/gild/cn_eq_stock_fininfo/is/pit/README|is/pit]]— 利润表 PIT

来源: PIT_IncomeState
主键: `(secu_code, enddate, infopubldate)`
列数: 120 (元数据 21 + 业务 99)

关键业务列:

| 列名 | 说明 |
|---|---|
| totaloperatingrevenue | 营业总收入 |
| operatingrevenue | 营业收入 |
| operatingcost | 营业成本 |
| operatingprofit | 营业利润 |
| totalprofit | 利润总额 |
| netprofit | 净利润 |
| npparentcompanyowners | 归母净利润 |
| basiceps | 基本每股收益 |

> 其余 91 业务列见 [[raw/gild/cn_eq_stock_fininfo/is/pit/README|`is/pit/README.md`]]

## [[raw/gild/cn_eq_stock_fininfo/is/q/README|is/q]]— 利润表单季度

来源: PIT_QIncomeState
主键: `(secu_code, enddate, infopubldate)`
列数: 114 (元数据 17 + 业务 97)

关键业务列:

| 列名 | 说明 |
|---|---|
| totaloperatingrevenue | 营业总收入 |
| operatingrevenue | 营业收入 |
| operatingcost | 营业成本 |
| operatingprofit | 营业利润 |
| totalprofit | 利润总额 |
| netprofit | 净利润 |
| npparentcompanyowners | 归母净利润 |
| basiceps | 基本每股收益 |

> 其余 89 业务列见 [[raw/gild/cn_eq_stock_fininfo/is/q/README|`is/q/README.md`]]

## [[raw/gild/cn_eq_stock_fininfo/is/ttm/README|is/ttm]]— 利润表 TTM

来源: PIT_IncomeStateTTM
主键: `(secu_code, enddate, infopubldate)`
列数: 112 (元数据 17 + 业务 95)

关键业务列:

| 列名 | 说明 |
|---|---|
| totaloperatingrevenue | 营业总收入 |
| operatingrevenue | 营业收入 |
| operatingcost | 营业成本 |
| operatingprofit | 营业利润 |
| totalprofit | 利润总额 |
| netprofit | 净利润 |
| npparentcompanyowners | 归母净利润 |

> 其余 88 业务列见 [[raw/gild/cn_eq_stock_fininfo/is/ttm/README|`is/ttm/README.md`]]

## [[raw/gild/cn_eq_stock_fininfo/cf/pit/README|cf/pit]]— 现金流量表 PIT

来源: PIT_CashFlowState
主键: `(secu_code, enddate, infopubldate)`
列数: 177 (元数据 21 + 业务 156)

关键业务列:

| 列名 | 说明 |
|---|---|
| goodssaleservicerendercash | 销售商品收到现金 |
| netoperatecashflow | 经营活动现金流净额 |
| netinvestcashflow | 投资活动现金流净额 |
| netfinancecashflow | 筹资活动现金流净额 |
| cashequivalentincrease | 现金等价物净增加额 |
| netprofit | 净利润 |

> 其余 150 业务列见 [[raw/gild/cn_eq_stock_fininfo/cf/pit/README|`cf/pit/README.md`]]

## [[raw/gild/cn_eq_stock_fininfo/cf/q/README|cf/q]]— 现金流量表单季度

来源: PIT_QCashFlowState
主键: `(secu_code, enddate, infopubldate)`
列数: 123 (元数据 17 + 业务 106)

关键业务列:

| 列名 | 说明 |
|---|---|
| goodssaleservicerendercash | 销售商品收到现金 |
| netoperatecashflow | 经营活动现金流净额 |
| netinvestcashflow | 投资活动现金流净额 |
| netfinancecashflow | 筹资活动现金流净额 |
| cashequivalentincrease | 现金等价物净增加额 |

> 其余 101 业务列见 [[raw/gild/cn_eq_stock_fininfo/cf/q/README|`cf/q/README.md`]]

## [[raw/gild/cn_eq_stock_fininfo/cf/ttm/README|cf/ttm]]— 现金流量表 TTM

来源: PIT_CashFlowStateTTM
主键: `(secu_code, enddate, infopubldate)`
列数: 123 (元数据 17 + 业务 106)

关键业务列:

| 列名 | 说明 |
|---|---|
| goodssaleservicerendercash | 销售商品收到现金 |
| netoperatecashflow | 经营活动现金流净额 |
| netinvestcashflow | 投资活动现金流净额 |
| netfinancecashflow | 筹资活动现金流净额 |
| cashequivalentincrease | 现金等价物净增加额 |

> 其余 101 业务列见 [[raw/gild/cn_eq_stock_fininfo/cf/ttm/README|`cf/ttm/README.md`]]

## [[raw/gild/cn_eq_stock_fininfo/derived/pit/README|derived/pit]]— 财务衍生 (FCFF/EBIT)

来源: LC_FSDerivedData
主键: `(secu_code, enddate, infopubldate)`
列数: 59 (元数据 14 + 业务 45)

关键业务列:

| 列名 | 说明 |
|---|---|
| nonrecurringprofitloss | 非经常性损益 |
| npdeductnonrecurringpl | 扣非净利润 |
| ebit | EBIT |
| ebitda | EBITDA |
| fcff | FCFF |
| fcfe | FCFE |

> 其余 39 业务列见 [[raw/gild/cn_eq_stock_fininfo/derived/pit/README|`derived/pit/README.md`]]

## [[raw/gild/cn_eq_stock_fininfo/derived/ttm/README|derived/ttm]]— TTM 全维度衍生

来源: FIN_TTMDerivative
主键: `(secu_code, enddate, mark)`
列数: 193 (元数据 10 + 业务 183)

关键业务列:

| 列名 | 说明 |
|---|---|
| totaloperatingrevenue | 营业总收入 |
| operatingrevenue | 营业收入 |
| operatingcost | 营业成本 |
| operatingprofit | 营业利润 |
| totalprofit | 利润总额 |
| netprofit | 净利润 |
| npparentcompanyowners | 归母净利润 |
| nonrecurringprofitloss | 非经常性损益 |
| ebit | EBIT |
| ebitda | EBITDA |
| netoperatecashflow | 经营活动现金流净额 |
| netinvestcashflow | 投资活动现金流净额 |
| netfinancecashflow | 筹资活动现金流净额 |
| cashequivalentincrease | 现金等价物净增加额 |

> 其余 169 业务列见 [[raw/gild/cn_eq_stock_fininfo/derived/ttm/README|`derived/ttm/README.md`]]

## [[raw/gild/cn_eq_stock_fininfo/notes_bs/README|notes_bs]]— 资产负债表附注

来源: LC_BalanceSheetPSCN
主键: `(secucode, enddate, itemcode, infopubldate)`
列数: 30 (元数据 13 + 业务 17)

| 列名 | 类型 | 说明 |
|---|---|---|
| secucode | string | 证券代码 |
| secumarket | int64 |  |
| id | double | 聚源行 ID |
| companycode | int64 | 公司代码 |
| infopubldate | timestamp[us] | 信息发布日期 (PIT) |
| enddate | timestamp[us] | 报告期截止日 |
| infosource | string | 信息来源 |
| infosourcecode | double | 信息来源代码 |
| ifmerged | double | 是否合并 (1=合并) |
| itemcategory | double |  |
| itemname | string |  |
| itemcode | double |  |
| currencycode | double |  |
| openingbalance | double |  |
| calculatingsumstart | double |  |
| currentincrease | double |  |
| increasebyma | double |  |
| increasebywriteback | double |  |
| increasebyotherway | double |  |
| currentdecrease | double |  |
| decreasebytraout | double |  |
| decreasebyamortization | double |  |
| decreasebyotherway | double |  |
| endingbalance | double |  |
| calculatingsumend | double |  |
| inserttime | timestamp[us] | 写入时间 |
| updatetime | timestamp[us] | 更新时间 |
| jsid | double | JSID |
| ifadjusted | double | 是否调整 (2=未调整) |
| __index_level_0__ | int64 |  |

## [[raw/gild/cn_eq_stock_fininfo/notes_is/README|notes_is]]— 利润表附注

来源: LC_IncomeStatementPSCN
主键: `(secucode, enddate, itemcode, infopubldate)`
列数: 22 (元数据 13 + 业务 9)

| 列名 | 类型 | 说明 |
|---|---|---|
| secucode | string | 证券代码 |
| secumarket | int64 |  |
| id | double | 聚源行 ID |
| companycode | int64 | 公司代码 |
| infopubldate | timestamp[us] | 信息发布日期 (PIT) |
| enddate | timestamp[us] | 报告期截止日 |
| ifmerged | double | 是否合并 (1=合并) |
| datetype | double |  |
| infosource | string | 信息来源 |
| infosourcecode | double | 信息来源代码 |
| itemcategory | double |  |
| itemcode | int64 |  |
| itemname | string |  |
| currencycode | double |  |
| lastsum | double |  |
| thisperiodaccount | double |  |
| inserttime | timestamp[us] | 写入时间 |
| updatetime | timestamp[us] | 更新时间 |
| jsid | double | JSID |
| amountforrelations | double |  |
| ifadjusted | double | 是否调整 (2=未调整) |
| __index_level_0__ | int64 |  |

## [[raw/gild/cn_eq_stock_fininfo/notes_fixed_assets/README|notes_fixed_assets]]— 固定资产折旧明细

来源: LC_FixedAssetsDepreciation
主键: `(secu_code, enddate, infopubldate)`
列数: 33 (元数据 9 + 业务 24)

关键业务列:

| 列名 | 说明 |
|---|---|

> 其余 24 业务列见 [[raw/gild/cn_eq_stock_fininfo/notes_fixed_assets/README|`notes_fixed_assets/README.md`]]

## [[raw/gild/cn_eq_stock_fininfo/notes_intangible_assets/README|notes_intangible_assets]]— 无形资产描述

来源: LC_IntangibleAsset
主键: `(secu_code, enddate, infopubldate)`
列数: 14 (元数据 7 + 业务 7)

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 |
| id | int64 | 聚源行 ID |
| companycode | int64 | 公司代码 |
| infopubldate | timestamp[us] | 信息发布日期 (PIT) |
| infosource | large_string | 信息来源 |
| sn | int64 |  |
| type | int64 |  |
| name | large_string |  |
| ownership | int64 |  |
| acquiringorusingways | int64 |  |
| statements | large_string |  |
| xgrq | timestamp[us] |  |
| jsid | int64 | JSID |

## [[raw/gild/cn_eq_stock_fininfo/notes_intangible_assets_new/README|notes_intangible_assets_new]]— 无形资产明细新版

来源: LC_IntangibleAssetNew
主键: `(secu_code, enddate, infopubldate)`
列数: 28 (元数据 9 + 业务 19)

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 |
| id | int64 | 聚源行 ID |
| companycode | int64 | 公司代码 |
| enddate | timestamp[us] | 报告期截止日 |
| infosource | large_string | 信息来源 |
| mark | int64 | TTM 标记 |
| itemname | large_string |  |
| itemcode | int64 |  |
| initialvalue | double |  |
| openingbalance | double |  |
| calculatingsumstart | null |  |
| currentincrease | double |  |
| increasebyma | null |  |
| increasebywriteback | null |  |
| increasebyotherway | null |  |
| currentdecrease | double |  |
| decreasebytransferredout | null |  |
| decreasebyamortization | null |  |
| decreasebyotherway | null |  |
| endingbalance | double |  |
| calculatingsumend | double |  |
| accumulatedamortization | double |  |
| residualamortizationterm | null |  |
| getway | null |  |
| remarks | null |  |
| updatetime | timestamp[us] | 更新时间 |
| jsid | int64 | JSID |

## [[raw/gild/cn_eq_stock_fininfo/notes_int_assets_detail/README|notes_int_assets_detail]]— 研发投入与产出

来源: LC_IntAssetsDetail
主键: `(secu_code, enddate, infopubldate)`
列数: 24 (元数据 12 + 业务 12)

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 |
| id | int64 | 聚源行 ID |
| innercode | int64 |  |
| companycode | int64 | 公司代码 |
| infopubldate | timestamp[us] | 信息发布日期 (PIT) |
| infosourcecode | int64 | 信息来源代码 |
| enddate | timestamp[us] | 报告期截止日 |
| ifmerged | int64 | 是否合并 (1=合并) |
| ifadjusted | int64 | 是否调整 (2=未调整) |
| expensedrdinput | double |  |
| capitalizedrdinput | double |  |
| totalrdinput | double |  |
| rdinputratio | double |  |
| capitalizedrdinputr | double |  |
| rdstaffnum | double |  |
| rdstaffnumratio | double |  |
| inserttime | timestamp[us] | 写入时间 |
| updatetime | timestamp[us] | 更新时间 |
| jsid | int64 | JSID |
| coretechnicalstaffnum | double |  |
| coretechnicalstaffr | double |  |
| coretechnologyoutput | double |  |
| coretechnologyoutputr | double |  |

## [[raw/gild/cn_eq_stock_fininfo/notes_financial_expense/README|notes_financial_expense]]— 财务费用附注

来源: LC_FinancialExpense
主键: `(secu_code, enddate, infopubldate)`
列数: 29 (元数据 9 + 业务 20)

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 |
| id | int64 | 聚源行 ID |
| companycode | int64 | 公司代码 |
| enddate | timestamp[us] | 报告期截止日 |
| infosource | large_string | 信息来源 |
| interestexpense | double |  |
| capitaloccupationexpense | double |  |
| interestexpenseofdiscount | null |  |
| interestexpensecapitalized | double |  |
| interestincome | double |  |
| capitaloccupationincome | null |  |
| interestsubsidyincome | double |  |
| exchangeloss | double |  |
| exchangelosscapitalized | double |  |
| exchangeincome | double |  |
| cashdiscount | double |  |
| otherfinancialincome | null |  |
| commission | double |  |
| securityexpense | double |  |
| otherfinancialexpense | double |  |
| total | double |  |
| ifadjusted | int64 | 是否调整 (2=未调整) |
| ifmerged | int64 | 是否合并 (1=合并) |
| changepubldate | null |  |
| xgrq | timestamp[us] |  |
| jsid | int64 | JSID |
| netinterestexpense | double |  |
| exchangeproloss | double |  |
