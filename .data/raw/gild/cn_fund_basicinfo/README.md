---
matrix_schema:
  symbol_col: secucode
  form: OV
  field_roles:
    symbol: secucode
---

# cn_fund_basicinfo — 公募基金基本信息

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

公募基金全量档案 (运作方式/类别/投资风格/业绩基准/管理人/托管人/申赎门槛/设立清算日期等), 一行一只基金 (含已清算), snapshot 无时间维度.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | MF_FundArchives (table_id=463) + SecuMain (table_id=27) |
| 导出脚本 | gild_export.py (key=fund_basic) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股公募基金 (SecuCategory=8, 含开放式/封闭式/ETF/LOF/已清算) |
| 时间 | snapshot, 无 trade_date; establishmentdate 2001-09 ~ 2026-05 |
| 频率 | snapshot (全量覆盖, 无增量) |

## 3. 数据组织形式

**OV (Object x Value)** — 每个基金一行, 81 列静态属性. 无时间维度, 代码+名称双轨 (如 type + type_name), 机构以代码+名称双轨呈现.

## 4. 主键与唯一性

业务主键: `(secucode)` — 31,693 行内唯一. 同时唯一: id, innercode, securitycode.

## 5. 注意事项

1. snapshot 无时间序列, 不能反推历史某日的投资风格/管理人, 需走业务变更表
2. 含 ~11.5% 已清算基金, 在用基金需 `enclearingdate.isna() & expiredate.isna()` 过滤
3. 分级基金 4 个字段已停止维护 (注18/19/21/22), 分级参数改走 MF_GradedFund
4. manager 字段 17% 缺失, 取基金经理史请走 MF_FundManagerHistory
5. 派生中文名 5 列 + 机构名 2 列 LEFT JOIN, 无匹配时为 NULL

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 31,693 |
| 列数 | 81 |
| 文件大小 | ~14 MB |
| 唯一基金数 | 31,693 |

## 字段定义

> 列: `列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出`
> 备注列保留官方 `[注N]` 编号 + 完整中文枚举映射 (单元格内换行用 `<br>`).

### Group: SecuMain 列 (sm.*)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| SecuCode | secucode | varchar2(10) | True | 证券代码 | 主键; sm.SecuCode 直出, 基金代码 (6 位数字) | ✅ |
| SecuAbbr | secuabbr | varchar2(100) | True | 证券简称 | sm.SecuAbbr 直出, 基金简称 | ✅ |
| ListedDate | listeddate | date | True | 上市日期 | sm.ListedDate 直出, 仅上市型基金 (LOF/ETF/封闭) 有值 (本地 7.1%) | ✅ |

### Group: MF_FundArchives — 1. 基金代码与申赎代码 (官方分组 "基金要素" 之前)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | id | number(19) | False | ID | fa.ID, 表主键, 不参与业务关联 | ✅ |
| InnerCode | innercode | number(10) | False | 基金内部编码 | [注1] 与 SecuMain.InnerCode 关联得到基金的交易代码、简称等 | ✅ |
| TransCode | transcode | number(10) | True | 基金转型统一编码 | [注2] 转型后的基金内码 (InnerCode), 多次转型时为最新基金内码; 本地 value_rate 100% | ✅ |
| ApplyingCodeFront | applyingcodefront | varchar2(10) | True | 前端申购代码 | [注3] 取值优先级: 场外前端申购代码 > 场内申赎代码 (场内基金); 本地 100.0% | ✅ |
| ApplyingCodeBack | applyingcodeback | varchar2(10) | True | 后端申购代码 | 本地 0.7% (大部分基金无后端) | ✅ |
| SecurityCode | securitycode | varchar2(10) | True | 基金代码 | fa.SecurityCode, 本地与 secucode 同值 | ✅ |
| SecuCode | secucode (fa) | varchar2(10) | True | 证券代码 | fa.SecuCode (与 sm.SecuCode 同义, 本地仅保留 sm.SecuCode 一列) | ⚠️ (被 sm.SecuCode 覆盖) |
| MainCode | maincode | varchar2(10) | True | 基金主代码 | [注4] 基金季报中公布的基金主代码; 非分级基金或分级主代码时与 SecurityCode 一致; 本地 100% | ✅ |
| ExApplyingMarket | exapplyingmarket | number(10) | True | 场内申购赎回场所 | [注5] 与 CT_SystemConst (LB=201 AND DM IN (90,83)) 关联; 83-上海证券交易所, 90-深圳证券交易所; 本地 9.0% (仅场内基金) | ✅ |
| ExApplyingCode | exapplyingcode | varchar2(10) | True | 场内申购赎回代码 | 本地 9.0% | ✅ |
| ExApplyingAbbr | exapplyingabbr | varchar2(100) | True | 场内申购赎回简称 | 本地 9.0% | ✅ |

