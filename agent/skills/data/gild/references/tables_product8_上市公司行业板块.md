# 上市公司行业板块

> 产品 ID: 8 | 分类 ID: 133
> 探索时间: 2026-04-02 14:04
> 表数量: 10

## 表一览

| ID | 表名 | 中文名 | 字段数 | 数据范围 | 更新频率 |
|---:|------|--------|-------:|---------|---------|
| 250 | LC_CSIIndustry | 公司行业分类_中证发布 | 19 | A股上市公司。 | 日更新 |
| 273 | LC_CSIIndusPE | 行业市盈率_中证发布 | 24 |  | 日更新 |
| 292 | LC_ExgIndustry | 公司行业划分表 | 19 | A股上市企业，不含(三板,科创板) | 日更新 |
| 1077 | LC_ConceptList | 概念板块常量表 | 15 |   | 不定时更新 |
| 1078 | LC_COConcept | 概念所属公司表 | 10 | A股上市企业。 | 不定时更新 |
| 1164 | LC_SSIIndusPE | 行业市盈率_深证发布 | 16 |  | 日更新 |
| 3225 | LC_IndustryValuation | 行业估值指标 | 24 |  | 日更新 |
| 3421 | LC_StockStyle | 股票风格属性 | 10 | 2017-01-01至今 | 不定时更新 |
| 4041 | LC_IndFinIndicators | 行业财务指标表 | 65 |  | 日更新 |
| 4065 | LC_ExgIndChange | 公司行业变更表 | 19 | A股上市公司。 | 日更新 |

---

## LC_CSIIndustry — 公司行业分类_中证发布

**描述**: 1.收录了证券的中证行业分类及证监会行业分类（中证披露）等，中证行业分类涵盖四级分类，证监会行业分类涵盖二级分类。。
2.数据范围：2012-11-13至今
3.信息来源：中证指数有限公司

- 数据范围: A股上市公司。
- 更新频率: 日更新

**字段 (19)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | EndDate | 生效日期 | date | N |  |
| 3 | InnerCode | 证券内部编码 | number(10) | N | 证券内部编码（InnerCode）：与“证券主表（SecuMain）”中的“证券内部编码（InnerCode）”关联，得到证券的交易代码、简称等。 |
| 4 | FstIndustryCSI | 中证一级行业代码 | varchar2(20) | Y |  |
| 5 | FstIndNameCSI | 中证一级行业名称 | varchar2(100) | Y |  |
| 6 | SndIndustryCSI | 中证二级行业代码 | varchar2(20) | Y |  |
| 7 | SndIndNameCSI | 中证二级行业名称 | varchar2(100) | Y |  |
| 8 | TrdIndustryCSI | 中证三级行业代码 | varchar2(20) | Y |  |
| 9 | TrdIndNameCSI | 中证三级行业名称 | varchar2(100) | Y |  |
| 10 | FthIndustryCSI | 中证四级行业代码 | varchar2(20) | Y |  |
| 11 | FthIndNameCSI | 中证四级行业名称 | varchar2(100) | Y |  |
| 12 | IndexCodeHS300I | 沪深300行业指数代码 | number(10) | Y | 沪深300行业指数代码（IndexCodeHS300I）：与“证券主表（SecuMain）”中的“证券内部编码（InnerCode）”关联，得到成份股所属沪深300行业指数的交易代码、简称等。 |
| 13 | FstIndustryCSRS | 证监会一级行业代码 | varchar2(20) | Y |  |
| 14 | FstIndNameCSRS | 证监会一级行业名称 | varchar2(100) | Y |  |
| 15 | SndIndustryCSRS | 证监会二级行业代码 | varchar2(20) | Y |  |
| 16 | SndIndNameCSRS | 证监会二级行业名称 | varchar2(100) | Y |  |
| 17 | Remark | 备注 | varchar2(500) | Y |  |
| 18 | UpdateTime | 更新时间 | date | N |  |
| 19 | JSID | JSID | number(19) | N |  |

---

## LC_CSIIndusPE — 行业市盈率_中证发布

**描述**: 1.收录中证指数有限公司披露的沪深A股、证监会行业、中证行业以及板块的静态市盈率、动态市盈率、市净率和股息率数据。
2.数据范围：2012.02-至今
3.信息来源：中证指数有限公司

- 数据范围: 
- 更新频率: 日更新

