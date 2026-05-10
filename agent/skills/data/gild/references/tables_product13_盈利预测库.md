# 盈利预测库

> 产品 ID: 13 | 分类 ID: 124
> 探索时间: 2026-04-02 12:44
> 表数量: 23

## 表一览

| ID | 表名 | 中文名 | 字段数 | 数据范围 | 更新频率 |
|---:|------|--------|-------:|---------|---------|
| 1080 | C_RR_AnalystInfo | 证券从业人员信息表 | 18 | 2003年至今 | 每周更新 |
| 1082 | C_LC_OrgAward | 机构荣誉表 | 15 |  | 不定时更新 |
| 1083 | C_RR_ProfitForecast | 研究报告_盈利预测 | 48 |  | 工作日更新 |
| 1084 | C_RR_GoalPriceRate | 研究报告_目标价与评级 | 35 |  | 工作日更新 |
| 1087 | C_RR_ResearchReport | 研究报告 | 25 |   | 工作日更新 |
| 1095 | C_RR_ReportAuthor | 研究报告作者对应表 | 9 |  | 工作日更新 |
| 1100 | C_EX_Org_List | 机构信息表 | 14 |  | 日处理，不定时更新 |
| 1102 | C_LC_PerAward | 研究员荣誉表 | 19 |  | 不定时更新 |
| 1060 | C_EX_ProForStat | 股票盈利综合预测表(新) | 67 |  | 日更新 |
| 1081 | C_EX_TargetPrice | 个股目标价 | 26 |  | 日更新 |
| 1088 | C_EX_DataStock | 个股盈利预测 | 116 |  | 日更新 |
| 1089 | C_EX_Industry | 行业评级 | 19 |  | 日更新 |
| 1090 | C_EX_StockNetProfit | 个股归属母公司股东净利润 | 29 |  | 日更新 |
| 1091 | C_EX_Stock | 个股评级 | 30 |  | 日更新 |
| 1092 | C_EX_PlateGrade | 板块评级 | 22 |  | 日更新 |
| 1093 | C_EX_DataStockDerivative | 核心衍生指标 | 20 |  | 日更新 |
| 1094 | C_EX_ExceedStock | 超预期股票 | 20 |  | 日更新 |
| 1096 | C_EX_DataStockStatis | 个股盈利预测统计 | 158 |  | 日更新 |
| 1097 | C_EX_PlateDerivative | 板块盈利衍生数据 | 25 |  | 日更新 |
| 1098 | C_EX_Org | 机构评级 | 27 |  | 日更新 |
| 1099 | C_EX_Researcher | 研究员评级 | 27 |  | 日更新 |
| 1119 | C_RR_SWIndForecast | 申万行业预测情况 | 14 |  | 日更新 |
| 1785 | C_RR_IndexForecast | 指数预测情况(新) | 12 |  | 日更新 |

---

## C_RR_AnalystInfo — 证券从业人员信息表

**描述**: 1.本表主要收录证券业协会的证券从业人员基本信息、从业资格证书信息和任职信息等。
2.信息来源：SAC官网


- 数据范围: 2003年至今
- 更新频率: 每周更新