### Group: MF_FundArchives — 2. 基金要素

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| Type | type | number(10) | True | 基金运作方式 | [注6] 与 CT_SystemConst (LB=1210 AND DM IN (1,2,3,4,6,7,8)) 关联; 取值: 1-契约型封闭式, 2-开放式, 3-LOF, 4-ETF, 6-创新型封闭式, 7-开放式(带固定封闭期), 8-ETF联接基金; 本地分布: 2=24546 / 7=2646 / 8=2302 / 4=1701 / 3=494 / 1=4 | ✅ |
| FundNature | fundnature | number(10) | True | 基金性质 | [注7] 与 CT_SystemConst (LB=1485) 关联; 取值: 1-常规基金, 2-QDII基金, 3-互认基金; 本地分布: 1=30839 / 2=817 / 3=37 | ✅ |
| InvestmentType | investmenttype | number(10) | True | 是否指数型 | [注8] 与 CT_SystemConst (LB=1094 AND DM IN (7,8,16)) 关联; 取值: 7-指数型, 8-优化指数型, 16-非指数型; 本地分布: 16=24473 / 7=6101 / 8=1119 | ✅ |
| InvestStyle | investstyle | number(10) | True | 基金投资风格 | [注9] 与 CT_SystemConst (LB=1093) 关联; 枚举值 150+ 项 (覆盖普通股票型/指数型/配置型/货币市场/积极债券型/混合型/QDII/封闭式/沪港深/REITs 等), 详见官方字典 463 注9 或 CT_SystemConst LB=1093 全表; 本地用派生 `invest_style_name` 直读 | ✅ |
| FundType | fundtype | varchar2(100) | True | 基金类别 | 文本字段, 与 FundTypeCode 映射一致; 本地 100% | ✅ |
| FundTypeCode | fundtypecode | number(10) | False | 基金类别代码 | [注10] 与 CT_SystemConst (LB=1249 AND DM NOT IN (1110,1111,1112)) 关联; 取值: 1101-股票型, 1103-混合型, 1105-债券型, 1107-保本型, 1109-货币型, 1199-其他型, 1200-基础设施证券投资基金; 本地分布: 1103=12763 / 1105=9422 / 1101=7198 / 1109=1059 / 1199=1040 / 1107=211 | ✅ |
| InvestOrientation | investorientation | varchar2(1000) | True | 基金投资方向 | 自由文本, 本地 100% | ✅ |
| InvestTarget | investtarget | varchar2(1000) | True | 基金投资目标 | 自由文本 | ✅ |
| InvestField | investfield | varchar2(2000) | True | 基金投资范围 | 自由文本, 大字段 | ✅ |
| PerformanceBenchMark | performancebenchmark | varchar2(500) | True | 业绩比较基准 | 自由文本表达式, 本地 100% | ✅ |
| RiskReturncharacter | riskreturncharacter | varchar2(500) | True | 风险收益特征 | 自由文本, 本地 99.98% | ✅ |
| ProfitDistributionRule | profitdistributionrule | varchar2(1000) | True | 收益分配原则 | 自由文本, 本地 100% | ✅ |
| ExProfitDistri | exprofitdistri | number(10) | True | 场内收益分配方式 | [注11] 与 CT_SystemConst (LB=1989) 关联; 取值: 1-现金分红, 2-红利再投资, 3-现金分红或红利再投资, 4-不分配; 本地 9.1% (仅场内基金) | ✅ |
| OTCProfitDistri | otcprofitdistri | number(10) | True | 场外收益分配方式 | [注12] 与 CT_SystemConst (LB=1989) 关联; 同 [注11] 枚举; 本地 94.7% | ✅ |
| BriefIntro | briefintro | clob | True | 基金简介 | 大字段, 本地 100% | ✅ |
| FloatType | floattype | number(10) | True | 发售方式 | [注13] 与 CT_SystemConst (LB=1652) 关联; 取值: 1-场内, 2-场外, 3-场内和场外; 本地 100% | ✅ |
| FoundedSize | foundedsize | number(18,2) | True | 基金设立规模(份) | 本地 97.6% | ✅ |