**字段 (24)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | InfoPublDate | 信息发布日 | date | Y |  |
| 3 | TradingDate | 交易日期 | date | N |  |
| 4 | StatType | 统计类型 | number(10) | Y | 统计类型（StatType），该字段固定以下常量：1-个股统计；2-行业统计_证监会行业分类；3-行业统计_中证行业分类；4-板块统计；5-行业统计_中国上市公司协会行业分类。 |
| 5 | ICS | 行业分类标准 | number(10) | Y | 行业分类标准(ICS)与(CT_SystemConst)表中的DM字段关联，令LB = 1081 AND DM IN (1,12,22,28,40,44)，得到行业分类标准的具体描述：1-CSRC行业分类，12-中证指数行业分类，22... |
| 6 | StatRatio | 统计指标 | number(10) | Y | 统计指标（StatRatio），该字段固定以下常量：1-静态市盈率；2-动态市盈率；3-市净率；4-股息率 |
| 7 | SecuCode | 证券/行业/板块代码 | varchar2(15) | Y |  |
| 8 | InnerCode | 内部编码 | number(10) | Y |  |
| 9 | SecuName | 证券/行业/板块名称 | varchar2(50) | Y |  |
| 10 | CSRCIndusCode | 个股所属证监会行业分类代码 | varchar2(15) | Y |  |
| 11 | CSRCInnerCode | 个股所属证监会行业分类内码 | number(10) | Y | 个股所属证监会行业分类内码（CSRCInnerCode）：与“行业类别表（CT_IndustryType）”中的“行业内部编码（IndustryNum）”关联，令“StandardIN(1,22)”，得到证监会行业分类（旧版或2012... |
| 12 | CSIIndusCode | 个股所属中证行业分类代码 | varchar2(15) | Y | 个股所属中证行业分类代码（CSIIndusCode）：与“行业类别表（CT_IndustryType）”中的“行业代码（IndustryCode）”关联，令“Standard=40”，得到中证指数行业分类(2021版)的具体名称。 |
| 13 | CSIInnerCode | 个股所属中证行业分类内码 | number(10) | Y |  |
| 14 | RD | 每日最新 | number(18,4) | Y |  |
| 15 | RM | 最近一月平均 | number(18,4) | Y | 最近一月平均(RM)：对应的行业估值指标最近一个月的均值。 |
| 16 | R3M | 最近三月平均 | number(18,4) | Y |  |
| 17 | R6M | 最近六月平均 | number(18,4) | Y |  |
| 18 | R12M | 最近一年平均 | number(18,4) | Y |  |
| 19 | NumOfComp | 股票总家数 | number(10) | Y |  |
| 20 | TypeEx | 剔除股票类型 | number(10) | Y | 剔除股票类型（TypeEx），该字段固定以下常量：1-年度利润为负；2-过去4个季度累积净利润为负；3-最新净资产为负；4-过去12个月未进行现金分红 |
| 21 | NumOfCompEx | 剔除股票家数 | number(10) | Y |  |
| 22 | InfoPublInst | 信息发布机构 | number(10) | Y | 信息发布机构（InfoPublInst）：与“机构基本资料（LC_InstiArchive）”中的“企业编号（CompanyCode）”关联，得到信息发布机构。25407-中证指数有限公司 |
| 23 | UpdateTime | 更新时间 | date | N |  |
| 24 | JSID | JSID | number(19) | N |  |

**常量关联**:

- `ICS`: 行业分类标准(ICS)与(CT_SystemConst)表中的DM字段关联，令LB = 1081 AND DM IN (1,12,22,28,40,44)，得到行业分类标准的具体描述：1-CSRC行业分类，12-中证指数行业分类，22-证监会行业分类2012版，28-中证指数行业分类(2016版)，40-中证指数行业分类(2021版)，44-中国上市公司协会上市公司行业统计分类指引。

---

## LC_ExgIndustry — 公司行业划分表

**描述**: 收录上市公司在证监会行业划分、中信行业划分、GICS行业划分、申万行业划分、中信建投、中银(BOCI)行业分类、中证指数行业分类、聚源行业划分等各种划分标准下的所属行业情况。

- 数据范围: A股上市企业，不含(三板,科创板)
- 更新频率: 日更新