**字段 (18)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | AnalystID | 从业人员编码 | number(10) | N |  |
| 3 | AnalystName | 姓名 | varchar2(50) | N |  |
| 4 | Sex | 性别 | number(10) | Y | 性别(Sex)与(CT_SystemConst)表中的DM字段关联，令LB = 1234，得到性别的具体描述：1-男，2-女。 |
| 5 | Education | 学历 | number(10) | Y | 学历(Education)与(CT_SystemConst)表中的DM字段关联，令LB = 1154，得到学历的具体描述：1-博士后，2-博士，3-硕士，4-本科，5-大专，6-高中，7-中专，8-其他，9-初中及以下。 |
| 6 | CertificateNO | 证书编号 | varchar2(50) | N |  |
| 7 | BeginDate | 证书取得日期 | date | Y |  |
| 8 | EndDate | 证书有效截止日期 | date | Y |  |
| 9 | CompanyName | 执业机构 | varchar2(100) | Y |  |
| 10 | CompanyCode | 所属机构 | number(10) | Y | 所属机构（CompanyCode）：与“机构基本资料（LC_InstiArchive）”中的“企业编号（CompanyCode）”关联，得到人员所在机构的基本信息 |
| 11 | PositionName | 执业岗位 | varchar2(100) | Y |  |
| 12 | PositionCode | 岗位编码 | number(10) | Y | 岗位编码(PositionCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1859，得到岗位编码的具体描述：1-一般证券业务，2-证券投资咨询(其他)，3-证券经纪业务营销，4-证券经纪人，5-证券投资咨询... |
| 13 | CFStatueCode | 证书状态编码 | number(10) | Y | 证书状态编码(CFStatueCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1860，得到证书状态编码的具体描述：1-离职注销，2-正常，3-机构内变更，4-经纪人自动注销，5-暂停恢复，6-注销恢复，7... |
| 14 | CFStatue | 证书状态 | varchar2(50) | Y |  |
| 15 | AnalystTel | 分析师电话 | varchar2(100) | Y |  |
| 16 | AnalystEmail | 分析师邮箱 | varchar2(100) | Y |  |
| 17 | UpdateTime | 更新时间 | date | N |  |
| 18 | JSID | JSID | number(19) | N |  |

**常量关联**:

- `Sex`: 性别(Sex)与(CT_SystemConst)表中的DM字段关联，令LB = 1234，得到性别的具体描述：1-男，2-女。
- `Education`: 学历(Education)与(CT_SystemConst)表中的DM字段关联，令LB = 1154，得到学历的具体描述：1-博士后，2-博士，3-硕士，4-本科，5-大专，6-高中，7-中专，8-其他，9-初中及以下。
- `PositionCode`: 岗位编码(PositionCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1859，得到岗位编码的具体描述：1-一般证券业务，2-证券投资咨询(其他)，3-证券经纪业务营销，4-证券经纪人，5-证券投资咨询(分析师)，6-证券投资咨询(投资顾问)，7-保荐代表人，8-投资主办人。
- `CFStatueCode`: 证书状态编码(CFStatueCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1860，得到证书状态编码的具体描述：1-离职注销，2-正常，3-机构内变更，4-经纪人自动注销，5-暂停恢复，6-注销恢复，7-暂停。

---

## C_LC_OrgAward — 机构荣誉表

**描述**: 1.本表收录具有影响力的机构或媒体对研究机构每年的评比情况，包含研究机构所获奖项、排名等详细信息。
2.数据范围：2005年至今

- 数据范围: 
- 更新频率: 不定时更新

**字段 (15)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | InfoPublDate | 信息发布日期 | date | Y |  |
| 3 | InfoSource | 信息来源 | varchar2(100) | Y |  |
| 4 | AwardUnit | 评奖单位编号 | number(10) | Y | 评奖单位编号（AwardUnit）：与“机构基本资料（LC_InstiArchive）”中的“企业编号（CompanyCode）”关联，得到评奖单位的具体描述。 |
| 5 | AwardAnnual | 获奖年度 | varchar2(100) | Y |  |
| 6 | Awards | 奖项编号 | number(10) | Y | 奖项编号(Awards)与(CT_SystemConst)表中的DM字段关联，令LB = 1953，得到奖项编号的具体描述：101-最佳分析师，102-杰出研究领袖奖，103-白金分析师，110-最佳团队，111-进步最快研究机构，1... |
| 7 | AwardDes | 奖项 | varchar2(100) | Y |  |
| 8 | ResearchDes | 研究方向 | varchar2(100) | Y |  |
| 9 | CategoryCode | 研究方向编号 | number(10) | Y | 研究方向编号(CategoryCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1952，得到研究方向编号的具体描述：1-TMT行业，2-采掘业，3-餐饮旅游，4-传播与文化，5-传媒，6-电力，7-电力、煤... |
| 10 | Ranking | 名次 | number(10) | Y |  |
| 11 | OrgName | 获奖机构名称 | varchar2(100) | Y |  |
| 12 | OrgID | 获奖机构编号 | number(10) | Y | 与“机构基本资料（LC_InstiArchive）”中的“企业编号（CompanyCode）”关联，得到获奖机构的具体信息。 |
| 13 | AnalystsName | 分析师姓名 | varchar2(200) | Y |  |
| 14 | UpdateTime | 更新时间 | date | Y |  |
| 15 | JSID | JSID | number(19) | Y |  |

**常量关联**:

- `Awards`: 奖项编号(Awards)与(CT_SystemConst)表中的DM字段关联，令LB = 1953，得到奖项编号的具体描述：101-最佳分析师，102-杰出研究领袖奖，103-白金分析师，110-最佳团队，111-进步最快研究机构，112-最具影响力研究机构，113-本土最佳研究团队，114-最具独立性研究机构，115-最佳销售服务团队，116-最具潜力研究机构，117-最具慧眼奖，118-最佳中
- `CategoryCode`: 研究方向编号(CategoryCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1952，得到研究方向编号的具体描述：1-TMT行业，2-采掘业，3-餐饮旅游，4-传播与文化，5-传媒，6-电力，7-电力、煤气及水等公用事业，8-电力公用事业，9-电力设备，10-电力设备与新能源，11-电力蒸气供水等公用事业，12-电气设备，13-电子，14-房地产，15-纺织服装，16

---

## C_RR_ProfitForecast — 研究报告_盈利预测

**描述**: 1.本表主要收录各研究机构对市场上流通股票的盈利能力相关财务指标的预测数据。
2.数据范围：2004年至今
3.信息来源：各机构发布的研究报告

- 数据范围: 
- 更新频率: 工作日更新

**字段 (48)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | InnerCode | 证券内部编码 | number(10) | Y |  |
| 3 | SecuCode | 证券代码 | varchar2(10) | Y |  |
| 4 | SecuAbbr | 证券简称 | varchar2(20) | Y |  |
| 5 | ForecastYear | 预测年度 | number(10) | Y | 预测年度（ForecastYear）：为具体预测年度值，如2016、2017、2018；需结合“是否为预测（IfForecast）”字段判断对应数据为实际值还是预测值。 |
| 6 | OID | 原文ID | number(19) | Y | 原文ID（OID）：与研究报告_目标价与评级（C_RR_GoalPriceRate）表的	OID关联，得到对应的目标价预测和评级信息。 |
| 7 | Title | 标题 | varchar2(200) | Y |  |
| 8 | OrgCode | 撰写机构代码 | number(10) | Y | 与“机构基本资料(LC_InstiArchive)“中的“企业编号（CompanyCode）”关联，得到企业编号的具体相关信息。 |
| 9 | OrgNameAbbr | 撰写机构简称 | varchar2(100) | Y |  |
| 10 | OrgName | 撰写机构 | varchar2(100) | Y |  |
| 11 | WritingDate | 撰写日期 | date | Y |  |
| 12 | IfForecast | 是否为预测 | number(10) | Y | 是否为预测（IfForecast），该字段固定以下常量： 1-是，2-否 |
| 13 | CurrencyUnit | 货币单位 | number(10) | Y | 货币单位(CurrencyUnit)与(CT_SystemConst)表中的DM字段关联，令LB = 1068，得到货币单位的具体描述：1000-美元，1001-美分，1002-美元(次日)，1003-美元(同日)，1100-港元，1... |
| 14 | EPS | 每股收益(元/股) | number(20,5) | Y |  |
| 15 | EPSEndOfTerm | 每股收益(摊薄) | number(19,4) | Y |  |
| 16 | EPSBasic | 每股收益(基本) | number(19,4) | Y |  |
| 17 | EPSDiluted | 每股收益(稀释) | number(19,4) | Y |  |
| 18 | BPS | 每股净资产(元/股) | number(20,5) | Y |  |
| 19 | OCFPS | 每股现金流(元/股) | number(20,5) | Y |  |
| 20 | DPS | 每股股利(元/股) | number(20,5) | Y |  |
| 21 | OpIncome | 营业收入(万元) | number(20,5) | Y |  |
| 22 | OpCost | 营业成本(万元) | number(20,5) | Y |  |
| 23 | OpProfit | 营业利润(万元) | number(20,5) | Y |  |
| 24 | TotalProfit | 利润总额(万元) | number(20,5) | Y |  |
| 25 | NetProfit | 净利润(万元) | number(20,5) | Y |  |
| 26 | PNetProfit | 归属于母公司净利润(万元) | number(20,5) | Y |  |
| 27 | EBIT | 息税前利润(万元) | number(20,5) | Y |  |
| 28 | EBITDA | 息税及折旧摊销前利润(万元) | number(20,5) | Y |  |
| 29 | ROE | 净资产收益率(%) | number(18,4) | Y |  |
| 30 | ROA | 总资产收益率(%) | number(18,4) | Y |  |
| 31 | ROIC | 投资回报率(%) | number(18,4) | Y |  |
| 32 | PE | 市盈率 | number(18,4) | Y |  |
| 33 | PB | 市净率 | number(18,4) | Y |  |
| 34 | PS | 市售率 | number(18,4) | Y |  |
| 35 | EV | 企业价值倍数(倍) | number(18,4) | Y |  |
| 36 | YOYNP | 净利润增长率(%) | number(18,4) | Y |  |
| 37 | YOYOpIncome | 营业收入增长率(%) | number(18,4) | Y |  |
| 38 | Remarks | 备注说明 | varchar2(1000) | Y |  |
| 39 | DividendRatio | 股息率 | number(18,4) | Y |  |
| 40 | GrossIncomeRatio | 毛利率(%) | number(18,4) | Y |  |
| 41 | ForecastShares | 预测股本(万) | number(19,4) | Y |  |
| 42 | OperatingTaxSurcharges | 税金及附加(万元) | number(19,4) | Y |  |
| 43 | OpCostAndSurcharges | 营业成本及附加(万元) | number(19,4) | Y |  |
| 44 | MainOperaProfitRatio | 主营业务利润率(%) | number(18,4) | Y |  |
| 45 | IfCompute | 是否参与计算 | number(10) | Y | 是否参与计算（IfCompute），该字段固定以下常量： 1-否  |
| 46 | UpdateTime | 更新时间 | date | Y |  |
| 47 | ReleaseTime | 发布时间 | date | Y |  |
| 48 | JSID | JSID | number(19) | Y |  |

**常量关联**:

- `CurrencyUnit`: 货币单位(CurrencyUnit)与(CT_SystemConst)表中的DM字段关联，令LB = 1068，得到货币单位的具体描述：1000-美元，1001-美分，1002-美元(次日)，1003-美元(同日)，1100-港元，1110-印度卢比，1120-印度尼西亚卢比，1130-伊朗里亚尔，1140-波兰兹罗提，1150-匈牙利福林，1160-日本元，1161-欧洲日元(离岸)，1170-

---

## C_RR_GoalPriceRate — 研究报告_目标价与评级

**描述**: 1.本表主要收录各研究机构对市场上流通股票的目标价预测和评级，以及对行业的预测评级等数据信息。
2.数据范围：2004年至今
3.信息来源：各机构发布的研究报告

- 数据范围: 
- 更新频率: 工作日更新

**字段 (35)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | OID | 原文ID | number(19) | Y | 原文ID（OID）：与研究报告_盈利预测（C_RR_ProfitForecast）表的OID关联，得到股票的盈利能力相关财务指标的预测数据信息。 |
| 3 | Title | 标题 | varchar2(200) | Y |  |
| 4 | OrgCode | 撰写机构 | number(10) | Y | 与“机构基本资料(LC_InstiArchive)“中的“企业编号（CompanyCode）”关联，得到企业编号的具体相关信息。 |
| 5 | OrgName | 撰写机构名称 | varchar2(100) | Y |  |
| 6 | WritingDate | 撰写日期 | date | Y |  |
| 7 | ObjectCode | 信息对象 | number(10) | Y | 信息对象(ObjectCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1008，得到信息对象的具体描述：1000-股票，1001-A股，1003-B股，1004-H股，1005-红筹股，1006-个股期权，... |
| 8 | AreaCode | 信息地域划分 | number(10) | Y | 信息地域划分(AreaCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1023，得到信息地域划分的具体描述：3-中国港澳台，4-中东地区，7-国际，100-亚洲，101-阿富汗，102-巴林，103-孟加拉... |
| 9 | InnerCode | 证券内部编码 | number(10) | Y | 证券内部编码(InnerCode)：当股票在主板、创业板和三板上市时，与“证券主表(SecuMain)”中的“证券内部编码(InnerCode)”关联，得到对应股票的证券代码、简称等；当股票在香港上市时，与“港股证券主表（HK_Sec... |
| 10 | SecuCode | 证券代码 | varchar2(20) | Y |  |
| 11 | SecuAbbr | 证券简称 | varchar2(20) | Y |  |
| 12 | IndustryName | 行业名称 | varchar2(100) | Y |  |
| 13 | IndustryCode | 行业代码 | number(10) | Y | 行业代码（Industry）：用该表原文ID（OID）与 研究报告（C_RR_ResearchReport）的ID关联，取研究报告表的InfoPublDate判断。当InfoPublDate>=2012-10-27时，行业分类标准为证... |
| 14 | IndustrySW | 行业代码(申万) | number(10) | Y | 行业代码(申万)(IndustrySW)与(CT_IndustryType)表中的IndustryCode字段关联，令IfEffected=1，Standard=38，得到行业代码(申万)的具体描述 |
| 15 | MoneyUnit | 货币单位 | number(10) | Y | 货币单位(MoneyUnit)与(CT_SystemConst)表中的DM字段关联，令LB = 1068，得到货币单位的具体描述：1000-美元，1001-美分，1002-美元(次日)，1003-美元(同日)，1100-港元，1110... |
| 16 | FirstDayPriceMax | 首日价格上限 | number(19,4) | Y |  |
| 17 | FirstDayPriceMin | 首日价格下限 | number(19,4) | Y |  |
| 18 | GoalPriceMax | 目标价格上限 | number(19,4) | Y |  |
| 19 | GoalPriceMin | 目标价格下限 | number(19,4) | Y |  |
| 20 | GoalPriceStartDate | 目标价格有效起始期 | date | Y | 暂不维护 |
| 21 | GoalPriceEndDate | 目标价格有效结束期 | date | Y | 暂不维护 |
| 22 | ForecastValidate | 预测有效期(月) | number(10) | Y |  |
| 23 | PreGoalPriceMax | 前次目标价格上限 | number(19,4) | Y |  |
| 24 | PreGoalPriceMin | 前次目标价格下限 | number(19,4) | Y |  |
| 25 | ExRightGoalPrice | 除权目标价格(元) | number(19,4) | Y |  |
| 26 | CurrentRatingDesc | 本期评级描述 | varchar2(100) | Y |  |
| 27 | CurrentRating | 本期评级 | number(10) | Y | 本期评级(CurrentRating)与(CT_SystemConst)表中的DM字段关联，令LB = 1335，得到本期评级的具体描述：10-买入，13-增持，20-中性，30-减持，33-卖出，99-未评级。 |
| 28 | LastRatingDesc | 上期评级描述 | varchar2(100) | Y |  |
| 29 | LastRating | 上期评级 | number(10) | Y | 上期评级(LastRating)与(CT_SystemConst)表中的DM字段关联，令LB = 1335，得到上期评级的具体描述：10-买入，13-增持，20-中性，30-减持，33-卖出，99-未评级。 |
| 30 | RatingChange | 评级变动 | number(10) | Y | 评级变动(RatingChange)与(CT_SystemConst)表中的DM字段关联，令LB=1487，得到评级变动的具体描述：1-上调，2-维持，3-下调，4-首次。 |
| 31 | Notes | 备注说明 | varchar2(1000) | Y |  |
| 32 | Attention | 关注度 | number(10) | Y | 关注度（Attention），该字段固定以下常量：0-非首次覆盖；1-首次关注（首次覆盖但未评级）；2-首次评级（首次覆盖且评级）； |
| 33 | UpdateTime | 更新时间 | date | Y |  |
| 34 | ReleaseTime | 发布时间 | date | Y |  |
| 35 | JSID | JSID | number(19) | Y |  |

**常量关联**:

- `ObjectCode`: 信息对象(ObjectCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1008，得到信息对象的具体描述：1000-股票，1001-A股，1003-B股，1004-H股，1005-红筹股，1006-个股期权，1007-权证，1009-股指期货，1010-中国存托凭证，1011-全球存托凭证，1300-基金，1301-封闭式基金，1303-开放式基金，1500-债券，150
- `AreaCode`: 信息地域划分(AreaCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1023，得到信息地域划分的具体描述：3-中国港澳台，4-中东地区，7-国际，100-亚洲，101-阿富汗，102-巴林，103-孟加拉国，104-不丹，105-文莱，106-缅甸，107-柬埔寨，108-塞浦路斯，109-朝鲜，110-中国香港，111-印度，112-印度尼西亚，113-伊朗，114
- `IndustryCode`: 行业代码（Industry）：用该表原文ID（OID）与 研究报告（C_RR_ResearchReport）的ID关联，取研究报告表的InfoPublDate判断。当InfoPublDate>=2012-10-27时，行业分类标准为证监会行业分类2012版，对应系统常量表(CT_SystemConst)中的类别为LB=1755；当InfoPublDate<2012-10-27时，行业分类标准为国民
- `MoneyUnit`: 货币单位(MoneyUnit)与(CT_SystemConst)表中的DM字段关联，令LB = 1068，得到货币单位的具体描述：1000-美元，1001-美分，1002-美元(次日)，1003-美元(同日)，1100-港元，1110-印度卢比，1120-印度尼西亚卢比，1130-伊朗里亚尔，1140-波兰兹罗提，1150-匈牙利福林，1160-日本元，1161-欧洲日元(离岸)，1170-约旦第
- `CurrentRating`: 本期评级(CurrentRating)与(CT_SystemConst)表中的DM字段关联，令LB = 1335，得到本期评级的具体描述：10-买入，13-增持，20-中性，30-减持，33-卖出，99-未评级。
- `LastRating`: 上期评级(LastRating)与(CT_SystemConst)表中的DM字段关联，令LB = 1335，得到上期评级的具体描述：10-买入，13-增持，20-中性，30-减持，33-卖出，99-未评级。
- `RatingChange`: 评级变动(RatingChange)与(CT_SystemConst)表中的DM字段关联，令LB=1487，得到评级变动的具体描述：1-上调，2-维持，3-下调，4-首次。

---

## C_RR_ResearchReport — 研究报告

**描述**: 1.本表收录了包括近200家证券、期货、银行等国内外金融机构发布的各类研究报告标题、作者等相关信息
2.数据范围：2004年至今
3.常量1004-中小企业板自2021年4月6日起不再使用。

- 数据范围:  
- 更新频率: 工作日更新

**字段 (25)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | InfoPublDate | 信息发布日期 | date | Y |  |
| 3 | ReportType | 研究报告类别 | number(10) | Y | 研究报告类别(ReportType)：1-晨报，2-市场动态，3-宏观，4-策略，5-行业，6-公司，7-港股，8-创业板，9-基金，10-债券，11-金融工程，12-主题概念，14-沪伦通。其中2-市场动态，12-主题概念，14-沪... |
| 4 | ResearchDepth | 研究深度 | number(10) | Y | 研究深度(ResearchDepth)与(CT_SystemConst)表中的DM字段关联，令LB = 1585，得到研究深度的具体描述：1-点评，2-年度，3-半年度，4-季度，5-月度，6-周报，7-深度，8-境外经济，9-境外金... |
| 5 | Colume | 栏目选择 | number(10) | Y | 栏目选择(Colume)与(CT_SystemConst)表中的DM字段关联，令LB = 1312，得到栏目选择的具体描述：1000-经济简评，1030-经济定期研究，1050-经济深度研究，2010-市场短期评论，2030-市场投资... |
| 6 | OrgCode | 撰写机构 | number(10) | Y | 撰写机构(OrgCode)与“机构基本资料（LC_InstiArchive）”中的“企业编号（CompanyCode）”关联，得到相关企业的具体名称、基本信息等。 |
| 7 | OrgName | 撰写机构名称 | varchar2(100) | Y |  |
| 8 | OrgNameDisc | 撰写机构名称(信息来源) | varchar2(100) | Y |  |
| 9 | Title | 标题 | varchar2(200) | Y |  |
| 10 | ObjectCode | 信息对象 | number(10) | Y | 信息对象(ObjectCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1008，得到信息对象的具体描述：1000-股票，1001-A股，1003-B股，1004-H股，1005-红筹股，1006-个股期权，... |
| 11 | AreaCode | 信息地域划分 | number(10) | Y | 信息地域划分(AreaCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1023，得到信息地域划分的具体描述：3-中国港澳台，4-中东地区，7-国际，100-亚洲，101-阿富汗，102-巴林，103-孟加拉... |
| 12 | MarketCode | 信息涉及市场 | number(10) | Y | 信息涉及市场(MarketCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1009，得到信息涉及市场的具体描述：1001-主板，1004-中小企业板，1005-创业板，1007-三板市场，1008-科创板，... |
| 13 | Author | 撰写作者 | varchar2(400) | Y |  |
| 14 | Contacts | 联系人 | varchar2(100) | Y |  |
| 15 | WritingDate | 撰写日期 | date | Y |  |
| 16 | InnerCode | 证券内码 | number(10) | Y |  |
| 17 | Industry | 所属行业 | number(10) | Y |  |
| 18 | IndustrySW | 所属行业(申万) | number(10) | Y |  |
| 19 | Conclusion | 报告结论 | clob | Y |  |
| 20 | InvestAdvice | 投资建议 | number(10) | Y |  |
| 21 | Language | 语言 | number(10) | Y | 语言(Language)与(CT_SystemConst)表中的DM字段关联，令LB = 1638，得到语言的具体描述：1-中文，2-英文，3-日语，4-法语，5-俄语，6-阿拉伯语，7-西班牙语，8-德语，9-意大利语，10-葡萄牙... |
| 22 | PageNum | 页数 | number(10) | Y |  |
| 23 | InsertTime | 发布时间 | date | Y |  |
| 24 | UpdateTime | 修改时间 | date | Y |  |
| 25 | JSID | JSID | number(19) | Y |  |

**常量关联**:

- `ResearchDepth`: 研究深度(ResearchDepth)与(CT_SystemConst)表中的DM字段关联，令LB = 1585，得到研究深度的具体描述：1-点评，2-年度，3-半年度，4-季度，5-月度，6-周报，7-深度，8-境外经济，9-境外金融，10-策略专题，11-行业（年度），12-行业（半年度），13-行业（季度），14-行业（月度），15-行业策略（年度），16-行业策略（半年度），17-行业策略
- `Colume`: 栏目选择(Colume)与(CT_SystemConst)表中的DM字段关联，令LB = 1312，得到栏目选择的具体描述：1000-经济简评，1030-经济定期研究，1050-经济深度研究，2010-市场短期评论，2030-市场投资策略，2040-市场简要分析，2050-市场定期研究，2070-市场深度研究，2110-板块简评，2130-板块投资策略，2150-板块定期评述，2170-板块深度研
- `ObjectCode`: 信息对象(ObjectCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1008，得到信息对象的具体描述：1000-股票，1001-A股，1003-B股，1004-H股，1005-红筹股，1006-个股期权，1007-权证，1009-股指期货，1010-中国存托凭证，1011-全球存托凭证，1300-基金，1301-封闭式基金，1303-开放式基金，1500-债券，150
- `AreaCode`: 信息地域划分(AreaCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1023，得到信息地域划分的具体描述：3-中国港澳台，4-中东地区，7-国际，100-亚洲，101-阿富汗，102-巴林，103-孟加拉国，104-不丹，105-文莱，106-缅甸，107-柬埔寨，108-塞浦路斯，109-朝鲜，110-中国香港，111-印度，112-印度尼西亚，113-伊朗，114
- `MarketCode`: 信息涉及市场(MarketCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1009，得到信息涉及市场的具体描述：1001-主板，1004-中小企业板，1005-创业板，1007-三板市场，1008-科创板，1009-北交所股票，1010-银行间市场，1013-柜台市场。
- `Language`: 语言(Language)与(CT_SystemConst)表中的DM字段关联，令LB = 1638，得到语言的具体描述：1-中文，2-英文，3-日语，4-法语，5-俄语，6-阿拉伯语，7-西班牙语，8-德语，9-意大利语，10-葡萄牙语，11-韩语，12-土耳其语，13-波斯语，14-越南语，15-印度尼西亚语，16-希腊语，17-波兰语，18-荷兰语，19-泰语，20-乌克兰语，21-芬兰语，2

---

## C_RR_ReportAuthor — 研究报告作者对应表

**描述**: 1.本表收录研究报告与作者的对应关系
2.本表仅收录报告上列有作者证书编号的记录

- 数据范围: 
- 更新频率: 工作日更新

**字段 (9)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | ReportID | 报告ID | number(19) | N | 报告ID（ReportID）：与研究报告_盈利预测（C_RR_ProfitForecast）表的OID关联，得到股票的盈利能力相关财务指标的预测数据信息；与研究报告_目标价与评（C_RR_GoalPriceRate）表的 OID关联，... |
| 3 | AnalystOrder | 研究员顺序 | number(10) | N | 研究员顺序（AnalystOrder）：根据研报实际的署名顺序记录，顺序为从左到右或者由上往下。 |
| 4 | AnalystName | 研究员姓名 | varchar2(50) | N |  |
| 5 | AnalystID | 研究员编码 | number(10) | N | 研究员编码（AnalystID）：与从业人员信息表（C_RR_AnalystInfo）的从业人员编码（AnalystID）关联，得到研究员的基本信息。 |
| 6 | CertificateID | 证书编号 | varchar2(50) | N |  |
| 7 | UpdateTime | 更新时间 | date | N |  |
| 8 | JSID | JSID | number(19) | N |  |
| 9 | InsertTime | 发布时间 | date | Y |  |

---

## C_EX_Org_List — 机构信息表

**描述**: 本表收录市场上重要机构的基本资料情况，如证券公司、信托公司、保险公司等。

- 数据范围: 
- 更新频率: 日处理，不定时更新

**字段 (14)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | CompanyCode | 企业编号 | number(10) | N |  |
| 3 | ParentCompany | 所属公司 | number(10) | Y | 所属公司（ParentCompany）：与本表中的“企业编号（CompanyCode）”关联，如果存在两条数据的CompanyCode相同，则以ParentCompany=CompanyCode的那条数据为准，得到机构的基本信息。 |
| 4 | ListedCode | 上市公司代码 | number(10) | Y | 上市公司代码（ListedCode）：与“证券主表（SecuMain）”中的“公司代码（CompanyCode）”关联，得到相应的上市公司的交易代码、证券简称等信息。 |
| 5 | ChiName | 中文名称 | varchar2(100) | Y |  |
| 6 | ChiNameAbbr | 中文简称 | varchar2(100) | Y |  |
| 7 | EngName | 英文名称 | varchar2(100) | Y |  |
| 8 | EngNameAbbr | 英文简称 | varchar2(100) | Y |  |
| 9 | ChiSpelling | 拼音简称 | varchar2(100) | Y |  |
| 10 | EnterpriseType | 企业性质 | number(10) | Y | 企业性质(EnterpriseType)与(CT_SystemConst)表中的DM字段关联，令LB = 1133，得到企业性质的具体描述：100-内资企业，110-国有企业，120-集体企业，130-股份合作企业，140-联营企业，... |
| 11 | CompanyType | 企业类别 | number(10) | Y | 企业类别(CompanyType)与(CT_SystemConst)表中的DM字段关联，令LB = 1222，得到企业类别的具体描述：1110-综合类券商，1130-经纪类券商，1140-证券分公司，1150-证券营业部，1190-其... |
| 12 | IfExisted | 是否存在 | number(10) | Y | 是否存在（IfExisted），该字段采用固定常量：1-有，0-无。 |
| 13 | UpdateTime | 更新时间 | date | Y |  |
| 14 | JSID | JSID | number(19) | Y |  |

**常量关联**:

- `EnterpriseType`: 企业性质(EnterpriseType)与(CT_SystemConst)表中的DM字段关联，令LB = 1133，得到企业性质的具体描述：100-内资企业，110-国有企业，120-集体企业，130-股份合作企业，140-联营企业，141-国有联营企业，142-集体联营企业，143-国有与集体联营企业，149-其他联营企业，150-有限责任公司，151-国有独资有限责任公司，159-其他有限责任
- `CompanyType`: 企业类别(CompanyType)与(CT_SystemConst)表中的DM字段关联，令LB = 1222，得到企业类别的具体描述：1110-综合类券商，1130-经纪类券商，1140-证券分公司，1150-证券营业部，1190-其他证券公司，1199-证券交易所，1300-信托投资公司，1301-信托担保人，1510-证券咨询公司，2100-基金管理公司，2101-证券投资基金，2110-基金

---

## C_LC_PerAward — 研究员荣誉表

**描述**: 1.本表收录具有影响力的机构或媒体对研究员每年的评比情况，包括获奖研究员的姓名、人员编码、获奖时证书编号、评奖单位、奖项及研究方向等信息。
2.数据范围：2005年至今

- 数据范围: 
- 更新频率: 不定时更新

**字段 (19)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | OrgAwardID | 机构荣誉ID | number(19) | N | 机构荣誉ID（OrgAwardID）：与机构荣誉表（C_LC_OrgAward）的ID字段关联，得到机构荣誉相关信息数据。 |
| 3 | InfoPublDate | 信息发布日期 | date | N |  |
| 4 | InfoSource | 信息来源 | varchar2(100) | N |  |
| 5 | AwardUnit | 评奖单位编号 | number(10) | N | 评奖单位编号（AwardUnit）：与“机构基本资料（LC_InstiArchive）”中的“企业编号（CompanyCode）”关联，得到得到评奖单位的具体描述。 |
| 6 | AwardAnnual | 获奖年度 | date | N |  |
| 7 | Awards | 奖项编号 | number(10) | N | 奖项编号（Awards）”与“系统常量表（CT_SystemConst）”中的“代码（DM）”关联，令“LB=1953”， 得到奖项的具体描述。 |
| 8 | AwardDes | 奖项 | varchar2(100) | N |  |
| 9 | ResearchDes | 研究方向 | varchar2(100) | Y |  |
| 10 | ResearchCode | 研究方向编号 | number(10) | Y | 研究方向编号（CategoryCode）：与“系统常量表（CT_SystemConst）”中的“代码（DM）”关联，令“LB=1952”， 得到研究方向的具体描述。 |
| 11 | Ranking | 名次 | number(10) | Y |  |
| 12 | OrgName | 所属机构名称 | varchar2(100) | N |  |
| 13 | OrgID | 获奖机构编号 | number(10) | N | 获奖机构编号（OrgID）：与“机构基本资料（LC_InstiArchive）”中的“企业编号（CompanyCode）”关联，得到机构名称的具体描述。 |
| 14 | TeamName | 获奖团队 | varchar2(200) | N |  |
| 15 | PersonRanking | 获奖人员排序 | number(10) | N |  |
| 16 | AnalystsName | 获奖人员姓名 | varchar2(100) | N |  |
| 17 | AnalystsCode | 获奖人员编码 | number(10) | N | 获奖人员编码（AnalystsCode）：与“从业人员信息表 （C_RR_AnalystInfo） ”中的“从业人员编码（AnalystID）”关联，得到从业人员的详细信息。 |
| 18 | UpdateTime | 更新时间 | date | Y |  |
| 19 | JSID | JSID | number(19) | Y |  |

**常量关联**:

- `Awards`: 奖项编号（Awards）”与“系统常量表（CT_SystemConst）”中的“代码（DM）”关联，令“LB=1953”， 得到奖项的具体描述。
- `ResearchCode`: 研究方向编号（CategoryCode）：与“系统常量表（CT_SystemConst）”中的“代码（DM）”关联，令“LB=1952”， 得到研究方向的具体描述。

---

## C_EX_ProForStat — 股票盈利综合预测表(新)

**描述**: 1.本表中，各指标所取得样本仅覆盖“截止日期”向前推3个月内每个预测机构对该个股的最新一条预测评级记录。
2.当预测年度层级=t时，代表公司最近已披露年报的报告期的下一年度，即第一个预测报告年度，依次类推，t+1指第二个预测报告年度，t+2指第三个预测报告年度。各预测期的样本数量不一定一样。
3.考虑到部分研究报告除每股收益外其他预测指标存在缺失情况及研报撰写日期与数据统计日期之间存在股本变动的风险，为减小预测数据误差，每股收益、净利润、每股净资产、市盈率、市净率等指标均为在每股收益或净资产收益率的基础上经计算得来。
4.本表仅涵盖A股。
5.数据范围：2005年至今

- 数据范围: 
- 更新频率: 日更新

**字段 (67)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | InnerCode | 证券内部编码 | number(10) | N | 证券内部编码（InnerCode）：与“证券主表（SecuMain）”中的“证券内部编码（InnerCode）”关联，得到证券的交易代码、简称等。 |
| 3 | EndDate | 截止日期 | date | N |  |
| 4 | WritingDate | 最新报告撰写日期 | date | N |  |
| 5 | ForecastYear | 预测年度 | date | N |  |
| 6 | ForeYearLevel | 预测年度层级 | varchar2(10) | N | 预测年度层级（ForeYearLevel）：当为t时，代表公司最近已披露年报的报告期的下一年度，即第一个预测报告年度，依次类推，t+1指第二个预测报告年度，t+2指第三个预测报告年度。比如X公司已经披露的最新年报是2015年年报，则t... |
| 7 |  | 预测EPS |  | N |  |
| 8 | EPSInstNumber | 预测EPS的机构家数 | number(10) | Y |  |
| 9 | EPSAvg | 预测EPS平均值(元/股) | number(19,4) | Y | 预测EPS平均值(元)（EPSAvg）：由“截止日期”所得样本的“t年预测净利润均值”除以“截止日期”公司总股本得到，EPS依据股本进行调整。其中：预测净利润＝预测EPS（原始值）*预测日总股本；预测日总股本是指该预测的预测当日上市公... |
| 10 | EPSAvgAdj | 预测EPS平均值变动方向 | number(10) | Y | 预测EPS平均值变动方向(EPSAvgAdj)与(CT_SystemConst)表中的DM字段关联，令LB = 1487，得到预测EPS平均值变动方向的具体描述：1-上调，2-维持，3-下调，4-首次。 |
| 11 | EPSMax | 预测EPS最大值(元/股) | number(19,4) | Y | 预测EPS最大值(元)（EPSMax）：所有机构当前对该股预测EPS(调整后)中的最高值，EPS依据股本进行调整。 |
| 12 | EPSMin | 预测EPS最小值(元/股) | number(19,4) | Y | 预测EPS最小值(元)（EPSMin）：所有机构当前对该股预测EPS(调整后)中的最低值，EPS依据股本进行调整。 |
| 13 | EPSMedian | 预测EPS中值(元/股) | number(19,4) | Y |  |
| 14 | EPSStanDeviation | 预测EPS标准差 | float | Y |  |
| 15 |  | 预测净利润 |  | N |  |
| 16 | NPInstNumber | 预测净利润的机构家数 | number(10) | Y |  |
| 17 | NPAvg | 预测净利润平均值(元) | number(19,4) | Y | 预测净利润平均值(元)（NPAvg）：“截止日期”前推3个月内，全市场对该股预测净利润（所有机构取最新一条记录）算术平均值。其中：预测净利润＝预测EPS*预测日总股本；预测日总股本是指该预测的预测当日，该上市公司的总股本数。 |
| 18 | NPYOY | 预测净利润增长率(%) | number(18,6) | Y |  |
| 19 | NPMedian | 预测净利润中值(元) | number(19,4) | Y |  |
| 20 | NPMax | 预测净利润最大值(元) | number(19,4) | Y |  |
| 21 | NPMin | 预测净利润最小值(元) | number(19,4) | Y |  |
| 22 | NPStanDeviation | 预测净利润标准差 | float | Y |  |
| 23 | FNPDivarication | 预测收益分歧 | number(18,6) | Y | 预测收益分歧（FNPDivarication）=预测净利润标准差/预测净利润算术平均值*100； 有5个或者以上样本数据的个股才计算该指标，否则为空值。 |
| 24 |  | 预测净资产收益率 |  | N |  |
| 25 | ROEInstNumber | 预测净资产收益率的机构家数 | number(10) | Y |  |
| 26 | ROEAvg | 预测净资产收益率平均值(%) | number(18,10) | Y |  |
| 27 | ROEMedian | 预测净资产收益率中值(%) | number(18,10) | Y |  |
| 28 | ROEMax | 预测净资产收益率最大值(%) | number(18,10) | Y |  |
| 29 | ROEMin | 预测净资产收益率最小值(%) | number(18,10) | Y |  |
| 30 | ROEStanDeviation | 预测净资产收益率标准差 | float | Y |  |
| 31 |  | 预测每股净资产 |  | N |  |
| 32 | NAPSInstNumber | 预测每股净资产的机构家数 | number(10) | Y |  |
| 33 | NAPSAvg | 预测每股净资产平均值(元/股) | number(19,4) | Y | 预测每股净资产平均值(元/股)（NAPSAvg）：由“截止日期”所得样本的“预测净资产均值”除以“截止日期”公司总股本得到。“预测净资产均值”由“预测净利润/预测净资产收益率”算术平均值得到。 |
| 34 | NAPSMedian | 预测每股净资产中值(元/股) | number(19,4) | Y |  |
| 35 | NAPSMax | 预测每股净资产最大值(元/股) | number(19,4) | Y |  |
| 36 | NAPSMin | 预测每股净资产最小值(元/股) | number(19,4) | Y |  |
| 37 | NAPSStanDeviation | 预测每股净资产标准差 | float | Y |  |
| 38 |  | 预测市盈率 |  | N |  |
| 39 | FPEInstNumber | 预测市盈率的机构家数 | number(10) | Y |  |
| 40 | FPEAvg | 预测市盈率平均值 | number(18,6) | Y | 预测市盈率平均值（FPE）=总市值/预测净利润的平均值，其中：总市值＝上市公司A股价格×上市公司总股本，这里将公司所有股本当作A股来处理。预测净利润=预测每股收益×预测报告撰写日期最近的总股本。 |
| 41 | FPEMedian | 预测市盈率中值 | number(18,10) | Y |  |
| 42 | FPEMax | 预测市盈率最大值 | number(18,10) | Y |  |
| 43 | FPEMin | 预测市盈率最小值 | number(18,10) | Y |  |
| 44 | FPEStanDeviation | 预测市盈率标准差 | float | Y |  |
| 45 |  | 预测市净率 |  | N |  |
| 46 | PBInstNumber | 预测市净率机构家数 | number(10) | Y |  |
| 47 | PBAvg | 预测市净率平均值 | number(18,10) | Y | 预测市净率平均值（PBAvg）=总市值/（预测净利润/预测净资产收益率）的平均值，其中：总市值＝上市公司A股最新收盘价*最新股本，这里将公司所有股本当作A股来处理。预测净利润=预测每股收益×预测报告撰写日期最近的总股本。 |
| 48 | PBMedian | 预测市净率中值 | number(18,10) | Y |  |
| 49 | PBMax | 预测市净率最大值 | number(18,10) | Y |  |
| 50 | PBMin | 预测市净率最小值 | number(18,10) | Y |  |
| 51 | PBStanDeviation | 预测市净率标准差 | float | Y |  |
| 52 |  | 预测营业收入 |  | N |  |
| 53 | MIInstNumber | 预测营业收入的机构家数 | number(10) | Y |  |
| 54 | MainIncomeAvg | 预测营业收入平均值(万元) | number(19,4) | Y | 预测营业收入平均值(元)（MainIncomeAvg）：由“截止日期”所得样本的“预测营业收入”算术平均值得到。 |
| 55 | MainIncomeYOY | 预测营业收入增长率(%) | number(18,6) | Y |  |
| 56 | MainIncomeMid | 预测营业收入中值(万元) | number(19,4) | Y |  |
| 57 | MIMax | 预测营业收入最大值(万元) | number(19,4) | Y |  |
| 58 | MIMin | 预测营业收入最小值(万元) | number(19,4) | Y |  |
| 59 | MIStanDeviation | 预测营业收入标准差 | float | Y |  |
| 60 |  | 预测收益增长率 |  | N |  |
| 61 | IncomeGR | 预测收益增长率(%) | number(18,6) | Y | 预测收益增长率（%）（IncomeGR）：当最近年末报告期实际净利润>=0时，预测收益增长率=(预测年度预测净利润平均值/最近年末报告期实际净利润－1)*100；当最近年末报告期实际净利润<0时， 预测收益增长率=[1-(预测年度预测... |
| 62 | IncomeCumuGR | 预测收益复合增长率(%) | number(18,6) | Y | 预测收益复合增长率（%）（IncomeCumuGR）：当最近年末报告期实际净利润>=0， 且预测年度净利润均值>=0时，n年预测收益复合增长率=[（预测年度预测净利润平均值/最近年末报告期实际净利润）^(1/n)-1]×100； 当最... |
| 63 |  | 其他预测指标 |  | N |  |
| 64 | PEG | 预测PEG | number(18,6) | Y | 预测PEG（PEG)=市盈率/预测收益复合增长率，这里的市盈率取EndDate当天收盘价/预测EPS均值。 |
| 65 | InsertTime | 发布时间 | date | Y |  |
| 66 | UpdateTime | 更新时间 | date | Y |  |
| 67 | JSID | JSID | number(19) | Y |  |

**常量关联**:

- `EPSAvgAdj`: 预测EPS平均值变动方向(EPSAvgAdj)与(CT_SystemConst)表中的DM字段关联，令LB = 1487，得到预测EPS平均值变动方向的具体描述：1-上调，2-维持，3-下调，4-首次。

---

## C_EX_TargetPrice — 个股目标价

**描述**: 1.本表主要统计各研究机构对个股目标价格的预测信息，同时包含聚源计算的除权后目标价的统计信息。
2.数据范围：2006年4月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (26)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；每日计算一次。 |
| 3 | InnerCode | 证券代码 | number(10) | N | 证券代码（InnerCode）：与“证券主表（SecuMain）”中的“证券内部编码（InnerCode）”关联，得到证券的交易代码、简称等。 |
| 4 | StatisPeriod | 统计周期时间间隔 | number(10) | N |  |
| 5 | StatisType | 统计周期:日,周,月,年 | varchar2(2) | N | 统计周期（StatisType）：d-日，m-月，y-年；暂仅支持统计周期为d，且间隔为30、60、90、180的查询维度。 |
| 6 | SecuCode | 证券代码 | varchar2(10) | Y |  |
| 7 | SecuAbbr | 证券简称 | varchar2(20) | Y |  |
| 8 | TargetPriceAvg | 平均目标价(元) | number(18,4) | Y |  |
| 9 | ExTarPriAvg | 平均目标价(除权后)(元) | number(18,4) | Y |  |
| 10 | TargetPriceMax | 最高目标价(元) | number(18,4) | Y |  |
| 11 | ExTarPriMax | 最高目标价(除权后)(元) | number(18,4) | Y |  |
| 12 | TargetPriceMin | 最低目标价(元) | number(18,4) | Y |  |
| 13 | ExTarPriMin | 最低目标价(除权后)(元) | number(18,4) | Y |  |
| 14 | TargetPriceMedian | 中位数目标价(元) | number(18,4) | Y |  |
| 15 | ExTarPriMedian | 中位数目标价(除权后)(元) | number(18,4) | Y |  |
| 16 | TargetPriceSD | 目标价标准差 | number(18,4) | Y |  |
| 17 | ExTarPriSD | 目标价标准差(除权后) | number(18,4) | Y |  |
| 18 | NTargetPrice | 目标价次数 | number(10) | Y |  |
| 19 | NOrgTargetPrice | 目标价机构数 | number(10) | Y |  |
| 20 | NResearcher | 目标价研究员数 | number(10) | Y |  |
| 21 | RemovetheMaxandMin | 去除最高最低平均目标价(元) | number(18,4) | Y |  |
| 22 | ExReMaxandMin | 去除最高最低平均目标价(除权后)(元) | number(18,4) | Y |  |
| 23 | CalDate | 计算日期 | date | N |  |
| 24 | UpdateTime | 修改时间 | date | Y |  |
| 25 | JSID | JSID | number(19) | Y |  |
| 26 | InsertTime | 发布时间 | date | Y |  |

---

## C_EX_DataStock — 个股盈利预测

**描述**: 1.本表统计对象为各研究机构发布的股票盈利预测相关指标，各指标数值忠于研报原文披露；目前仅涵盖A股。
2.数据范围：2005年1月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (116)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；如果没有限定，则默认为当前日期。 |
| 3 | InnerCode | 证券内码 | number(10) | N | 证券内码（InnerCode）：与“证券主表（SecuMain）”中的“证券内部编码（InnerCode）”关联，得到证券的交易代码、简称等。 |
| 4 | StatisPeriod | 统计周期时间间隔 | number(10) | N |  |
| 5 | StatisType | 统计周期单位 | varchar2(2) | N | 统计周期（StatisType）：d-日，m-月，y-年；暂仅支持统计周期为d，且间隔为30、60、90、180的查询维度。 |
| 6 | CalDate | 计算日期 | date | N |  |
| 7 | ForecastYear | 预测年度 | number(10) | N | 预测年度（ForecastYear）：财务预测指标所对应的年份，格式为“yyyy”。 |
| 8 | SecuCode | 股票代码 | varchar2(10) | Y |  |
| 9 | SecuAbbr | 股票简称 | varchar2(20) | Y |  |
| 10 | EPSMin | 每股收益最小值(元/股) | number(18,4) | Y |  |
| 11 | EPSMax | 每股收益最大值(元/股) | number(18,4) | Y |  |
| 12 | EPSAvg | 每股收益平均值(元/股) | number(18,4) | Y |  |
| 13 | EPSMed | 每股收益中值(元/股) | number(18,4) | Y |  |
| 14 | EPSSD | 每股收益标准差 | number(18,4) | Y |  |
| 15 | BPSMin | 每股净资产最小值(元/股) | number(18,4) | Y |  |
| 16 | BPSMax | 每股净资产最大值(元/股) | number(18,4) | Y |  |
| 17 | BPSAvg | 每股净资产平均值(元/股) | number(18,4) | Y |  |
| 18 | BPSMed | 每股净资产中值(元/股) | number(18,4) | Y |  |
| 19 | BPSSD | 每股净资产标准差 | number(18,4) | Y |  |
| 20 | OCFPSMin | 每股现金流最小值(元/股) | number(18,4) | Y |  |
| 21 | OCFPSMax | 每股现金流最大值(元/股) | number(18,4) | Y |  |
| 22 | OCFPSAvg | 每股现金流平均值(元/股) | number(18,4) | Y |  |
| 23 | OCFPSMed | 每股现金流中值(元/股) | number(18,4) | Y |  |
| 24 | OCFPSSD | 每股现金流标准差 | number(18,4) | Y |  |
| 25 | DPSMin | 每股股利最小值(元/股) | number(18,4) | Y |  |
| 26 | DPSMax | 每股股利最大值(元/股) | number(18,4) | Y |  |
| 27 | DPSAvg | 每股股利平均值(元/股) | number(18,4) | Y |  |
| 28 | DPSMed | 每股股利中值(元/股) | number(18,4) | Y |  |
| 29 | DPSSD | 每股股利标准差 | number(18,4) | Y |  |
| 30 | OpIncomeMin | 营业收入最小值(万元) | number(18,4) | Y |  |
| 31 | OpIncomeMax | 营业收入最大值(万元) | number(18,4) | Y |  |
| 32 | OpIncomeAvg | 营业收入平均值(万元) | number(18,4) | Y |  |
| 33 | OpIncomeMed | 营业收入中值(万元) | number(18,4) | Y |  |
| 34 | OpIncomeSD | 营业收入标准差 | number(18,4) | Y |  |
| 35 | OpCostMin | 营业成本最小值(万元) | number(18,4) | Y |  |
| 36 | OpCostMax | 营业成本最大值(万元) | number(18,4) | Y |  |
| 37 | OpCostAvg | 营业成本平均值(万元) | number(18,4) | Y |  |
| 38 | OpCostMed | 营业成本中值(万元) | number(18,4) | Y |  |
| 39 | OpCostSD | 营业成本标准差 | number(18,4) | Y |  |
| 40 | OpProfitMin | 营业利润最小值(万元) | number(18,4) | Y |  |
| 41 | OpProfitMax | 营业利润最大值(万元) | number(18,4) | Y |  |
| 42 | OpProfitAvg | 营业利润平均值(万元) | number(18,4) | Y |  |
| 43 | OpProfitMed | 营业利润中值(万元) | number(18,4) | Y |  |
| 44 | OpProfitSD | 营业利润标准差 | number(18,4) | Y |  |
| 45 | TotalProfitMin | 利润总额最小值(万元) | number(18,4) | Y |  |
| 46 | TotalProfitMax | 利润总额最大值(万元) | number(18,4) | Y |  |
| 47 | TotalProfitAvg | 利润总额平均值(万元) | number(18,4) | Y |  |
| 48 | TotalProfitMed | 利润总额中值(万元) | number(18,4) | Y |  |
| 49 | TotalProfitSD | 利润总额标准差 | number(18,4) | Y |  |
| 50 | NetProfitMin | 净利润最小值(万元) | number(18,4) | Y |  |
| 51 | NetProfitMax | 净利润最大值(万元) | number(18,4) | Y |  |
| 52 | NetProfitAvg | 净利润平均值(万元) | number(18,4) | Y |  |
| 53 | NetProfitMed | 净利润中值(万元) | number(18,4) | Y |  |
| 54 | NetProfitSD | 净利润标准差 | number(18,4) | Y |  |
| 55 | PNetProfitMin | 归属于母公司净利润最小值(万元) | number(18,4) | Y |  |
| 56 | PNetProfitMax | 归属于母公司净利润最大值(万元) | number(18,4) | Y |  |
| 57 | PNetProfitAvg | 归属于母公司净利润平均值(万元) | number(18,4) | Y |  |
| 58 | PNetProfitMed | 归属于母公司净利润中值(万元) | number(18,4) | Y |  |
| 59 | PNetProfitSD | 归属于母公司净利润标准差 | number(18,4) | Y |  |
| 60 | EBITMin | 息税前利润最小值(万元) | number(18,4) | Y |  |
| 61 | EBITMax | 息税前利润最大值(万元) | number(18,4) | Y |  |
| 62 | EBITAvg | 息税前利润平均值(万元) | number(18,4) | Y |  |
| 63 | EBITMed | 息税前利润中值(万元) | number(18,4) | Y |  |
| 64 | EBITSD | 息税前利润标准差 | number(18,4) | Y |  |
| 65 | EBITDAMin | 息税及折旧摊销前利润最小值(万元) | number(18,4) | Y |  |
| 66 | EBITDAMax | 息税及折旧摊销前利润最大值(万元) | number(18,4) | Y |  |
| 67 | EBITDAAvg | 息税及折旧摊销前利润平均值(万元) | number(18,4) | Y |  |
| 68 | EBITDAMed | 息税及折旧摊销前利润中值(万元) | number(18,4) | Y |  |
| 69 | EBITDASD | 息税及折旧摊销前利润标准差 | number(18,4) | Y |  |
| 70 | ROEMin | 净资产收益率最小值(%) | number(18,4) | Y |  |
| 71 | ROEMax | 净资产收益率最大值(%) | number(18,4) | Y |  |
| 72 | ROEAvg | 净资产收益率平均值(%) | number(18,4) | Y |  |
| 73 | ROEMed | 净资产收益率中值(%) | number(18,4) | Y |  |
| 74 | ROESD | 净资产收益率标准差 | number(18,4) | Y |  |
| 75 | ROAMin | 总资产收益率最小值(%) | number(18,4) | Y |  |
| 76 | ROAMax | 总资产收益率最大值(%) | number(18,4) | Y |  |
| 77 | ROAAvg | 总资产收益率平均值(%) | number(18,4) | Y |  |
| 78 | ROAMed | 总资产收益率中值(%) | number(18,4) | Y |  |
| 79 | ROASD | 总资产收益率标准差 | number(18,4) | Y |  |
| 80 | ROICMin | 投资回报率最小值(%) | number(18,4) | Y |  |
| 81 | ROICMax | 投资回报率最大值(%) | number(18,4) | Y |  |
| 82 | ROICAvg | 投资回报率平均值(%) | number(18,4) | Y |  |
| 83 | ROICMed | 投资回报率中值(%) | number(18,4) | Y |  |
| 84 | ROICSD | 投资回报率标准差 | number(18,4) | Y |  |
| 85 | GrossProfitRateMin | 毛利率最小值(%) | number(18,4) | Y |  |
| 86 | GrossProfitRateMax | 毛利率最大值(%) | number(18,4) | Y |  |
| 87 | GrossProfitRateAvg | 毛利率平均值(%) | number(18,4) | Y |  |
| 88 | GrossProfitRateMed | 毛利率中值(%) | number(18,4) | Y |  |
| 89 | GrossProfitRateSD | 毛利率标准差 | number(18,4) | Y |  |
| 90 | PEMin | 市盈率最小值 | number(18,4) | Y |  |
| 91 | PEMax | 市盈率最大值 | number(18,4) | Y |  |
| 92 | PEAvg | 市盈率平均值 | number(18,4) | Y |  |
| 93 | PEMed | 市盈率中值 | number(18,4) | Y |  |
| 94 | PESD | 市盈率标准差 | number(18,4) | Y |  |
| 95 | PBMin | 市净率最小值 | number(18,4) | Y |  |
| 96 | PBMax | 市净率最大值 | number(18,4) | Y |  |
| 97 | PBAvg | 市净率平均值 | number(18,4) | Y |  |
| 98 | PBMed | 市净率中值 | number(18,4) | Y |  |
| 99 | PBSD | 市净率标准差 | number(18,4) | Y |  |
| 100 | PSMin | 市售率最小值 | number(18,4) | Y |  |
| 101 | PSMax | 市售率最大值 | number(18,4) | Y |  |
| 102 | PSAvg | 市售率平均值 | number(18,4) | Y |  |
| 103 | PSMed | 市售率中值 | number(18,4) | Y |  |
| 104 | PSSD | 市售率标准差 | number(18,4) | Y |  |
| 105 | EVMin | 企业价值倍数最小值 | number(18,4) | Y |  |
| 106 | EVMax | 企业价值倍数最大值 | number(18,4) | Y |  |
| 107 | EVAvg | 企业价值倍数平均值 | number(18,4) | Y |  |
| 108 | EVMed | 企业价值倍数中值 | number(18,4) | Y |  |
| 109 | EVSD | 企业价值倍数标准差 | number(18,4) | Y |  |
| 110 | DividenRatioMin | 股息率最小值 | number(18,4) | Y |  |
| 111 | DividenRatioMax | 股息率最大值 | number(18,4) | Y |  |
| 112 | DividenRatioAvg | 股息率平均值 | number(18,4) | Y |  |
| 113 | DividenRatioMed | 股息率中值 | number(18,4) | Y |  |
| 114 | DividenRatioSD | 股息率标准差 | number(18,4) | Y |  |
| 115 | UpdateTime | 更新时间 | date | Y |  |
| 116 | JSID | JSID | number(19) | Y |  |

---

## C_EX_Industry — 行业评级

**描述**: 1.本表统计一段周期内各研究机构对不同行业的评级情况。
2.数据范围：2005年4月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (19)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；每日计算一次。 |
| 3 | Industry | 行业代码 | number(10) | N | 行业代码（Industry）：与JYDB“行业类别表（CT_IndustryType）”中“行业编码(IndustryNum)”相关联，得到所属行业的具体描述。 |
| 4 | IndustryName | 行业名称 | varchar2(50) | Y | 行业名称(IndustryName)：与JYDB“行业类别表（CT_IndustryType）”中“行业名称(IndustryName)”相关联，限定行业分类标准为申万行业，可以得到申万行业的具体级别和描述。 |
| 5 | StatisPeriod | 统计周期时间间隔 | number(10) | N |  |
| 6 | StatisType | 统计周期单位 | varchar2(2) | N | 统计周期（StatisType）：d-日，m-月，y-年；暂仅支持统计周期为d，且间隔为30、60、90、180的查询维度。 |
| 7 | AddNum | 最新增持机构家数 | number(10) | Y |  |
| 8 | NeutralNum | 最新中性机构家数 | number(10) | Y |  |
| 9 | ReduceNum | 最新减持机构家数 | number(10) | Y |  |
| 10 | RatingOrgNum | 评级机构数 | number(10) | Y |  |
| 11 | RatingReportNum | 评级研报总数 | number(10) | Y |  |
| 12 | RatingResearchNum | 评级研究员数 | number(10) | Y |  |
| 13 | RatingAdd | 评级提高次数 | number(10) | Y |  |
| 14 | RatingRetain | 评级维持次数 | number(10) | Y |  |
| 15 | RatingReduce | 评级降低次数 | number(10) | Y |  |
| 16 | LatestRatingDate | 最近评级日期 | date | Y |  |
| 17 | CalDate | 计算日期 | date | N |  |
| 18 | UpdateTime | 更新日期 | date | Y |  |
| 19 | JSID | JSID | number(19) | Y |  |

---

## C_EX_StockNetProfit — 个股归属母公司股东净利润

**描述**: 1.本表记录研究报告中个股预测<归属于母公司净利润>指标的衍生统计计算；
2.目前仅涵盖A股和B股，起始计算日期为2005-02-01，统计周期暂只支持d-日，周期间隔为30,60,90,180。
3.数据范围：2005年2月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (29)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；每日计算一次。 |
| 3 | InnerCode | 证券内码 | number(10) | N | 证券内码（InnerCode）：与“证券主表（SecuMain）”中的“证券内部编码（InnerCode）”关联，得到证券的交易代码、简称等。 |
| 4 | StatisPeriod | 统计周期时间间隔 | number(10) | N |  |
| 5 | StatisType | 统计周期:日、周、月、年 | varchar2(2) | N | 统计周期（StatisType）：d-日，m-月，y-年；暂仅支持统计周期为d，且间隔为30、60、90、180的查询维度。 |
| 6 | CalDate | 计算日期 | date | N |  |
| 7 | SecuCode | 证券代码 | varchar2(10) | Y |  |
| 8 | SecuAbbr | 证券简称 | varchar2(20) | Y |  |
| 9 | ForecastYear | 预测年度 | number(10) | N | 预测年度（ForecastYear）：财务预测指标所对应的年份，格式为“yyyy”。 |
| 10 | CurrencyUnit | 货币单位 | number(10) | Y | 货币单位(CurrencyUnit)与(CT_SystemConst)表中的DM字段关联，令LB = 1068，得到货币单位的具体描述：1000-美元，1001-美分，1002-美元(次日)，1003-美元(同日)，1100-港元，1... |
| 11 | PNetProfitMin | 归属母公司利润最小值(万元) | number(18,4) | Y |  |
| 12 | PNetProfitMax | 归属母公司利润最大值(万元) | number(18,4) | Y |  |
| 13 | PNetProfitAvg | 归属母公司利润平均值(万元) | number(18,4) | Y |  |
| 14 | PNetProfitMed | 归属母公司利润中值(万元) | number(18,4) | Y |  |
| 15 | PNetProfitSD | 归属母公司利润标准差 | number(18,4) | Y |  |
| 16 | PNetProfitTimeWeighted | 归属母公司净利润时间加权值(万元) | number(18,4) | Y | 归属母公司净利润时间加权值（PNetProfitTimeWeighted）：以研报撰写日期为准，计算某支股票在指定周期和预测年度下，预测“归属于母公司净利润”的时间加权值。 注：研究报告的撰写日期距离截止日期越近，相应的归属于母公司净... |
| 17 | PNetProfitNoMaxMin | 归属母公司净利润去除最大最小值(万元) | number(18,4) | Y |  |
| 18 | RecentReport | 最近年报年份 | number(10) | Y |  |
| 19 | RecentNetProfit | 最近年报利润(万元) | number(18,4) | Y |  |
| 20 | PNetProfitCount | 归属于母公司净利润预测次数 | number(10) | Y |  |
| 21 | PNetProfitOrgCount | 归属母公司净利润预测机构个数 | number(10) | Y |  |
| 22 | PNetProfitResearchCount | 归属母公司净利润预测研究员个数 | number(10) | Y |  |
| 23 | PNetProfitAdd | 归属于母公司净利润调高次数 | number(10) | Y |  |
| 24 | PNetProfitReduce | 归属于母公司净利润调低次数 | number(10) | Y |  |
| 25 | PNetProfitFirst | 归属于母公司净利润首次预测数 | number(10) | Y |  |
| 26 | PNetProfitRate | 归属母公司净利润增长率 | number(18,4) | Y | 归属母公司净利润增长率（PNetProfitRate）：预测年度归属于母公司净利润的同比增长率，如果上一期的年报已经公布，则上一期年报采用实际值，本期年报无论是否公布，均采用预测值。 |
| 27 | NetAssetAvg | 净资产平均值(万元) | number(18,4) | Y | 净资产平均值（NetAssetAvg）=最新定期报告中“归属母公司所有者的权益”+（预测年度“归属于母公司所有者的净利润”-最新定期报告中“归属于母公司所有者的净利润”)+最新定期报告期至统计日期EndDate间的（增发A股导致的净资... |
| 28 | UpdateTime | 修改时间 | date | Y |  |
| 29 | JSID | JSID | number(19) | Y |  |

**常量关联**:

- `CurrencyUnit`: 货币单位(CurrencyUnit)与(CT_SystemConst)表中的DM字段关联，令LB = 1068，得到货币单位的具体描述：1000-美元，1001-美分，1002-美元(次日)，1003-美元(同日)，1100-港元，1110-印度卢比，1120-印度尼西亚卢比，1130-伊朗里亚尔，1140-波兰兹罗提，1150-匈牙利福林，1160-日本元，1161-欧洲日元(离岸)，1170-

---

## C_EX_Stock — 个股评级

**描述**: 1.本表统计一段周期内各研究机构对市场上流通股票的评级概况。
2.数据范围：2005年1月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (30)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；每日计算一次。 |
| 3 | InnerCode | 证券内码 | number(10) | N | 证券内码（InnerCode）：与“证券主表（SecuMain）”中的“证券内部编码（InnerCode）”关联，得到证券的交易代码、简称等。 |
| 4 | StatisPeriod | 统计周期时间间隔 | number(10) | N |  |
| 5 | StatisType | 统计周期 | varchar2(2) | Y | 统计周期（StatisType）：d-日，m-月，y-年；暂仅支持统计周期为d，且间隔为30、60、90、180的查询维度。 |
| 6 | SecuCode | 证券代码 | varchar2(10) | Y |  |
| 7 | SecuAbbr | 证券简称 | varchar2(20) | Y |  |
| 8 | BuyNum | 买入评级数量(次) | number(10) | Y |  |
| 9 | AddNum | 增持评级数量(次) | number(10) | Y |  |
| 10 | NeutralNum | 中性评级数量(次) | number(10) | Y |  |
| 11 | ReduceNum | 减持评级数量(次) | number(10) | Y |  |
| 12 | SellNum | 卖出评级数量(次) | number(10) | Y |  |
| 13 | StandardScore | 评级标准分 | number(8,3) | Y | 评级标准分（StandardScore）：所选周期内股票预测评级的标准得分（买入=1、增持=2、中性=3、减持=4、卖出=5）； 具体计算方法为：       [Σ(所选周期内预测评级为“买入”的研究报告)×1+Σ(所选周期内预测评级... |
| 14 | RatingNum | 评级总数量(次) | number(10) | Y |  |
| 15 | OrgBuy | 最新买入评级的机构数 | number(10) | Y |  |
| 16 | OrgAdd | 最新增持评级的机构数 | number(10) | Y |  |
| 17 | OrgNeutral | 最新中性评级的机构数 | number(10) | Y |  |
| 18 | OrgReduce | 最新减持评级的机构数 | number(10) | Y |  |
| 19 | OrgSell | 最新卖出评级的机构数 | number(10) | Y |  |
| 20 | RatingOrgNum | 评级机构总数 | number(10) | Y |  |
| 21 | RatingReNum | 评级研究员数 | number(10) | Y |  |
| 22 | RatingAdd | 评级提高次数 | number(10) | Y |  |
| 23 | RatingRetain | 评级维持次数 | number(10) | Y |  |
| 24 | RatingReduce | 评级调低次数 | number(10) | Y |  |
| 25 | RatingFirst | 区间首次评级次数 | number(10) | Y |  |
| 26 | LatestRatingDate | 最近评级日期 | date | Y |  |
| 27 | CalDate | 计算日期 | date | N |  |
| 28 | UpdateTime | 更新日期 | date | Y |  |
| 29 | JSID | JSID | number(19) | Y |  |
| 30 | InsertTime | 发布时间 | date | Y |  |

---

## C_EX_PlateGrade — 板块评级

**描述**: 1.本表统计一段周期内各研究机构对不同板块下个股的评级概况。
2.数据范围：2005年12月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (22)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；每日计算一次。 |
| 3 | PlateCode | 板块代码 | number(10) | N |  |
| 4 | PlateName | 板块名称 | varchar2(50) | Y |  |
| 5 | StatisPeriod | 统计时间间隔 | number(10) | N |  |
| 6 | StatisType | 统计周期单位 | varchar2(2) | N | 统计周期单位（StatisType）：d-日，m-月，y-年；暂仅支持统计周期为d，且间隔为30、60、90、180的查询维度。 |
| 7 | BuyStockNum | 买入个股数 | number(10) | Y |  |
| 8 | AddStockNum | 增持个股数 | number(10) | Y |  |
| 9 | NeutralStockNum | 中性个股数 | number(10) | Y |  |
| 10 | ReduceStockNum | 减持个股数 | number(10) | Y |  |
| 11 | SellStockNum | 卖出个股数 | number(10) | Y |  |
| 12 | RatingPlateNum | 板块评级总数 | number(10) | Y |  |
| 13 | RatingStockNum | 评级个股总数 | number(10) | Y |  |
| 14 | RatingStdScore | 算术评级标准分 | number(18,4) | Y |  |
| 15 | RatingMedianScore | 中位数评级标准分 | number(18,4) | Y |  |
| 16 | RatingScoreSD | 评级标准分标准差 | number(18,4) | Y |  |
| 17 | RatingOrgNum | 评级机构数 | number(10) | Y |  |
| 18 | RatingResearcherNum | 评级研究员数 | number(10) | Y |  |
| 19 | PlateStockNum | 板块股票总数 | number(10) | Y |  |
| 20 | CalDate | 计算日期 | date | N |  |
| 21 | UpdateTime | 更新日期 | date | Y |  |
| 22 | JSID | JSID | number(19) | Y |  |

---

## C_EX_DataStockDerivative — 核心衍生指标

**描述**: 1.本表主要对核心盈利预测指标如每股收益、市盈率等指标进行统计计算。
2.数据范围：2005年2月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (20)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | InnerCode | 证券内码 | number(10) | Y | 证券内码（InnerCode）：与“证券主表（SecuMain）”中的“证券内部编码（InnerCode）”关联，得到证券的交易代码、简称等。 |
| 3 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；每日计算一次。 |
| 4 | StatisPeriod | 统计周期时间间隔 | number(10) | N |  |
| 5 | StatisType | 统计周期:日、周、月、年 | varchar2(2) | N | 统计周期（StatisType）：d-日，m-月，y-年；暂仅支持统计周期为d，且间隔为30、60、90、180的查询维度。 |
| 6 | ForecastYear | 预测年度 | number(10) | N | 预测年度（ForecastYear）：财务预测指标所对应的年份，格式为“yyyy”。 |
| 7 | SecuCode | 证券代码 | varchar2(10) | Y |  |
| 8 | SecuAbbr | 证券简称 | varchar2(20) | Y |  |
| 9 | CalDate | 计算日期 | date | N |  |
| 10 | EPS | 每股收益 | number(18,4) | Y | 每股收益（EPS）：某支股票在所选周期内指定预测年度的预测归属于母公司净利润平均值/统计日期总股本。 |
| 11 | EPS_FORWARD12M | 每股收益(FORWARD12M) | number(18,4) | Y | 每股收益(FORWARD 12M)（EPS_FORWARD12M）：某支股票在所选周期内对未来12个月的归属于母公司净利润预测平均值/统计日期总股本。 计算方法： 1、计算表<研究报告-盈利预测C_RR_ProfitForecast>... |
| 12 | PE | 市盈率 | number(18,4) | Y | 市盈率（PE）：某支股票在所选周期内指定预测年度的预测市盈率,计算公式为统计日期收盘价/预测每股收益平均值。 |
| 13 | PE_FORWARD12M | 市盈率(FORWARD12M) | number(18,4) | Y | 市盈率(FORWARD 12M)（PE_FORWARD12M）：某支股票在所选周期内未来12个月的预测市盈率,计算公式为统计日期收盘价/未来12个月预测每股收益平均值。计算方法参考注6。 |
| 14 | BPS | 每股净资产 | number(18,4) | Y | 每股净资产（BPS）：某支股票在所选周期内预测年度末的每股净资产，计算公式为净资产平均值/统计日期总股本。 |
| 15 | PB | 市净率 | number(18,4) | Y | 市净率（PB）：某支股票在所选周期内预测年度末的市净率，计算公式为统计日期收盘价/每股净资产。 |
| 16 | PEG | PEG | number(18,4) | Y | PEG：某支股票在所选周期内指定预测年度的预测PEG,计算公式为统计日期预测年度市盈率/预测年度每股收益两年复合增长率。 |
| 17 | ROE | 净资产收益率 | number(18,4) | Y | 净资产收益率（ROE）：某支股票在所选周期内指定预测年度末的净资产收益率，计算公式为ROE= 预测年度归属于母公司所有者净利润/ 预测年度归属于母公司股东权益合计。 |
| 18 | PS | 市销率 | number(18,4) | Y | 市销率（PS）：某支股票在所选周期内指定预测年度的预测市销率,计算公式为截止日期总市值/预测营业收入平均值。 |
| 19 | UpdateTime | 更新时间 | date | Y |  |
| 20 | JSID | JSID | number(19) | Y |  |

---

## C_EX_ExceedStock — 超预期股票

**描述**: 1.本表主要统计实际表现超过研报预期的股票，并通过三种口径计算超预期幅度。
2.数据范围：2006年1月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (20)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；代表预测数据取值的截止日期，而非报表的有效截止日期 |
| 3 | InnerCode | 证券内码 | number(10) | N | 证券内码（InnerCode）：与“证券主表（SecuMain）”中的“证券内部编码（InnerCode）”关联，得到证券的交易代码、简称等。 |
| 4 | ForecastYear | 预测年度 | number(10) | N | 预测年度（ForecastYear）：财务预测指标所对应的年份，格式为“yyyy”。 |
| 5 | StatisPeriod | 统计周期时间间隔 | number(10) | N | 统计周期时间间隔（StatisPeriod）：预测数据的统计周期长度，目前仅有间隔为30、60、90、180的查询维度 |
| 6 | StatisType | 统计周期:日、周、月、年 | varchar2(2) | N | 统计周期（StatisType）：d-日，m-月，y-年；目前仅支持统计周期为d |
| 7 | SecuCode | 证券代码 | varchar2(10) | Y |  |
| 8 | SecuAbbr | 证券简称 | varchar2(20) | Y |  |
| 9 | ReportQuarter | 报表期(季度) | number(10) | N | 报表期（季度）（ReportQuarter）：某支股票的业绩预告或是定期报告中的报告期中季度：一季度、二季度、三季度、四季度。 |
| 10 | JudgmentStandard | 判断标准 | number(3) | N | 判断标准（JudgmentStandard）：是否超预期的对比对象。1-与业绩预告相比；2-与定期报告相比。 |
| 11 | Label | 算法标记 | number(10) | N | 算法标记（Label）：某支股票预期净利润的年化计算方法，共有3种。 |
| 12 | ReportingDate | 报表报告日期 | date | N |  |
| 13 | RealNetProfit | 实际净利润(万元) | number(18,4) | Y |  |
| 14 | EstNetProfit | 预期净利润(万元) | number(18,4) | Y |  |
| 15 | Range | 超预期幅度 | number(18,4) | Y |  |
| 16 | NNetProfitOrg | 机构预测个数 | number(10) | Y |  |
| 17 | ESTPrediction | 报表超预测的机构个数 | number(10) | Y |  |
| 18 | CalDate | 计算日期 | date | N |  |
| 19 | UpdateTime | 修改时间 | date | Y |  |
| 20 | JSID | JSID | number(19) | Y |  |

---

## C_EX_DataStockStatis — 个股盈利预测统计

**描述**: 1.本表主要对研究机构对股票盈利预测指标的研究状况进行统计。
2.数据范围：2005年1月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (158)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | InnerCode | 证券内码 | number(10) | Y | 证券内码（InnerCode）：与“证券主表（SecuMain）”中的“证券内部编码（InnerCode）”关联，得到证券的交易代码、简称等。 |
| 3 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；每日计算一次。 |
| 4 | StatisPeriod | 统计周期时间间隔 | number(10) | N |  |
| 5 | StatisType | 统计周期:日、周、月、年 | varchar2(2) | N | 统计周期（StatisType）：d-日，m-月，y-年；暂仅支持统计周期为d，且间隔为30、60、90、180的查询维度。 |
| 6 | ForecastYear | 预测年度 | number(10) | N | 预测年度（ForecastYear）：财务预测指标所对应的年份，格式为“yyyy”。 |
| 7 | CalDate | 计算日期 | date | N |  |
| 8 | SecuCode | 证券代码 | varchar2(10) | Y |  |
| 9 | SecuAbbr | 证券简称 | varchar2(20) | Y |  |
| 10 | EPSReduce | 每股收益调低次数 | number(10) | Y |  |
| 11 | EPSAdd | 每股收益调高次数 | number(10) | Y |  |
| 12 | EPSMaintain | 每股收益维持次数 | number(10) | Y |  |
| 13 | EPSFirst | 每股收益首次预测数 | number(10) | Y |  |
| 14 | EPSNum | 每股收益预测次数 | number(10) | Y |  |
| 15 | EPSOrgNum | 每股收益预测机构数 | number(10) | Y |  |
| 16 | EPSResearchNum | 每股收益预测研究员个数 | number(10) | Y |  |
| 17 | BPSReduce | 每股净资产调低次数 | number(10) | Y |  |
| 18 | BPSAdd | 每股净资产调高次数 | number(10) | Y |  |
| 19 | BPSMaintain | 每股净资产维持次数 | number(10) | Y |  |
| 20 | BPSFirst | 每股净资产首次预测数 | number(10) | Y |  |
| 21 | BPSNum | 每股净资产预测次数 | number(10) | Y |  |
| 22 | BPSOrgNum | 每股净资产预测机构个数 | number(10) | Y |  |
| 23 | BPSResearchNum | 每股净资产预测研究员个数 | number(10) | Y |  |
| 24 | OCFPSReduce | 每股现金流调低次数 | number(10) | Y |  |
| 25 | OCFPSAdd | 每股现金流调高次数 | number(10) | Y |  |
| 26 | OCFPSMaintain | 每股现金流维持次数 | number(10) | Y |  |
| 27 | OCFPSFirst | 每股现金流首次预测数 | number(10) | Y |  |
| 28 | OCFPSNum | 每股现金流预测次数 | number(10) | Y |  |
| 29 | OCFPSOrgNum | 每股现金流预测机构个数 | number(10) | Y |  |
| 30 | OCFPSResearchNum | 每股现金流预测研究员个数 | number(10) | Y |  |
| 31 | DPSReduce | 每股股利调低次数 | number(10) | Y |  |
| 32 | DPSAdd | 每股股利调高次数 | number(10) | Y |  |
| 33 | DFPSMaintain | 每股股利维持次数 | number(10) | Y |  |
| 34 | DPSFirst | 每股股利首次预测数 | number(10) | Y |  |
| 35 | DPSNum | 每股股利预测次数 | number(10) | Y |  |
| 36 | DPSOrgNum | 每股股利预测机构数 | number(10) | Y |  |
| 37 | DPSResearchNum | 每股股利预测研究员个数 | number(10) | Y |  |
| 38 | OpIncomeReduce | 营业收入调低次数 | number(10) | Y |  |
| 39 | OpIncomeAdd | 营业收入调高次数 | number(10) | Y |  |
| 40 | OpIncomeMaintain | 营业收入维持次数 | number(10) | Y |  |
| 41 | OpIncomeFirst | 营业收入首次预测数 | number(10) | Y |  |
| 42 | OpIncomeNum | 营业收入预测次数 | number(10) | Y |  |
| 43 | OpIncomeOrgNum | 营业收入预测机构数 | number(10) | Y |  |
| 44 | OpIncomeResearchNum | 营业收入预测研究员个数 | number(10) | Y |  |
| 45 | OpCostReduce | 营业成本调低次数 | number(10) | Y |  |
| 46 | OpCostAdd | 营业成本调高次数 | number(10) | Y |  |
| 47 | OpCostMaintain | 营业成本维持次数 | number(10) | Y |  |
| 48 | OpCostFirst | 营业成本首次预测数 | number(10) | Y |  |
| 49 | OpCostNum | 营业成本预测次数 | number(10) | Y |  |
| 50 | OpCostOrgNum | 营业成本预测机构数 | number(10) | Y |  |
| 51 | OpCostResearchNum | 营业成本预测研究员个数 | number(10) | Y |  |
| 52 | OpProfitReduce | 营业利润调低次数 | number(10) | Y |  |
| 53 | OpProfitAdd | 营业利润调高次数 | number(10) | Y |  |
| 54 | OpProfitMaintain | 营业利润维持次数 | number(10) | Y |  |
| 55 | OpProfitFirst | 营业利润首次预测数 | number(10) | Y |  |
| 56 | OpProfitNum | 营业利润预测次数 | number(10) | Y |  |
| 57 | OpProfitOrgNum | 营业利润预测机构数 | number(10) | Y |  |
| 58 | OpProfitResearchNum | 营业利润预测研究员个数 | number(10) | Y |  |
| 59 | TotalProfitReduce | 利润总额调低次数 | number(10) | Y |  |
| 60 | TotalProfitAdd | 利润总额调高次数 | number(10) | Y |  |
| 61 | TotalProfitMaintain | 利润总额维持次数 | number(10) | Y |  |
| 62 | TotalProfitFirst | 利润总额首次预测数 | number(10) | Y |  |
| 63 | TotalProfitNum | 利润总额预测次数 | number(10) | Y |  |
| 64 | TotalProfitOrgNum | 利润总额预测机构数 | number(10) | Y |  |
| 65 | TotalProfitResearchNum | 利润总额预测研究员个数 | number(10) | Y |  |
| 66 | NetProfitReduce | 净利润调低次数 | number(10) | Y |  |
| 67 | NetProfitAdd | 净利润调高次数 | number(10) | Y |  |
| 68 | NetProfitMaintain | 净利润维持次数 | number(10) | Y |  |
| 69 | NetProfitFirst | 净利润首次预测数 | number(10) | Y |  |
| 70 | NetProfitNum | 净利润预测次数 | number(10) | Y |  |
| 71 | NetProfitOrgNum | 净利润预测机构数 | number(10) | Y |  |
| 72 | NetProfitResearchNum | 净利润预测研究员个数 | number(10) | Y |  |
| 73 | PNetProfitReduce | 归属于母公司净利润调低次数 | number(10) | Y |  |
| 74 | PNetProfitAdd | 归属于母公司净利润调高次数 | number(10) | Y |  |
| 75 | PNetProfitMaintain | 归属于母公司净利润维持次数 | number(10) | Y |  |
| 76 | PNetProfitFirst | 归属于母公司净利润首次预测数 | number(10) | Y |  |
| 77 | PNetProfitNum | 归属于母公司净利润预测数 | number(10) | Y |  |
| 78 | PNetProfitOrgNum | 归属于母公司净利润预测机构数 | number(10) | Y |  |
| 79 | PNetProfitResearchNum | 归属于母公司净利润预测研究员个数 | number(10) | Y |  |
| 80 | EBITReduce | 息税前利润调低次数 | number(10) | Y |  |
| 81 | EBITAdd | 息税前利润调高次数 | number(10) | Y |  |
| 82 | EBITMaintain | 息税前利润维持次数 | number(10) | Y |  |
| 83 | EBITFirst | 息税前利润首次预测数 | number(10) | Y |  |
| 84 | EBITNum | 息税前利润预测次数 | number(10) | Y |  |
| 85 | EBITOrgNum | 息税前利润预测机构数 | number(10) | Y |  |
| 86 | EBITResearchNum | 息税前利润预测研究员个数 | number(10) | Y |  |
| 87 | EBITDAReduce | 息税及折旧摊销前利润调低次数 | number(10) | Y |  |
| 88 | EBITDAAdd | 息税及折旧摊销前利润调高次数 | number(10) | Y |  |
| 89 | EBITDAMaintain | 息税及折旧摊销前利润维持次数 | number(10) | Y |  |
| 90 | EBITDAFirst | 息税及折旧摊销前利润首次预测数 | number(10) | Y |  |
| 91 | EBITDANum | 息税及折旧摊销前利润预测次数 | number(10) | Y |  |
| 92 | EBITDAOrgNum | 息税及折旧摊销前利润预测机构数 | number(10) | Y |  |
| 93 | EBITDAResearchNum | 息税及折旧摊销前利润预测研究员个数 | number(10) | Y |  |
| 94 | ROEReduce | 净资产收益率调低次数 | number(10) | Y |  |
| 95 | ROEAdd | 净资产收益率调高次数 | number(10) | Y |  |
| 96 | ROEMaintain | 净资产收益率维持次数 | number(10) | Y |  |
| 97 | ROEFirst | 净资产收益率首次预测数 | number(10) | Y |  |
| 98 | ROENum | 净资产收益率预测次数 | number(10) | Y |  |
| 99 | ROEOrgNum | 净资产收益率预测机构数 | number(10) | Y |  |
| 100 | ROEResearchNum | 净资产收益率预测研究员个数 | number(10) | Y |  |
| 101 | ROAReduce | 总资产收益率调低次数 | number(10) | Y |  |
| 102 | ROAAdd | 总资产收益率调高次数 | number(10) | Y |  |
| 103 | ROAMaintain | 总资产收益率维持次数 | number(10) | Y |  |
| 104 | ROAFirst | 总资产收益率首次预测数 | number(10) | Y |  |
| 105 | ROANum | 总资产收益率预测次数 | number(10) | Y |  |
| 106 | ROAOrgNum | 总资产收益率预测机构数 | number(10) | Y |  |
| 107 | ROAResearchNum | 总资产收益率预测研究员个数 | number(10) | Y |  |
| 108 | ROICReduce | 投资回报率调低次数 | number(10) | Y |  |
| 109 | ROICAdd | 投资回报率调高次数 | number(10) | Y |  |
| 110 | ROICMaintain | 投资回报率维持次数 | number(10) | Y |  |
| 111 | ROICFirst | 投资回报率首次预测数 | number(10) | Y |  |
| 112 | ROICNum | 投资回报率预测次数 | number(10) | Y |  |
| 113 | ROICOrgNum | 投资回报率预测机构数 | number(10) | Y |  |
| 114 | ROICResearchNum | 投资回报率预测研究员个数 | number(10) | Y |  |
| 115 | GrossProfitReduce | 毛利率调低次数 | number(10) | Y |  |
| 116 | GrossProfitAdd | 毛利率调高次数 | number(10) | Y |  |
| 117 | GrossProfitMaintain | 毛利率维持次数 | number(10) | Y |  |
| 118 | GrossProfitFirst | 毛利率首次预测数 | number(10) | Y |  |
| 119 | GrossProfitNum | 毛利率预测次数 | number(10) | Y |  |
| 120 | GrossProfitOrgNum | 毛利率预测机构数 | number(10) | Y |  |
| 121 | GrossProfitResearchNum | 毛利率预测研究员个数 | number(10) | Y |  |
| 122 | PEReduce | 市盈率调低次数 | number(10) | Y |  |
| 123 | PEAdd | 市盈率调高次数 | number(10) | Y |  |
| 124 | PEMaintain | 市盈率维持次数 | number(10) | Y |  |
| 125 | PEFirst | 市盈率首次预测数 | number(10) | Y |  |
| 126 | PENum | 市盈率预测次数 | number(10) | Y |  |
| 127 | PEOrgNum | 市盈率预测机构数 | number(10) | Y |  |
| 128 | PEResearchNum | 市盈率预测研究员个数 | number(10) | Y |  |
| 129 | PBReduce | 市净率调低次数 | number(10) | Y |  |
| 130 | PBAdd | 市净率调高次数 | number(10) | Y |  |
| 131 | PBMaintain | 市净率维持次数 | number(10) | Y |  |
| 132 | PBFirst | 市净率首次预测数 | number(10) | Y |  |
| 133 | PBNum | 市净率预测次数 | number(10) | Y |  |
| 134 | PBOrgNum | 市净率预测机构数 | number(10) | Y |  |
| 135 | PBResearchNum | 市净率预测研究员数 | number(10) | Y |  |
| 136 | PSReduce | 市售率调低次数 | number(10) | Y |  |
| 137 | PSAdd | 市售率调高次数 | number(10) | Y |  |
| 138 | PSMaintain | 市售率维持次数 | number(10) | Y |  |
| 139 | PSFirst | 市售率首次预测数 | number(10) | Y |  |
| 140 | PSNum | 市售率预测次数 | number(10) | Y |  |
| 141 | PSOrgNum | 市售率预测机构数 | number(10) | Y |  |
| 142 | PSResearchNum | 市售率预测研究员数 | number(10) | Y |  |
| 143 | EVReduce | 企业价值倍数调低次数 | number(10) | Y |  |
| 144 | EVAdd | 企业价值倍数调高次数 | number(10) | Y |  |
| 145 | EVMaintain | 企业价值倍数维持次数 | number(10) | Y |  |
| 146 | EVFirst | 企业价值倍数首次预测数 | number(10) | Y |  |
| 147 | EVNum | 企业价值倍数预测次数 | number(10) | Y |  |
| 148 | EVOrgNum | 企业价值倍数预测机构数 | number(10) | Y |  |
| 149 | EVResearchNum | 企业价值倍数预测研究员数 | number(10) | Y |  |
| 150 | DividenRatioReduce | 股息率调低次数 | number(10) | Y |  |
| 151 | DividenRatioAdd | 股息率调高次数 | number(10) | Y |  |
| 152 | DividenRatioMaintain | 股息率维持次数 | number(10) | Y |  |
| 153 | DividenRatioFirst | 股息率首次预测数 | number(10) | Y |  |
| 154 | DividenRatioNum | 股息率预测次数 | number(10) | Y |  |
| 155 | DividenRatioOrgNum | 股息率预测机构数 | number(10) | Y |  |
| 156 | DividenRatioResearchNum | 股息率预测研究员数 | number(10) | Y |  |
| 157 | UpdateTime | 更新时间 | date | Y |  |
| 158 | JSID | JSID | number(19) | Y |  |

---

## C_EX_PlateDerivative — 板块盈利衍生数据

**描述**: 1.本表以各版块下股票的盈利预测数据为基础，对整个板块的盈利预测情况进行衍生计算。
2.数据范围：2005年12月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (25)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；每日计算一次。 |
| 3 | PlateCode | 板块代码 | number(10) | N |  |
| 4 | PlateName | 板块名称 | varchar2(50) | Y |  |
| 5 | ForecastYear | 预测年度 | number(10) | N | 预测年度（ForecastYear）：财务预测指标所对应的年份，格式为“yyyy”。 |
| 6 | StatisPeriod | 统计周期时间间隔 | number(10) | N |  |
| 7 | StatisType | 统计周期:日、周、月、年 | varchar2(2) | N | 统计周期（StatisType）：d-日，m-月，y-年；暂仅支持统计周期为d，且间隔为30、60、90、180的查询维度。 |
| 8 | AvgPE | 平均PE | number(18,4) | Y |  |
| 9 | WeightedAvgPE | 加权PE | number(18,4) | Y |  |
| 10 | AvgPB | 平均PB | number(18,4) | Y |  |
| 11 | WeightedAvgPB | 加权PB | number(18,4) | Y |  |
| 12 | AvgROE | 平均ROE | number(18,4) | Y |  |
| 13 | WeightedAvgROE | 加权ROE | number(18,4) | Y |  |
| 14 | AvgPEG | 平均PEG | number(18,4) | Y |  |
| 15 | WeightedAvgPEG | 加权PEG | number(18,4) | Y |  |
| 16 | AvgPS | 平均PS | number(18,4) | Y |  |
| 17 | WeightedAvgPS | 加权PS | number(18,4) | Y |  |
| 18 | NetProfit | 净利润(万元) | number(19,4) | Y |  |
| 19 | MainIncome | 主营业务收入(万元) | number(19,4) | Y |  |
| 20 | YOYNP | 净利润增长率 | number(18,4) | Y |  |
| 21 | NPOrgEst | 净利润家数 | number(10) | Y |  |
| 22 | MIOrgEst | 主营业务收入家数 | number(10) | Y |  |
| 23 | CalDate | 计算日期 | date | N |  |
| 24 | UpdateTime | 更新时间 | date | Y |  |
| 25 | JSID | JSID | number(19) | Y |  |

---

## C_EX_Org — 机构评级

**描述**: 1.本表以研究评级机构为视角，对限定周期内各机构的研究成果进行统计分析。
2.数据范围：2005年1月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (27)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；每日计算一次。 |
| 3 | OrgNo | 评级机构编码 | number(10) | N | 评级机构编码（Org0）：与机构基本资料表（LC_InstiArchive）中的企业编号（CompanyCode）关联，得到评级机构的详细信息。 |
| 4 | OrgName | 评级机构名称 | varchar2(100) | Y |  |
| 5 | StatisPeriod | 统计周期时间间隔 | number(10) | N |  |
| 6 | StatisType | 统计周期:日、周、月、年 | varchar2(2) | N | 统计周期（StatisType）：d-日，m-月，y-年；暂仅支持统计周期为d，且间隔为30、60、90、180的查询维度。 |
| 7 | BuyStockNum | 最新买入个股数 | number(10) | Y |  |
| 8 | AddStockNum | 最新增持个股数 | number(10) | Y |  |
| 9 | NeutralStockNum | 最新中性个股数 | number(10) | Y |  |
| 10 | ReduceStockNum | 最新减持个股数 | number(10) | Y |  |
| 11 | SellStockNum | 最新卖出个股数 | number(10) | Y |  |
| 12 | RatingStockNum | 评级个股总数 | number(10) | Y |  |
| 13 | RatingAdd | 评级提高家数 | number(10) | Y |  |
| 14 | RatingRetain | 评级维持家数 | number(10) | Y |  |
| 15 | RatingReduce | 评级降低家数 | number(10) | Y |  |
| 16 | RatingFirst | 首次评级次数 | number(10) | Y |  |
| 17 | RatingResearchNum | 评级研究员数 | number(10) | Y |  |
| 18 | BuyNum | 买入数量 | number(10) | Y |  |
| 19 | AddNum | 增持数量 | number(10) | Y |  |
| 20 | NeutralNum | 中性数量 | number(10) | Y |  |
| 21 | ReduceNum | 减持数量 | number(10) | Y |  |
| 22 | SellNum | 卖出数量 | number(10) | Y |  |
| 23 | RatingNum | 评级总数 | number(10) | Y |  |
| 24 | StandardScore | 算术评级标准分 | number(5,3) | Y |  |
| 25 | CalDate | 计算日期 | date | N |  |
| 26 | UpdateTime | 更新日期 | date | Y |  |
| 27 | JSID | JSID | number(19) | Y |  |

---

## C_EX_Researcher — 研究员评级

**描述**: 1.本表以研究员为视角，主要对限定周期内研究员的研究成果进行统计分析。
2.数据范围：2005年1月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (27)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | Y |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；每日计算一次。 |
| 3 | ResearchID | 研究员ID | number(19) | N |  |
| 4 | ResearchName | 研究员姓名 | varchar2(50) | Y |  |
| 5 | StatisPeriod | 统计周期时间间隔 | number(10) | N |  |
| 6 | StatisType | 统计周期:日、周、月、年 | varchar2(2) | N | 统计周期（StatisType）：d-日，m-月，y-年；暂仅支持统计周期为d，且间隔为30、60、90、180的查询维度。 |
| 7 | LatestBuyStock | 最新买入个股数 | number(10) | Y |  |
| 8 | LatestAddStock | 最新增持个股数 | number(10) | Y |  |
| 9 | LatestNeutralStock | 最新中性个股数 | number(10) | Y |  |
| 10 | LatestReduceStock | 最新减持个股数 | number(10) | Y |  |
| 11 | LatestSellStock | 最新卖出个股数 | number(10) | Y |  |
| 12 | RatingNum | 评级总数 | number(10) | Y |  |
| 13 | RatingNumStock | 评级个股总数 | number(10) | Y |  |
| 14 | RatingAdd | 提高评级次数 | number(10) | Y |  |
| 15 | RatingReduce | 降低评级次数 | number(10) | Y |  |
| 16 | RatingRetain | 维持评级次数 | number(10) | Y |  |
| 17 | RatingFirst | 首次评级次数 | number(10) | Y |  |
| 18 | ArithmeticScore | 算术评级标准分 | number(8,3) | Y |  |
| 19 | PeriodBuyNum | 周期内买入数量 | number(10) | Y |  |
| 20 | PeriodAddNum | 周期内增持数量 | number(10) | Y |  |
| 21 | PeriodNeutralNum | 周期内中性数量 | number(10) | Y |  |
| 22 | PeriodReduceNum | 周期内减持数量 | number(10) | Y |  |
| 23 | PeriodSellNum | 周期内卖出数量 | number(10) | Y |  |
| 24 | LatestRateingDate | 最近评级日期 | date | Y |  |
| 25 | CalDate | 计算时间 | date | N |  |
| 26 | UpdateTime | 更新日期 | date | Y |  |
| 27 | JSID | JSID | number(19) | Y |  |

---

## C_RR_SWIndForecast — 申万行业预测情况

**描述**: 1.包含申万新旧行业标准的整体预测数据，包括可比预测利润增长率、动态市盈率等；
2.考虑到部分研究报告的预测净利润会出现单位差异导致录入数据与研究员本意离差高达100倍且不容易甄别，本表中计算用到的预测净利润不直接取报告预测净利润而是以预测EPS*预测日总股本来计算（基础指标是近3个月的均值指标）；
3.本表仅涵盖A股。 
4.数据范围：2017年1月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (14)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日；每日计算一次。 |
| 3 | Standard | 行业划分标准 | number(10) | N | 行业划分标准(Standard)与(CT_SystemConst)表中的DM字段关联，令LB = 1081 and DM IN (9,24,41)，得到行业划分标准的具体描述：9-申万行业分类，24-申万行业分类2014版，41-申万... |
| 4 | IndustryNum | 行业内部编码 | number(10) | N | 行业内部编码（IndustryNum）：与“行业类别表（CT_IndustryType）”的“行业内部编码（IndustryNum）”关联，得到具体的行业名称、代码等信息。 |
| 5 | Classification | 行业级别 | number(10) | Y | 行业级别（Classification），该字段固定以下常量：1-一级行业 2-二级行业     3-三级行业 |
| 6 | IndustryCode | 行业代码 | varchar2(20) | N |  |
| 7 | IndustryName | 行业名称 | varchar2(200) | Y |  |
| 8 | ForecastYear | 预测年度 | number(10) | N | 预测年度（ForecastYear）：行业预测指标所对应的年度。 |
| 9 | ForeYearLevel | 预测年度层级 | varchar2(10) | N | 预测年度层级(ForeYearLevel)：共分为t、t+1、t+2三个层级，其中t为首个预测年度，以EndDate下行业内公司预测年度的最小值为准，然后在此基础上确定t+1和t+2的年度值。 |
| 10 | ForecastingCoverRate | 预测公司覆盖率(%) | number(18,6) | Y | 预测公司覆盖率（ForecastingCoverRate）：近3个月内，行业中对EPS有预测的公司家数/行业内所有公司家数*100% |
| 11 | ComparableFIncomeGR | 可比预测净利润增长率(%) | number(18,6) | Y | 可比预测净利润增长率（%）（ComparableFIncomeGR）：行业内各样本最近一个年末报告期净利润之和>=0，且行业内各样本预测年度净利润均值之和>=0时，n年可比净利润增长率=[（行业内各样本预测年度净利润均值之和/行业内各... |
| 12 | FPE | 动态市盈率 | number(18,6) | Y | 动态市盈率（FPE）：行业内各样本当前总市值之和/预测报告期预测净利润之和；个股预测净利润均值＝∑个股预测报告期预测每股收益×预测日个股总股本/预测家数；关于个股预测净利润（EPS×股本），取最近三个月中有预测数据的公司，同一家预测机... |
| 13 | UpdateTime | 更新时间 | date | N |  |
| 14 | JSID | JSID | number(19) | N |  |

**常量关联**:

- `Standard`: 行业划分标准(Standard)与(CT_SystemConst)表中的DM字段关联，令LB = 1081 and DM IN (9,24,41)，得到行业划分标准的具体描述：9-申万行业分类，24-申万行业分类2014版，41-申万行业分类2021版。

---

## C_RR_IndexForecast — 指数预测情况(新)

**描述**: 1.包含不同指数分类标准下，各种指数的整体预测数据，包括可比预测利润增长率、动态市盈率等。
2.考虑到部分研究报告的预测净利润会出现单位差异导致录入数据与研究员本意离差高达100倍且不容易甄别，本表中计算用到的预测净利润不直接取报告预测净利润而是以预测EPS*预测日总股本来计算。（基础指标是近3个月的均值指标）
3.本表仅涵盖A股。 
4.数据范围：2017年1月至今

- 数据范围: 
- 更新频率: 日更新

**字段 (12)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | EndDate | 截止日期 | date | N | 截止日期（EndDate）：小于当前日期的任意自然日，每日计算一次。 |
| 3 | IndexInnerCode | 指数内部编码 | number(10) | N | 指数内部编码（IndexInnerCode）：与“指数基本情况表（LC_IndexBasicInfo）”的“指数内部编码（IndexCode）”关联，得到具体的指数信息。 |
| 4 | IndexCode | 指数代码 | varchar2(50) | N |  |
| 5 | IndexName | 指数名称 | varchar2(200) | Y |  |
| 6 | ForecastYear | 预测年度 | number(10) | N | 预测年度（ForecastYear）：指数预测指标所对应的年度。 |
| 7 | ForeYearLevel | 预测年度层级 | varchar2(10) | N | 预测年度层级(ForeYearLevel)：共分为t、t+1、t+2三个层级，其中t为首个预测年度，以EndDate 下指数成分公司预测年度的最小值为准，然后在此基础上确定t+1和t+2的年度值。 |
| 8 | ForecastingCoverRate | 预测公司覆盖率(%) | number(18,6) | Y | 预测公司覆盖率（ForecastingCoverRate）：近3个月内，指数成份股中对EPS有预测的公司家数/指数成份股所有公司家数*100%。 |
| 9 | ComparableFIncomeGR | 可比预测净利润复合增长率(%) | number(18,6) | Y | 1、指数各样本最近一个年末报告期净利润之和>=0，且指数内各样本预测年度净利润均值之和>=0时，n年可比净利润增长率=[（指数内各样本预测年度净利润均值之和/指数内各样本最近一个年末报告期净利润之和）^(1/n)-1]×100；2、指... |
| 10 | FPE | 动态市盈率 | number(18,6) | Y | 动态市盈率（FPE）：指数成份股当前总市值之和/指数成份股预测报告期预测净利润之和；  个股预测净利润均值＝∑个股预测报告期预测每股收益×预测日个股总股本/预测家数；  关于个股预测净利润（EPS×股本），取最近三个月中有预测数据的公... |
| 11 | UpdateTime | 更新时间 | date | N |  |
| 12 | JSID | JSID | number(19) | N |  |