### Group: MF_FundArchives — 3. 相关日期

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| EstablishmentDate | establishmentdate | date | True | 设立日期 | 本地 98.3% | ✅ |
| EstablishmentDateII | establishmentdateii | date | True | 转型前设立日期 | 本地 3.4% (仅转型基金) | ✅ |
| ListedDate (fa) | — | date | True | 上市日期 | fa.ListedDate, 本地仅取 sm.ListedDate 同义列 | ⚠️ (被 sm.ListedDate 覆盖) |
| Duration | duration | number(18,2) | True | 存续年限(年) | 本地 0.3% (大多基金无固定存续年限) | ✅ |
| StartDate | startdate | date | True | 存续期起始日 | 本地 98.3% (与 establishmentdate 同步) | ✅ |
| ExpireDate | expiredate | date | True | 存续期截止日 | [注14] 优先取契约型封闭式基金的存续期截止日, 其次取基金清算日 > 合同失效日; 本地 16.1% | ✅ |
| LastOperationDate | lastoperationdate | date | True | 最后运作日 | [注15] 基金最后运作日, 一般是净值最后披露日, 清算日的前一个工作日; 本地 16.1% | ✅ |
| StClearingDate | stclearingdate | date | True | 清算起始日 | 本地 11.6% (仅清算基金) | ✅ |
| EnClearingDate | enclearingdate | date | True | 清算截止日 | 本地 11.4% | ✅ |
| GuaranteedPeriod | guaranteedperiod | number(18,2) | True | 保本型基金保本期(月) | 本地 0.7% (仅保本基金, 数量已大量退出) | ✅ |

### Group: MF_FundArchives — 4. 货币基金专项指标

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| CarryOverDate | carryoverdate | number(10) | True | 货币基金结转日 | [注16] 与 CT_SystemConst (LB=1250) 关联; 取值: 1~31-每月 N 日, 400-每月, 401-每月第一个工作日, 402-每月初, 429-倒数第二个工作日, 430-每月最后一个工作日, 431-每月末, 441-运作期到期日(遇节假日顺延), 442-运作期最后一个工作日, 443-运作期满下一个工作日, 500-运作期内每7个自然日, 600-每季, 601-每季度末月21号, 999-每日; 本地 3.8% (仅货币基金) | ✅ |
| CarryOverDateRemark | carryoverdateremark | varchar2(100) | True | 货币基金结转日说明 | 本地 3.8% | ✅ |
| CarryOverType | carryovertype | number(10) | True | 货币基金收益分配方式 (份额结转方式) | [注17] 与 CT_SystemConst (LB=1273) 关联; 取值: 1-按日结转, 30-按月结转, 99-按期结转; 本地 3.8% | ✅ |

### Group: MF_FundArchives — 5. 分级基金专项指标

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| AgrBenchmkRateOfShareA | agrbenchmkrateofsharea | varchar2(200) | True | A份额约定年基准收益率表达式 | [注18] **★ 本表已停止维护**, 改在 `MF_GradedFund.AnnualEarningExp` 字段维护; 本地 0.3% (历史残留) | ✅ |
| AgrBenchmkRateOfShareANotes | agrbenchmkrateofshareanotes | varchar2(1000) | True | A份额约定年基准收益率表达式备注 | [注19] **★ 本表已停止维护**, 改在 `MF_GradedFund.AnnualEarningRemark` 维护; 本地 0.3% | ✅ |
| ShareProperties | shareproperties | number(10) | True | 份额属性 | [注20] 与 CT_SystemConst (LB=1651) 关联; 取值: 1-稳健型, 2-进取型; 本地 0.2% | ✅ |
| RegularShareConversionNotes | regularshareconversionnotes | varchar2(1000) | True | 定期份额折算说明 | [注21] **★ 本表已停止维护**, 改在 `MF_GradedFund.RegularShareCon` 维护; 本地 0.3% | ✅ |
| NonRegularShareConversionNotes | nonregularshareconversionnotes | varchar2(1000) | True | 不定期份额折算说明 | [注22] **★ 本表已停止维护**, 改在 `MF_GradedFund.TrampShareCon` 维护; 本地 0.1% | ✅ |