**字段 (19)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | CompanyCode | 公司代码 | number(10) | N | 公司代码（CompanyCode）：与“证券主表（SecuMain）”中的“公司代码（CompanyCode）”关联，得到上市公司的交易代码、简称等。 |
| 3 | InfoPublDate | 信息发布日期 | date | N |  |
| 4 | InfoSource | 信息来源 | varchar2(100) | Y |  |
| 5 | Standard | 行业划分标准 | number(10) | N | 行业划分标准（Standard）：与“系统常量表”中的“代码（DM）”关联，令“LB=1081”，得到行业划分的具体标准：1-CSRC行业分类2001版(不更新)，3-中信行业分类2010版(不更新)，5-上交所行业分类(不更新)，6... |
| 6 | Industry | 所属行业 | number(10) | Y | 所属行业（Industry）：当Standard=1、8、18时，与“行业表”中的“行业编码（IndustryNum）”关联；当Standard=3、5时，与“系统常量表”的“代码（DM）”关联，“LB=1082”；当Standard... |
| 7 | IfPerformed | 是否执行 | number(10) | N | 是否执行（IfPerformed），该字段固定以下常量：1-是；2-否 |
| 8 | CancelDate | 取消日期 | date | Y |  |
| 9 | FirstIndustryCode | 一级行业代码 | varchar2(20) | Y |  |
| 10 | FirstIndustryName | 一级行业名称 | varchar2(100) | Y |  |
| 11 | SecondIndustryCode | 二级行业代码 | varchar2(20) | Y |  |
| 12 | SecondIndustryName | 二级行业名称 | varchar2(100) | Y |  |
| 13 | ThirdIndustryCode | 三级行业代码 | varchar2(20) | Y |  |
| 14 | ThirdIndustryName | 三级行业名称 | varchar2(100) | Y |  |
| 15 | FourthIndustryCode | 四级行业代码 | varchar2(20) | Y |  |
| 16 | FourthIndustryName | 四级行业名称 | varchar2(100) | Y |  |
| 17 | InsertTime | 发布时间 | date | Y |  |
| 18 | XGRQ | 修改日期 | date | N |  |
| 19 | JSID | JSID | number(19) | N |  |

**常量关联**:

- `Standard`: 行业划分标准（Standard）：与“系统常量表”中的“代码（DM）”关联，令“LB=1081”，得到行业划分的具体标准：1-CSRC行业分类2001版(不更新)，3-中信行业分类2010版(不更新)，5-上交所行业分类(不更新)，6-聚源行业分类(旧)(不更新)，7-SSE-GICS行业分类(不更新)，8-聚源行业分类(不更新)，9-申万行业分类2011版(不更新)，11-中银(BOCI)行业分
- `Industry`: 所属行业（Industry）：当Standard=1、8、18时，与“行业表”中的“行业编码（IndustryNum）”关联；当Standard=3、5时，与“系统常量表”的“代码（DM）”关联，“LB=1082”；当Standard=6、13时，与“系统常量表”的“代码（DM）”关联，“LB=1460”；当Standard=7时，与“系统常量表”的“代码（DM）”关联，“LB=1294”；当St

---

## LC_ConceptList — 概念板块常量表

**描述**: 记录A股市场中热点概念的相关信息

- 数据范围:  
- 更新频率: 不定时更新

**字段 (15)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | ClassCode | 所属1级概念代码 | number(10) | N |  |
| 3 | ClassName | 所属1级概念名称 | varchar2(100) | Y |  |
| 4 | SubclassCode | 所属2级概念代码 | number(10) | N |  |
| 5 | SubclassName | 所属2级概念名称 | varchar2(100) | Y |  |
| 6 | ConceptCode | 概念代码 | number(10) | N |  |
| 7 | ConceptName | 概念名称 | varchar2(100) | Y |  |
| 8 | BeginDate | 生成日期 | date | N |  |
| 9 | EndDate | 终止日期 | date | Y |  |
| 10 | ConceptState | 所属状态 | number(10) | N | 所属状态(ConceptState)，该字段固定以下常量：1-正常，0-终止。 |
| 11 | Remark | 备注 | varchar2(500) | Y |  |
| 12 | InfoPublDate | 发布时间 | date | N |  |
| 13 | UpdateTime | 更新时间 | date | N |  |
| 14 | JSID | JSID | number(19) | N |  |
| 15 | ConceptEngName | 概念英文名称 | varchar2(100) | Y |  |

---

## LC_COConcept — 概念所属公司表

**描述**: 记录A股上市公司所属概念信息。

- 数据范围: A股上市企业。
- 更新频率: 不定时更新

**字段 (10)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | InnerCode | 证券内部编码 | number(10) | N | 证券内部编码（InnerCode）：与“证券主表（SecuMain）”中的“证券内部编码（InnerCode）”关联，得到证券的交易代码、简称等。 |
| 3 | ConceptCode | 概念代码 | number(10) | N | 概念代码(ConceptCode)：与“概念板块表(LC_ConceptList)”中的“概念代码(ConceptCode)”关联，得到所属概念的信息。 |
| 4 | InDate | 纳入日期 | date | N |  |
| 5 | OutDate | 剔除日期 | date | Y |  |
| 6 | IndiState | 所属状态 | number(10) | N | 所属状态(IndiState)，该字段固定以下常量：1-正常，0-终止。 |
| 7 | Remark | 备注 | varchar2(1000) | Y | 备注(Remark):字段解释了该成分股属于此概念的原因及逻辑。 |
| 8 | InfoPublDate | 发布时间 | date | N |  |
| 9 | UpdateTime | 更新时间 | date | N |  |
| 10 | JSID | JSID | number(19) | N |  |

---

## LC_SSIIndusPE — 行业市盈率_深证发布

**描述**: 1.收录证监会行业分类和国证行业分类下各板块的静态市盈率、滚动市盈率数据。
2.数据范围：2016.01-至今
3.信息来源：深圳证券信息有限公司

- 数据范围: 
- 更新频率: 日更新