### Group: MF_FundArchives — 6. 相关机构

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| Manager | manager | varchar2(50) | True | 基金经理 | 文本姓名 (单一字段, 多经理可能用分隔符); 本地 83.0% | ✅ |
| InvestAdvisorCode | investadvisorcode | number(10) | True | 基金管理人 | [注23] 与 `MF_InvestAdvisorOutline.InvestAdvisorCode` 关联得到管理人名称, 本地已 JOIN 派生 `invest_advisor_name`; 本地 100% | ✅ |
| TrusteeCode | trusteecode | number(10) | True | 基金托管人 | [注24] 与 `MF_TrusteeOutline.TrusteeCode` 关联得到托管人名称, 本地已 JOIN 派生 `trustee_name`; 本地 100% | ✅ |
| Warrantor | warrantor | varchar2(250) | True | 保本担保机构 | 文本字段, 仅保本基金; 本地 0.7% | ✅ |
| RegInstCode | reginstcode | number(10) | True | 注册登记机构 | [注25] 与 `LC_InstiArchive.CompanyCode` 关联; 本地 100% (代码列, 本地未派生名称) | ✅ |

### Group: MF_FundArchives — 7. 其他信息

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| LowestSumSubscribing | lowestsumsubscribing | varchar2(500) | True | 最低认购申购金额描述 | 自由文本; 本地 99.3% | ✅ |
| LowestSumSubLL | lowestsumsubll | number(19,4) | True | 最低认购金额下限(元) | [注26] 取值为不同认购平台最低认购金额的最小值; 本地 79.8% | ✅ |
| LowestSumPurLL | lowestsumpurll | number(19,4) | True | 最低申购金额下限(元) | [注27] 取值为不同申购平台最低申购金额的最小值; 本地 93.9% | ✅ |
| LowestSumRedemption | lowestsumredemption | number(16,6) | True | 最低赎回份额(份) | 本地 93.6% | ✅ |
| LSFRDescription | lsfrdescription | varchar2(200) | True | 最低赎回份额描述 | 本地 97.4% | ✅ |
| LowestSumForHolding | lowestsumforholding | number(16,6) | True | 最低持有份额(份) | 本地 89.1% | ✅ |
| LSFHDescription | lsfhdescription | varchar2(200) | True | 最低持有份额描述 | 本地 92.7% | ✅ |
| LargeRedemptionRatio | largeredemptionratio | number(19,6) | True | 巨额赎回认定比例 | 本地 94.4% | ✅ |
| PRconfirmationdate | prconfirmationdate | number(10) | True | 申赎确认日 | [注28] 数值含义为 T+n (1=T+1, 2=T+2 ...); 针对 ETF 基金, 维护现金差额清算或现金替代日; 本地 99.7% | ✅ |
| DeliveryDays | deliverydays | number(10) | True | 赎回款到账天数 | [注29] 一般基金的赎回款到账日; 针对 ETF 基金, 维护现金差额交收日; 本地 99.8% | ✅ |
| CustodyMarket | custodymarket | number(10) | True | 转托管市场 | [注30] 与 CT_SystemConst (LB=201 AND DM IN (83, 90)) 关联; 83-上海, 90-深圳; 本地 2.2% | ✅ |
| IfInitiatingFund | ifinitiatingfund | number(10) | True | 是否发起式基金 | [注31] 1-否, 2-是; 本地 100% | ✅ |
| IfPensionTarget | ifpensiontarget | number(10) | True | 是否养老目标基金 | [注32] 与 CT_SystemConst (LB=999 AND DM IN (1,2)) 关联; 1-是, 2-否; 本地 100% | ✅ |
| IfFOF | iffof | number(10) | True | 是否FOF | [注33] 与 CT_SystemConst (LB=999 AND DM IN (1,2)) 关联; 1-是, 2-否; 本地 100% | ✅ |
| InsertTime | inserttime | date | True | 发布时间 | 入库时间戳; 本地 100% | ✅ |
| XGRQ | xgrq | date | False | 更新时间 | 行级最新更新, 本地最新 2026-05-13 10:05:12 | ✅ |
| JSID | jsid | number(19) | False | JSID | 内部记录序列, 不参与业务关联 | ✅ |
| ClassificationFundType | classificationfundtype | number(10) | True | 分级基金类别 | 本地 0.0% (字段在本批样本中全为 NULL, 分级基金已大量退场) | ✅ |
| RiskReturnCode | riskreturncode | number(10) | True | 风险收益特征代码 | [注34] 与 CT_SystemConst (LB=1651) 关联; 1-稳健型, 2-进取型; 本地 0.2% | ✅ |
| OperationPeriod | operationperiod | number(9,2) | True | 运作期 | 本地 0.0% (字段在本批样本中全为 NULL) | ✅ |
| OperationPDUnitCode | operationpdunitcode | number(10) | True | 运作期单位代码 | 本地 0.0% (字段在本批样本中全为 NULL) | ✅ |
| OperationPDUnitName | operationpdunitname | varchar2(20) | True | 运作期单位名称 | 本地 0.0% (字段在本批样本中全为 NULL) | ✅ |