**字段 (16)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | InfoPublDate | 信息发布日期 | date | Y |  |
| 3 | InfoPublInst | 信息发布机构 | varchar2(100) | Y |  |
| 4 | TradingDay | 交易日期 | date | N |  |
| 5 | IndustryStd | 行业分类标准 | number(10) | N | 行业分类标准(IndustryStd)与(CT_SystemConst)表中的DM字段关联，令LB = 1081，得到行业分类标准的具体描述：1-CSRC行业分类，2-非CSRC行业分类，3-中信行业分类，5-SSE行业分类，6-聚源... |
| 6 | SectorCode | 统计板块 | number(10) | N | 统计板块(SectorCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1729，得到统计板块的具体描述：1-深圳市场，2-深市主板，3-中小板，4-创业板，5-沪深两市，6-国证1000，7-国证2000。 |
| 7 | IndustryCode | 行业分类代码 | varchar2(15) | N |  |
| 8 | InnerCode | 行业分类内码 | number(10) | N | 行业分类内码（InnerCode）：与“行业类别表（CT_IndustryType）”中的“行业内部编码（IndustryNum）”关联，令“Standard=20”，得到国证行业分类的具体名称；令“Standard=22”，得到证监... |
| 9 | IndustryName | 行业名称 | varchar2(50) | Y |  |
| 10 | NumOfComp | 股票总家数 | number(10) | Y |  |
| 11 | LYRAVGPE | 静态市盈率加权平均数 | number(10,4) | Y |  |
| 12 | LYRMIDPE | 静态市盈率中位数 | number(10,4) | Y |  |
| 13 | TTMAVGPE | 滚动市盈率加权平均数 | number(10,4) | Y |  |
| 14 | TTMMEDPE | 滚动市盈率中位数 | number(10,4) | Y |  |
| 15 | UpdateTime | 更新时间 | date | N |  |
| 16 | JSID | JSID | number(19) | N |  |

**常量关联**:

- `IndustryStd`: 行业分类标准(IndustryStd)与(CT_SystemConst)表中的DM字段关联，令LB = 1081，得到行业分类标准的具体描述：1-CSRC行业分类，2-非CSRC行业分类，3-中信行业分类，5-SSE行业分类，6-聚源行业分类(旧)，7-SSE-GICS行业分类，8-聚源行业分类，9-申万行业分类，10-聚源板块分类，11-中银(BOCI)行业分类，12-中证指数行业分类，13-中
- `SectorCode`: 统计板块(SectorCode)与(CT_SystemConst)表中的DM字段关联，令LB = 1729，得到统计板块的具体描述：1-深圳市场，2-深市主板，3-中小板，4-创业板，5-沪深两市，6-国证1000，7-国证2000。

---

## LC_IndustryValuation — 行业估值指标

**描述**: 内容说明：本表记录不同行业标准下的的衍生指标，包括行业静态市盈率、滚动市盈率、市净率、股息率等指标。
数据范围：2014-01-01至今
信息来源：聚源计算

- 数据范围: 
- 更新频率: 日更新

**字段 (24)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | IndustryNum | 行业内部编码 | number(10) | N |  |
| 3 | IndustryName | 行业名称 | varchar2(50) | Y |  |
| 4 | Classification | 行业级别 | number(10) | Y |  |
| 5 | TradingDay | 交易日 | date | N |  |
| 6 | StatType | 统计类型 | number(10) | N | 统计类型(StatType)，该字段固定以下常量：2-整体法不剔除负值 |
| 7 | SectorCode | 统计板块 | number(10) | N | 统计板块(SectorCode)，该字段固定以下常量：5-沪、深及北交所市场 |
| 8 | Standard | 行业分类标准 | number(10) | Y | 行业分类标准(Standard)与(CT_SystemConst)表中的DM字段关联，令LB = 1081 AND DM IN (24,41)，得到行业分类标准的具体描述：24-申万行业分类2014版，41-申万行业分类2021版。 |
| 9 | IndustryCode | 行业代码 | varchar2(20) | Y | 行业代码（IndustryCode）：当Standard=24时，与“系统常量表”的“代码（DM）”关联，“LB=1804”，得到行业名称；当Standard=41时，与“行业类别表”的“行业代码（IndustryCode）”关联，“... |
| 10 | ListedSecuNum | 上市证券数量(只) | number(10) | Y |  |
| 11 | TotalMV | 总市值(元) | number(19,2) | Y |  |
| 12 | NegotiableMV | A股流通市值(元) | number(19,2) | Y |  |
| 13 | FreeFloatMV | A股自由流通市值(元) | number(19,2) | Y |  |
| 14 | PE_TTM | 滚动市盈率 | number(19,4) | Y |  |
| 15 | PE_LYR | 静态市盈率(LYR) | number(19,4) | Y |  |
| 16 | PB_LF | 市净率(LF) | number(19,4) | Y |  |
| 17 | DividendRatio | 滚动股息率(%) | number(19,4) | Y |  |
| 18 | PCF_TTM | 滚动市现率 | number(19,4) | Y |  |
| 19 | PCF_LYR | 静态市现率(LYR) | number(19,4) | Y |  |
| 20 | PS_TTM | 滚动市销率 | number(19,4) | Y |  |
| 21 | PS_LYR | 静态市销率(LYR) | number(19,4) | Y |  |
| 22 | InsertTime | 发布时间 | date | N |  |
| 23 | UpdateTime | 修改时间 | date | N |  |
| 24 | JSID | JSID | number(19) | N |  |

**常量关联**:

- `Standard`: 行业分类标准(Standard)与(CT_SystemConst)表中的DM字段关联，令LB = 1081 AND DM IN (24,41)，得到行业分类标准的具体描述：24-申万行业分类2014版，41-申万行业分类2021版。
- `IndustryCode`: 行业代码（IndustryCode）：当Standard=24时，与“系统常量表”的“代码（DM）”关联，“LB=1804”，得到行业名称；当Standard=41时，与“行业类别表”的“行业代码（IndustryCode）”关联，“Standard=41”，得到行业名称

---

## LC_StockStyle — 股票风格属性

**描述**: 内容说明：本表收录股票风格属性（如价值型、成长型和平衡型）及规模属性的数据。
数据范围：2017-01-01至今
信息来源：聚源计算

- 数据范围: 2017-01-01至今
- 更新频率: 不定时更新

**字段 (10)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | InnerCode | 证券内部编码 | number(10) | N | 证券内部编码(InnerCode) 与(SecuMain)表中的InnerCode字段关联，令InnerCode=InnerCode，得到证券内部编码的具体描述 |
| 3 | CompanyCode | 公司代码 | number(10) | Y |  |
| 4 | InfoPublDate | 信息发布日期 | date | Y |  |
| 5 | EndDate | 截止日期 | date | N |  |
| 6 | IndicatorType | 指标类型 | number(10) | N | 指标类型(IndicatorType)与(CT_SystemConst)表中的DM字段关联，令LB = 2350 AND DM IN (1,2)，得到指标类型的具体描述：1-风格属性，2-规模属性。 |
| 7 | DataValue | 指标值 | number(10) | Y | 指标值(DataValue)与(CT_SystemConst)表中的DM字段关联，令LB = 2350 AND DM NOT IN (1,2)，得到指标值的具体描述：101-成长型，102-价值型，103-平衡型，201-大盘，202... |
| 8 | InsertTime | 发布时间 | date | N |  |
| 9 | UpdateTime | 修改时间 | date | N |  |
| 10 | JSID | JSID | number(19) | N |  |

**常量关联**:

- `IndicatorType`: 指标类型(IndicatorType)与(CT_SystemConst)表中的DM字段关联，令LB = 2350 AND DM IN (1,2)，得到指标类型的具体描述：1-风格属性，2-规模属性。
- `DataValue`: 指标值(DataValue)与(CT_SystemConst)表中的DM字段关联，令LB = 2350 AND DM NOT IN (1,2)，得到指标值的具体描述：101-成长型，102-价值型，103-平衡型，201-大盘，202-中盘，203-小盘。

---

## LC_IndFinIndicators — 行业财务指标表

**描述**: 1.内容说明：本表存储行业衍生指标相关数据，反映不同行业分类标准下，各行业的成长能力、偿债能力、盈利能力和现金获取能力等。本表数据多采用整体法进行计算（如计算增长率时，采用（行业内所有公司的当期总值-上期总值）/上期总值，而非行业内公司增长率的算术平均值），且部分比例类指标对金融类公司不适用（流动比例、速动比例、毛利率等），该类指标未计算金融类公司。
2.数据范围：A股财报、业绩快报、股本结构、分红等数据，2014年至今。
3.信息来源：公告披露，聚源计算。

- 数据范围: 
- 更新频率: 日更新

**字段 (65)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | IndustryNum | 行业内部编码 | number(10) | N | 行业内部编码(IndustryNum)与(CT_IndustryType)表中的IndustryNum字段关联，令IndustryNum=IndustryNum，得到行业内部编码的具体描述： |
| 3 | IndustryName | 行业名称 | varchar2(50) | Y |  |
| 4 | Classification | 行业级别 | number(10) | Y |  |
| 5 | IndustryCode | 行业代码 | varchar2(50) | Y |  |
| 6 | Standard | 行业划分标准 | number(10) | Y | 行业划分标准(Standard)与(CT_SystemConst)表中的DM字段关联，令LB = 1081 AND DM IN (41)，得到行业划分标准的具体描述：41-申万行业分类2021版。 |
| 7 | StatType | 统计类型 | number(10) | N | 统计类型(StatType)，该字段固定以下常量：1-整体法不剔除负值 |
| 8 | SectorCode | 统计板块 | number(10) | N | 统计板块(SectorCode)，该字段固定以下常量：5-沪、深及北交所市场 |
| 9 | InfoPublDate | 信息发布日期 | date | N |  |
| 10 | EndDate | 截止日期 | date | N |  |
| 11 | DataMark | 数据标志 | number(10) | N | 数据标志(DataMark)，该字段固定以下常量：1-完整财报期，2-最新财报期，9-财报更正。 |
| 12 | ListedSecuNum | 上市证券数量(只) | number(10) | Y |  |
| 13 | IndOperatingRevenueTTM | 行业营业收入TTM(万元) | number(19,4) | Y | 为行业内公司营业收入TTM总值，行业均值可用该值除以上市证券数量。 |
| 14 | IndOperatingRevenue | 行业营业收入(万元) | number(19,4) | Y |  |
| 15 | IndOperatingCost | 行业营业成本(万元) | number(19,4) | Y |  |
| 16 | IndOperatingProfitTTM | 行业营业利润TTM(万元) | number(19,4) | Y |  |
| 17 | IndOperatingProfit | 行业营业利润(万元) | number(19,4) | Y |  |
| 18 | IndNetProfitTTM | 行业净利润TTM(万元) | number(19,4) | Y |  |
| 19 | IndNetProfit | 行业净利润(万元) | number(19,4) | Y |  |
| 20 | IndNPCOwnersTTM | 行业归属母公司的净利润TTM(万元) | number(19,4) | Y | 为行业内归属母公司的净利润TTM总值，行业均值可用该值除以上市证券数量。 |
| 21 | IndNPParentComOwners | 行业归属母公司的净利润(万元) | number(19,4) | Y | 采用整体法进行计算：（行业内所有公司当期归母净利润总值-其上期归母净利润总值）/其上期归母净利润总值。（若有公司未披露当期或上期归母净利润，则剔除该样本） |
| 22 | IndNetAssets | 行业净资产(万元) | number(19,4) | Y |  |
| 23 | IndTotalAssets | 行业总资产(万元) | number(19,4) | Y |  |
| 24 | IndTotalShares | 行业总股本(万股) | number(19,4) | Y |  |
| 25 | EPSAvg | 每股收益_均值(元) | number(19,4) | Y | ∑(个股归母净利润 /个股期末总股本)/证券数 |
| 26 | ROEAvg | 净资产收益率_平均(%) | number(12,4) | Y | ∑归母净利润*2 / ∑（归母股东权益MRQ+期初归母股东权益） |
| 27 | ROE | 净资产收益率_摊薄(%) | number(12,4) | Y | ∑归母净利润 / ∑归母股东权益MRQ |
| 28 | ROETTM | 净资产收益率_TTM(%) | number(12,4) | Y |  ∑归母净利润TTM / ∑归母股东权益MRQ |
| 29 | WROECut | 净资产收益率_扣除,平均(%) | number(12,4) | Y | ∑扣非归母净利润*2 / ∑（归母股东权益MRQ+期初归母股东权益 |
| 30 | ROECut | 净资产收益率_扣除,摊薄(%) | number(12,4) | Y |  ∑扣非归母净利润 / ∑归母股东权益MRQ |
| 31 | ROAAvg | 总资产净利率_平均(%) | number(12,4) | Y | ∑净利润*2 / ∑（总资产+期初总资产） |
| 32 | DilutedROA | 总资产净利率_摊薄(%) | number(12,4) | Y | ∑净利润 / ∑期末总资产 |
| 33 | ROATTM | 总资产净利率_TTM(%) | number(12,4) | Y | ∑净利润TTM / ∑期末总资产 |
| 34 | GrossIncomeRatio | 销售毛利率(%) | number(12,4) | Y | ∑毛利润 / ∑营业收入，金融企业不适用 |
| 35 | GrossIncomeRatioTTM | 销售毛利率_TTM(%) | number(12,4) | Y | ∑毛利润TTM / ∑营业收入TTM，金融企业不适用 |
| 36 | NetProfitRatio | 销售净利率(%) | number(12,4) | Y | ∑净利润 / ∑营业收入 |
| 37 | NetProfitRatioTTM | 销售净利率_TTM(%) | number(12,4) | Y | ∑净利润TTM / ∑营业收入TTM |
| 38 | NetProfitRatioCut | 销售净利率_扣除(%) | number(12,4) | Y | ∑扣非净利润 / ∑营业收入 |
| 39 | FinExpenseRateTTM | 财务费用/营业收入TTM(%) | number(12,4) | Y | ∑财务费用 TTM/ ∑营业收入TTM，金融企业不适用 |
| 40 | OperatingExpenseRate | 销售费用/营业总收入(%) | number(12,4) | Y | ∑销售费用 / ∑营业总收入，金融企业不适用 |
| 41 | OperatExpenseRateTTM | 销售费用/营业总收入_TTM(%) | number(12,4) | Y | ∑销售费用TTM / ∑营业总收入TTM，金融企业不适用 |
| 42 | PeriodCostsRate | 销售期间费用率(%) | number(12,4) | Y | ∑销售期间费用 / ∑营业收入，销售期间费用=销售费用+管理费用+财务费用+研发费用，金融企业不适用 |
| 43 | TOperatingCostToTOR | 营业总成本/营业总收入(%) | number(12,4) | Y | ∑营业总成本 / ∑营业总收入，金融企业不适用 |
| 44 | ROIC | 投入资本回报率(%) | number(12,4) | Y | ∑息税前利润（1-有效税率）2 / ∑（期末全部投入资本+期初全部投入资本），金融企业不适用 |
| 45 | CurrentRatio | 流动比率(%) | number(12,4) | Y | ∑流动资产 / ∑流动负债，金融企业不适用 |
| 46 | QuickRatio | 速动比率(%) | number(12,4) | Y | ∑(流动资产-存货) / ∑流动负债，金融企业不适用 |
| 47 | InterestCover | 利息保障倍数(倍) | number(12,4) | Y | ∑息税前利润 / ∑利息费用，金融企业不适用 |
| 48 | NOCFInterestCover | 经营现金流利息保障倍数(倍) | number(12,4) | Y | ∑经营活动产生的现金流量净额 / ∑利息费用，金融企业不适用 |
| 49 | NPParentCompanyYOY | 归属母公司股东的净利润同比增长(%) | number(12,4) | Y | （∑归母净利润-∑上年同期归母净利润） / \|∑上年同期归母净利润\| |
| 50 | GrossProfitYOY | 毛利润同比增长率(%) | number(12,4) | Y | （∑毛利润-∑上年同期毛利润） / \|∑上年同期毛利润\|，金融企业不适用 |
| 51 | InventoryTRate | 存货周转率(次) | number(12,4) | Y | ∑营业成本*2 / ∑（存货+期初存货），金融企业不适用 |
| 52 | InventoryTDays | 存货周转天数(天) | number(12,4) | Y | 周期天数 / 存货周转率，存货周转率=∑营业成本*2 / ∑（存货+期初存货），金融企业不适用 |
| 53 | ARTRate | 应收账款周转率(次) | number(12,4) | Y | ∑营业收入*2 / ∑（应收账款+期初应收账款），金融企业不适用 |
| 54 | ARTDays | 应收账款周转天数(天) | number(12,4) | Y | 周期天数 / 应收账款周转率，应收账款周转率=∑营业收入*2 / ∑（应收账款+期初应收账款），金融企业不适用 |
| 55 | ReceivableTRate | 应收款项周转率(次) | number(12,4) | Y | ∑营业收入*2 / ∑（应收款项+期初应收款项），应收款项=应收账款及应收票据+其他应收款合计+应收款项融资，金融企业不适用 |
| 56 | TotalAssetTRate | 总资产周转率(次) | number(12,4) | Y | ∑营业总收入*2 / ∑（总资产+期初总资产），金融企业用营业收入 |
| 57 | NetOperCFToToOperReve | 经营现金净流量/营业总收入(%) | number(12,4) | Y | ∑经营现金净流量 / ∑营业总收入，金融企业用营业收入 |
| 58 | DebtAssetsRatio | 资产负债率(%) | number(12,4) | Y | ∑期末总负债 / ∑期末总资产 |
| 59 | NetTangibleAssetsTA | 有形资产净值/总资产(%) | number(12,4) | Y | （归母股东权益-（无形资产+开发支出+商誉+长期待摊费用+递延所得税资产）） / 总资产，金融企业不适用 |
| 60 | OutInvestOwnersEquity | 对外投资/所有者权益(%) | number(12,4) | Y | ∑（交易性金融资产+可供出售金融资产+持有至到期投资+长期股权投资+债权投资+其他债权投资+其他权益工具投资） / ∑所有者权益合计 |
| 61 | AdvanceReceToTOR | 预收账款/营业收入TTM(%) | number(12,4) | Y |  |
| 62 | AccountReceToTOR | 应收账款/营业收入TTM(%) | number(12,4) | Y |  |
| 63 | InsertTime | 发布时间 | date | N |  |
| 64 | UpdateTime | 修改时间 | date | N |  |
| 65 | JSID | JSID | number(19) | N |  |

**常量关联**:

- `Standard`: 行业划分标准(Standard)与(CT_SystemConst)表中的DM字段关联，令LB = 1081 AND DM IN (41)，得到行业划分标准的具体描述：41-申万行业分类2021版。

---

## LC_ExgIndChange — 公司行业变更表

**描述**: 内容说明：
本表记录上市公司从上市至今，由于主营业务变更导致的所属行业变化情况，采用同一行业分类标准，对其历史变更进行人为追溯，以便投资者进行公司数据回测，或开展行业估值、财务等数据的计算。
本表对公司所属行业的变更情况尽量参照原行业分类发布公司的披露数据，并对其新旧分类标准的不同之处加以判断，结合公司实际业务的变化，逐一进行人工比对，用最新的行业标准反映公司历史上的行业变更情况。
数据范围：A股上市公司
信息来源：公司公告、聚源整理。

- 数据范围: A股上市公司。
- 更新频率: 日更新

**字段 (19)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | CompanyCode | 公司代码 | number(10) | N | 公司代码（CompanyCode）：与“证券主表（SecuMain）”中的“公司代码（CompanyCode）”关联，得到上市公司的交易代码、简称等。 |
| 3 | InfoPublDate | 信息发布日期 | date | N |  |
| 4 | InfoSource | 信息来源 | varchar2(100) | Y |  |
| 5 | Standard | 行业划分标准 | number(10) | N | 41-申万行业分类(2021版) |
| 6 | Industry | 所属行业 | number(10) | N | 当Standard=41时，与“行业类别表”的“行业内部编码（IndustryNum）”关联 |
| 7 | IfExecuted | 是否执行 | number(10) | N | 是否执行（IfExecuted），该字段固定以下常量：1-是；2-否 |
| 8 | CancelDate | 取消日期 | date | Y |  |
| 9 | FirstIndustryCode | 一级行业代码 | varchar2(20) | Y |  |
| 10 | FirstIndustryName | 一级行业名称 | varchar2(100) | Y |  |
| 11 | SecondIndustryCode | 二级行业代码 | varchar2(20) | Y |  |
| 12 | SecondIndustryName | 二级行业名称 | varchar2(100) | Y |  |
| 13 | ThirdIndustryCode | 三级行业代码 | varchar2(20) | Y |  |
| 14 | ThirdIndustryName | 三级行业名称 | varchar2(100) | Y |  |
| 15 | FourthIndustryCode | 四级行业代码 | varchar2(20) | Y |  |
| 16 | FourthIndustryName | 四级行业名称 | varchar2(100) | Y |  |
| 17 | InsertTime | 发布时间 | date | N |  |
| 18 | UpdateTime | 修改日期 | date | N |  |
| 19 | JSID | JSID | number(19) | N |  |