### Group: 派生中文名 (LEFT JOIN CT_SystemConst + 机构名称)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| iao.InvestAdvisorAbbrName | invest_advisor_name | varchar2(?) | True | 基金管理人简称 | LEFT JOIN MF_InvestAdvisorOutline ON InvestAdvisorCode = fa.InvestAdvisorCode | ✅ |
| tto.TrusteeName | trustee_name | varchar2(?) | True | 基金托管人名称 | LEFT JOIN MF_TrusteeOutline ON TrusteeCode = fa.TrusteeCode | ✅ |
| cst1.MS | type_name | varchar2(?) | True | 基金运作方式名 | LEFT JOIN CT_SystemConst ON DM=fa.Type AND LB=1210 | ✅ |
| cst2.MS | fund_type_code_name | varchar2(?) | True | 基金类别名 | LEFT JOIN CT_SystemConst ON DM=fa.FundTypeCode AND LB=1249 | ✅ |
| cst3.MS | investment_type_name | varchar2(?) | True | 是否指数型名 | LEFT JOIN CT_SystemConst ON DM=fa.InvestmentType AND LB=1094 | ✅ |
| cst4.MS | invest_style_name | varchar2(?) | True | 基金投资风格名 | LEFT JOIN CT_SystemConst ON DM=fa.InvestStyle AND LB=1093 | ✅ |
| cst5.MS | fund_nature_name | varchar2(?) | True | 基金性质名 | LEFT JOIN CT_SystemConst ON DM=fa.FundNature AND LB=1485 | ✅ |

### 字段对齐汇总

- 官方 MF_FundArchives 79 行字段元数据中含 5 个 "分组标题行" (group header, 列名为空、order_id 占位): 第 12 行 "基金要素", 第 30 行 "相关日期", 第 41 行 "货币基金专项指标", 第 45 行 "分级基金专项指标", 第 51 行 "相关机构", 第 57 行 "其他信息" → 实际可消费列 **74**
- MF_FundArchives 官方 74 列 → 本地全数导出 (含 `fa.SecuCode` / `fa.ListedDate` 在 SQL 层被 sm.* 同义列覆盖, 因此实际写入 parquet 的物理列为 **72** 列)
- SecuMain 官方 20 列 → 仅按需取 3 列 (`SecuCode`, `SecuAbbr`, `ListedDate`)
- 派生列 7 列: 2 列机构名 (`invest_advisor_name`, `trustee_name`) + 5 列 CT_SystemConst 中文名 (`type_name`, `fund_type_code_name`, `investment_type_name`, `invest_style_name`, `fund_nature_name`)
- 合计 72 + 2 + 7 = **81 列**, 与 parquet `shape[1] = 81` 完全一致
- 缺失列: **0** (官方所有非分组标题字段均落地)

## 备注汇总

| 注号 | 字段 | 关联表/常量库 | 摘要 |
|---|---|---|---|
| 注1 | InnerCode | SecuMain.InnerCode | 取基金交易代码、简称 (本地已 JOIN) |
| 注2 | TransCode | 自表 InnerCode | 转型后最新基金内码 |
| 注3 | ApplyingCodeFront | — | 优先级: 场外前端 > 场内申赎 |
| 注4 | MainCode | 自表 SecurityCode | 非分级或分级主代码时与 SecurityCode 一致 |
| 注5 | ExApplyingMarket | CT_SystemConst (LB=201, DM∈{83,90}) | 场内申赎交易所 |
| 注6 | Type | CT_SystemConst (LB=1210) | 基金运作方式; 本地已 LEFT JOIN 为 `type_name` |
| 注7 | FundNature | CT_SystemConst (LB=1485) | 基金性质; 本地已 LEFT JOIN 为 `fund_nature_name` |
| 注8 | InvestmentType | CT_SystemConst (LB=1094) | 指数型/非指数型; 本地已 LEFT JOIN 为 `investment_type_name` |
| 注9 | InvestStyle | CT_SystemConst (LB=1093) | 基金投资风格 (150+ 枚举); 本地已 LEFT JOIN 为 `invest_style_name` |
| 注10 | FundTypeCode | CT_SystemConst (LB=1249) | 基金类别 (股票/混合/债券/货币 ...); 本地已 LEFT JOIN 为 `fund_type_code_name` |
| 注11 | ExProfitDistri | CT_SystemConst (LB=1989) | 场内收益分配方式 |
| 注12 | OTCProfitDistri | CT_SystemConst (LB=1989) | 场外收益分配方式 |
| 注13 | FloatType | CT_SystemConst (LB=1652) | 发售方式 (场内/场外/双轨) |
| 注14 | ExpireDate | — | 优先取契约型封闭式基金的存续期截止日 |
| 注15 | LastOperationDate | — | 一般是净值最后披露日 (清算日前一个工作日) |
| 注16 | CarryOverDate | CT_SystemConst (LB=1250) | 货币基金结转日 (60+ 枚举) |
| 注17 | CarryOverType | CT_SystemConst (LB=1273) | 货币基金份额结转方式 |
| 注18 | AgrBenchmkRateOfShareA | MF_GradedFund.AnnualEarningExp | **★ 本表已停止维护** |
| 注19 | AgrBenchmkRateOfShareANotes | MF_GradedFund.AnnualEarningRemark | **★ 本表已停止维护** |
| 注20 | ShareProperties | CT_SystemConst (LB=1651) | 份额属性 (稳健/进取) |
| 注21 | RegularShareConversionNotes | MF_GradedFund.RegularShareCon | **★ 本表已停止维护** |
| 注22 | NonRegularShareConversionNotes | MF_GradedFund.TrampShareCon | **★ 本表已停止维护** |
| 注23 | InvestAdvisorCode | MF_InvestAdvisorOutline.InvestAdvisorCode | 管理人名称; 本地已 JOIN 为 `invest_advisor_name` |
| 注24 | TrusteeCode | MF_TrusteeOutline.TrusteeCode | 托管人名称; 本地已 JOIN 为 `trustee_name` |
| 注25 | RegInstCode | LC_InstiArchive.CompanyCode | 注册登记机构 (本地仅留代码) |
| 注26 | LowestSumSubLL | — | 多平台最低认购金额的最小值 |
| 注27 | LowestSumPurLL | — | 多平台最低申购金额的最小值 |
| 注28 | PRconfirmationdate | — | T+n; ETF 维护现金差额清算/现金替代日 |
| 注29 | DeliveryDays | — | 赎回款到账日; ETF 维护现金差额交收日 |
| 注30 | CustodyMarket | CT_SystemConst (LB=201, DM∈{83,90}) | 转托管市场 |
| 注31 | IfInitiatingFund | — | 1-否, 2-是 |
| 注32 | IfPensionTarget | CT_SystemConst (LB=999, DM∈{1,2}) | 1-是, 2-否 |
| 注33 | IfFOF | CT_SystemConst (LB=999, DM∈{1,2}) | 1-是, 2-否 |
| 注34 | RiskReturnCode | CT_SystemConst (LB=1651) | 风险收益特征代码 (1-稳健型, 2-进取型) |

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
