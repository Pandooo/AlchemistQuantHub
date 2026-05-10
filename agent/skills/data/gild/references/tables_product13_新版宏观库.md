# 新版宏观库

> 产品 ID: 13 | 分类 ID: 252
> 探索时间: 2026-04-02 12:46
> 表数量: 12

## 表一览

| ID | 表名 | 中文名 | 字段数 | 数据范围 | 更新频率 |
|---:|------|--------|-------:|---------|---------|
| 1012 | C_ED_CustomsData | 宏观海关贸易数据 | 8 |  | 不定期更新 |
| 1013 | C_ED_IndFinData | 宏观行业财务数据 | 8 |  | 月/季更新 |
| 1014 | C_ED_RegEconData | 宏观区域经济数据 | 8 |  | 月/年更新 |
| 1017 | C_ED_MacroIndicatorData | 宏观基础指标数据 | 8 |  | 不定期更新 |
| 1040 | C_ED_IDXSystemConst | 宏观指标系统常量表 | 12 |  | 不定期更新 |
| 1041 | C_ED_IndicatorDimension | 宏观指标维度表 | 8 |  | 不定期更新 |
| 1042 | C_ED_IndicatorMain | 宏观指标主表 | 19 |  | 不定期更新 |
| 1047 | C_ED_CalIndData | 经济日历指标数据表 | 15 |  | 日更新 |
| 1050 | C_ED_CalEvntHol | 经济日历事件假期表 | 9 |  | 日更新 |
| 1051 | C_ED_ConExpVal | 新宏观一致性预期 | 18 |  | 月/季更新 |
| 1055 | C_ED_CorpPerfEval | 企业绩效评价标准值(新) | 45 |   | 年更新 |
| 1163 | C_ED_IndicatorTree | 宏观指标树 | 13 |  | 不定期更新 |

---

## C_ED_CustomsData — 宏观海关贸易数据

**描述**: 收录宏观海关贸易相关时间序列数据

- 数据范围: 
- 更新频率: 不定期更新

**字段 (8)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | IndicatorCode | 指标代码 | number(10) | N | 指标代码（IndicatorCode）：与“宏观指标主表（C_ED_IndicatorMain）”中的“指标代码（IndicatorCode）” 关联，得到宏观指标的基础信息。 |
| 3 | InfoPublDate | 信息发布日期 | date | Y |  |
| 4 | EndDate | 截止日期 | date | N |  |
| 5 | DataValue | 指标数据 | number(28,6) | Y |  |
| 6 | PowerNumber | 量纲系数 | number(5) | Y | 量纲系数(PowerNumber):量纲系数是指'单位代码(披露)(UnitCodeReport)'与'单位代码（UnitCode）'之间的对数函数转换关系。例如：若聚源数据按照元展示，数据源按百万公布，即10的6次方，则此处存的是6... |
| 7 | UpdateTime | 更新时间 | date | N |  |
| 8 | JSID | JSID | number(19) | N |  |

---

## C_ED_IndFinData — 宏观行业财务数据

**描述**: 收录宏观行业财务数据

- 数据范围: 
- 更新频率: 月/季更新

**字段 (8)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | IndicatorCode | 指标代码 | number(10) | N | 指标代码（IndicatorCode）：与“宏观指标主表（C_ED_IndicatorMain）”中的“指标代码（IndicatorCode）” 关联，得到宏观指标的基础信息。 |
| 3 | InfoPublDate | 信息发布日期 | date | Y |  |
| 4 | EndDate | 截止日期 | date | N |  |
| 5 | DataValue | 指标数据 | number(28,6) | Y |  |
| 6 | PowerNumber | 量纲系数 | number(5) | Y | 量纲系数(PowerNumber):量纲系数是指'单位代码(披露)(UnitCodeReport)'与'单位代码（UnitCode）'之间的对数函数转换关系。例如：若聚源数据按照元展示，数据源按百万公布，即10的6次方，则此处存的是6... |
| 7 | UpdateTime | 更新时间 | date | N |  |
| 8 | JSID | JSID | number(19) | N |  |

---

## C_ED_RegEconData — 宏观区域经济数据

**描述**: 收录宏观区域经济时间序列数据

- 数据范围: 
- 更新频率: 月/年更新

**字段 (8)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | IndicatorCode | 指标代码 | number(10) | N | 指标代码（IndicatorCode）：与“宏观指标主表（C_ED_IndicatorMain）”中的“指标代码（IndicatorCode）” 关联，得到宏观指标的基础信息。 |
| 3 | InfoPublDate | 信息发布日期 | date | Y |  |
| 4 | EndDate | 截止日期 | date | N |  |
| 5 | DataValue | 指标数据 | number(28,6) | Y |  |
| 6 | PowerNumber | 量纲系数 | number(5) | Y | 量纲系数(PowerNumber):量纲系数是指'单位代码(披露)(UnitCodeReport)'与'单位代码（UnitCode）'之间的对数函数转换关系。例如：若聚源数据按照元展示，数据源按百万公布，即10的6次方，则此处存的是6... |
| 7 | UpdateTime | 更新时间 | date | N |  |
| 8 | JSID | JSID | number(19) | N |  |

---

## C_ED_MacroIndicatorData — 宏观基础指标数据

**描述**: 收录宏观基础指标时间序列数据

- 数据范围: 
- 更新频率: 不定期更新

**字段 (8)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | IndicatorCode | 指标代码 | number(10) | N | 指标代码（IndicatorCode）：与“宏观指标主表（C_ED_IndicatorMain）”中的“指标代码（IndicatorCode）” 关联，得到宏观指标的基础信息。 |
| 3 | InfoPublDate | 信息发布日期 | date | Y |  |
| 4 | EndDate | 截止日期 | date | Y |  |
| 5 | DataValue | 指标数据 | number(28,6) | Y |  |
| 6 | PowerNumber | 量纲系数 | number(5) | Y | 量纲系数(PowerNumber):量纲系数是指'单位代码(披露)(UnitCodeReport)'与'单位代码（UnitCode）'之间的对数函数转换关系。例如：若聚源数据按照元展示，数据源按百万公布，即10的6次方，则此处存的是6... |
| 7 | UpdateTime | 更新时间 | date | N |  |
| 8 | JSID | JSID | number(19) | N |  |

---

## C_ED_IDXSystemConst — 宏观指标系统常量表

**描述**: 收录宏观指标的常量

- 数据范围: 
- 更新频率: 不定期更新

**字段 (12)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | LB | 常量分类编码 | number(10) | N |  |
| 3 | LBMC | 常量分类名称 | varchar2(50) | N |  |
| 4 | DM | 常量代码 | number(10) | N |  |
| 5 | MS | 常量描述 | varchar2(300) | N |  |
| 6 | FJD | 父级代码 | number(10) | Y |  |
| 7 | IVALUE | 预留标志位(整形值) | number(10) | Y |  |
| 8 | FVALUE | 预留标志位(浮点值) | float | Y |  |
| 9 | DVALUE | 预留标志位(日期值) | date | Y |  |
| 10 | CVALUE | 预留标志位(字符值) | varchar2(500) | Y |  |
| 11 | UpdateTime | 修改日期 | date | N |  |
| 12 | JSID | JSID | number(19) | N |  |

---

## C_ED_IndicatorDimension — 宏观指标维度表

**描述**: 收录宏观指标的维度信息

- 数据范围: 
- 更新频率: 不定期更新

**字段 (8)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | IndicatorCode | 指标代码 | number(10) | N | 指标代码(IndicatorCode)：与"宏观指标主表(C_ED_IndicatorMain)"中的“指标代码(IndicatorCode)" 关联，得到宏观指标的基础信息。 |
| 3 | CategoryCode | 维度类别 | number(10) | N |  |
| 4 | CategoryName | 维度类别名称 | varchar2(50) | Y |  |
| 5 | DimensionCode | 维度代码 | number(10) | N | 维度代码(DimensionCode)：当维度类别(CategoryCode)=13时，维度代码(DimensionCode)与"国家城市代码表(LC_AreaCode)"中的"地区内部编码(AreaInnerCode)" 关联，得到... |
| 6 | DimensionName | 维度名称 | varchar2(300) | Y |  |
| 7 | UpdateTime | 更新时间 | date | N |  |
| 8 | JSID | JSID | number(19) | N |  |

---

## C_ED_IndicatorMain — 宏观指标主表

**描述**: 收录宏观指标信息，包括指标名称、各种维度。

- 数据范围: 
- 更新频率: 不定期更新

**字段 (19)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | IndicatorCode | 指标代码 | number(10) | N | 指标代码(IndicatorCode)：宏观指标聚源自编内码 |
| 3 | IndicatorName | 指标名称 | varchar2(300) | Y |  |
| 4 | InfoSourceCode | 信息来源代码 | number(10) | Y |  |
| 5 | InfoSource | 信息来源 | varchar2(50) | Y |  |
| 6 | PowerNumber | 量纲系数 | number(5) | Y | 量纲系数(PowerNumber):量纲系数是指'单位代码(披露)(UnitCodeReport)'与'单位代码（UnitCode）'之间的对数函数转换关系。例如：若聚源数据按照元展示，数据源按百万公布，即10的6次方，则此处存的是6。 |
| 7 | IndiDimension | 指标维度 | varchar2(500) | Y | 指标维度(IndiDimension)：宏观指标所有维度的代码序列 |
| 8 | IndiCategory | 指标类别 | number(10) | Y | 指标类别(IndiCategory)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 1001，得到指标类别的具体描述：22-时间期限，100101-国民经济核算，100102-人口，100103-综合，10... |
| 9 | IndiState | 指标状态 | number(3) | Y | 指标状态(IndiState)，该字段固定以下常量：1-有效  ；5-终止  |
| 10 | BeginDate | 起始日期 | date | Y |  |
| 11 | EndDate | 截止日期(最新日期) | date | Y |  |
| 12 | UnitCode | 单位代码 | number(10) | Y | 单位代码(UnitCode)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 17，得到单位代码的具体描述，该字段为聚源宏观数据的展示单位： |
| 13 | UnitCodeReport | 单位代码(披露) | number(10) | Y | 单位代码(披露)(UnitCodeReport)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 17，得到单位代码(披露)的具体描述，该字段为指标数据源直接披露的单位描述： |
| 14 | DisclosureFrequency | 数据披露频率 | number(10) | Y | 数据披露频率(DisclosureFrequency)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 11，得到数据披露频率的具体描述：1-日，7-周，10-旬，14-双周，30-月，90-季，180-半年... |
| 15 | DataTable | 数据目标表 | number(10) | Y | 数据目标表(DataTable)，该字段为指标对应的所在数据表，固定以下常量：1-宏观基础指标数据表(C_ED_MacroIndicatorData)；2-宏观海关贸易数据表(C_ED_CustomsData)；3-宏观行业财务数据表... |
| 16 | IndiRemark | 备注 | varchar2(2000) | Y | 备注(IndiRemark)：记录指标的计算公式，数据定义等。部分重复指标会在此字段标注为“与xx重复”并逐步停更，查询时可限制该字段检索 |
| 17 | UpdateTime | 更新时间 | date | N |  |
| 18 | JSID | JSID | number(19) | N |  |
| 19 | InsertTime | 发布时间 | date | Y |  |

**常量关联**:

- `IndiCategory`: 指标类别(IndiCategory)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 1001，得到指标类别的具体描述：22-时间期限，100101-国民经济核算，100102-人口，100103-综合，100104-就业人员和职工工资，100105-固定资产投资，100106-对内贸易，100107-对外经济贸易，100108-能源，100109-财政，100110-价
- `UnitCode`: 单位代码(UnitCode)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 17，得到单位代码的具体描述，该字段为聚源宏观数据的展示单位：
- `UnitCodeReport`: 单位代码(披露)(UnitCodeReport)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 17，得到单位代码(披露)的具体描述，该字段为指标数据源直接披露的单位描述：
- `DisclosureFrequency`: 数据披露频率(DisclosureFrequency)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 11，得到数据披露频率的具体描述：1-日，7-周，10-旬，14-双周，30-月，90-季，180-半年，365-年，999-不定期。

---

## C_ED_CalIndData — 经济日历指标数据表

**描述**: 收录各国重点宏观指标的即时数据，以经济日历方式呈现

- 数据范围: 
- 更新频率: 日更新

**字段 (15)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | IndicatorName | 指标名称 | varchar2(200) | N |  |
| 3 | OccurDate | 发生日期 | date | N |  |
| 4 | OccurTime | 发生时间 | varchar2(20) | Y |  |
| 5 | HomeCountry | 所属国家/地区 | number(10) | Y | 所属国家/地区(HomeCountry)与(CT_SystemConst)表中的DM字段关联，令LB = 1023，得到所属国家/地区的具体描述：3-中国港澳台，4-中东地区，7-国际，100-亚洲，101-阿富汗，102-巴林，10... |
| 6 | IndicatorFormer | 指标前值 | varchar2(100) | Y |  |
| 7 | IndicatorForecast | 指标预测值 | varchar2(100) | Y |  |
| 8 | IndicatorFact | 指标实际值 | varchar2(100) | Y |  |
| 9 | Importance | 数据重要性 | number(10) | Y | 数据重要性(Importance)与(CT_SystemConst)表中的DM字段关联，令LB = 1364 and DM in (1,2,3)，得到数据重要性的具体描述：1-★，2-★★，3-★★★。 |
| 10 | PositiveEffect | 利多品种 | varchar2(50) | Y | 利多品种(PositiveEffect)：该指标公布将会利多的外汇、大宗商品等品种 |
| 11 | NegativeEffect | 利空品种 | varchar2(50) | Y | 利空品种(NegativeEffect)：该指标公布将会利空的外汇、大宗商品等品种 |
| 12 | DataSource | 数据来源 | varchar2(30) | Y |  |
| 13 | IndicatorCode | 指标代码 | number(10) | Y |  |
| 14 | UpdateTime | 更新时间 | date | N |  |
| 15 | JSID | JSID | number(19) | N |  |

**常量关联**:

- `HomeCountry`: 所属国家/地区(HomeCountry)与(CT_SystemConst)表中的DM字段关联，令LB = 1023，得到所属国家/地区的具体描述：3-中国港澳台，4-中东地区，7-国际，100-亚洲，101-阿富汗，102-巴林，103-孟加拉国，104-不丹，105-文莱，106-缅甸，107-柬埔寨，108-塞浦路斯，109-朝鲜，110-中国香港，111-印度，112-印度尼西亚，113-伊
- `Importance`: 数据重要性(Importance)与(CT_SystemConst)表中的DM字段关联，令LB = 1364 and DM in (1,2,3)，得到数据重要性的具体描述：1-★，2-★★，3-★★★。

---

## C_ED_CalEvntHol — 经济日历事件假期表

**描述**: 收录经济日历中的各国财经大事件及假期预告

- 数据范围: 
- 更新频率: 日更新

**字段 (9)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | OccurDate | 发生日期 | date | N |  |
| 3 | OccurTime | 发生时间 | varchar2(20) | Y |  |
| 4 | Currency | 所属货币 | number(10) | Y | 所属货币(Currency)与(CT_SystemConst)表中的DM字段关联，令LB = 1068，得到所属货币的具体描述：1000-美元，1001-美分，1002-美元(次日)，1003-美元(同日)，1100-港元，1110-... |
| 5 | EventHoliday | 具体事件假期 | varchar2(300) | N |  |
| 6 | DataSource | 数据来源 | varchar2(30) | Y |  |
| 7 | UpdateTime | 修改时间 | date | N |  |
| 8 | JSID | JSID | number(19) | N |  |
| 9 | Country | 国家 | number(10) | Y |  |

**常量关联**:

- `Currency`: 所属货币(Currency)与(CT_SystemConst)表中的DM字段关联，令LB = 1068，得到所属货币的具体描述：1000-美元，1001-美分，1002-美元(次日)，1003-美元(同日)，1100-港元，1110-印度卢比，1120-印度尼西亚卢比，1130-伊朗里亚尔，1140-波兰兹罗提，1150-匈牙利福林，1160-日本元，1161-欧洲日元(离岸)，1170-约旦第纳

---

## C_ED_ConExpVal — 新宏观一致性预期

**描述**: 收录新宏观指标的一致性预期数据

- 数据范围: 
- 更新频率: 月/季更新

**字段 (18)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | IndicatorCode | 指标代码 | number(10) | N | 指标代码(IndicatorCode)：与“宏观指标主表(C_ED_IndicatorMain)”中的“指标代码(IndicatorCode)” 关联，得到宏观指标的基础信息。 |
| 3 | IndicatorName | 指标名称 | varchar2(300) | Y |  |
| 4 | IndiDimension | 指标维度 | varchar2(300) | Y | 指标维度(IndiDimension)：宏观指标所有维度的代码序列 |
| 5 | InfoPublDate | 信息发布日期 | date | Y |  |
| 6 | BeginDate | 起始日期 | date | Y |  |
| 7 | EndDate | 截止日期 | date | Y |  |
| 8 | DataValue | 指标数据 | number(19,6) | Y |  |
| 9 | UnitCodeReport | 单位代码(披露) | number(10) | Y | 单位代码(披露)(UnitCodeReport)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 17，得到单位代码(披露)的具体描述：1-%，3--，4-‰，5-百分点，6-百万盎司，7-百万吨公里，8-百... |
| 10 | UnitCode | 单位代码 | number(10) | Y | 单位代码(UnitCode)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 17，得到单位代码的具体描述：1-%，3--，4-‰，5-百分点，6-百万盎司，7-百万吨公里，8-百万个，9-百万美元，10-百... |
| 11 | PowerNumber | 量纲系数 | number(19,4) | Y | 量纲系数(PowerNumber)：聚源宏观数据都存放最小单位数据，此字段对应展示单位。例如：如果数据按百万公布，最小单位为元，即10的6次方，则此处存的是1000000。  |
| 12 | DisclosureFrequency | 数据披露频率 | number(10) | Y | 数据披露频率(DisclosureFrequency)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 11，得到数据披露频率的具体描述：1-日，7-周，10-旬，14-双周，30-月，90-季，180-半年... |
| 13 | InfoSource | 信息来源 | varchar2(255) | Y |  |
| 14 | InfoSourceCode | 信息来源代码 | number(10) | Y |  |
| 15 | IndiState | 指标状态 | number(10) | Y | 指标状态(IndiState)，该字段固定以下常量：1-有效，5-终止 |
| 16 | IndiRemark | 备注 | varchar2(500) | Y |  |
| 17 | UpdateTime | 更新时间 | date | N |  |
| 18 | JSID | JSID | number(19) | N |  |

**常量关联**:

- `UnitCodeReport`: 单位代码(披露)(UnitCodeReport)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 17，得到单位代码(披露)的具体描述：1-%，3--，4-‰，5-百分点，6-百万盎司，7-百万吨公里，8-百万个，9-百万美元，10-百万人次，11-百万人公里，12-百万只，13-本，14-标台，15-部，16-部/百人，17-册，18-处，19-次，20-次/年，21-
- `UnitCode`: 单位代码(UnitCode)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 17，得到单位代码的具体描述：1-%，3--，4-‰，5-百分点，6-百万盎司，7-百万吨公里，8-百万个，9-百万美元，10-百万人次，11-百万人公里，12-百万只，13-本，14-标台，15-部，16-部/百人，17-册，18-处，19-次，20-次/年，21-对，22-对千米，23-吨，
- `DisclosureFrequency`: 数据披露频率(DisclosureFrequency)与(C_ED_IDXSystemConst)表中的DM字段关联，令LB = 11，得到数据披露频率的具体描述：1-日，7-周，10-旬，14-双周，30-月，90-季，180-半年，365-年，999-不定期。

---

## C_ED_CorpPerfEval — 企业绩效评价标准值(新)

**描述**: 收录企业绩效评价标准值数据

- 数据范围:  
- 更新频率: 年更新

**字段 (45)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | IndicatorYear | 指标年份 | number(10) | Y |  |
| 3 | IndicatorRange | 指标范围 | number(10) | Y | 指标范围(IndicatorRange)与(CT_SystemConst)表中的DM字段关联，令LB = 1713，得到指标范围的具体描述：1-全行业，2-大型企业，3-中型企业，4-小型企业，5-地方国有企业，6-国际企业。 |
| 4 | Industry | 所属行业 | number(10) | Y | 所属行业(Industry)与(CT_SystemConst)表中的DM字段关联，令LB = 1715，得到所属行业的具体描述：110000-工业，110100-煤炭工业，110200-石油石化工业，110201-天然原油和天然气开采... |
| 5 | IndicatorType | 指标类型 | number(10) | Y | 指标类型(IndicatorType)与(CT_SystemConst)表中的DM字段关联，令LB = 1714 ，得到指标类型的具体描述：1-优秀值，2-良好值，3-平均值，4-较低值，5-较差值。 |
| 6 | ROE | 净资产收益率(%) | number(8,4) | Y |  |
| 7 | ROA | 总资产收益率(%) | number(8,4) | Y |  |
| 8 | OPRatio | 销售(营业)利润率(%) | number(8,4) | Y |  |
| 9 | SurplusCSHCOVRGRto | 盈余现金保障倍数 | number(8,4) | Y |  |
| 10 | TotalProfitCostRto | 成本费用利润率(%) | number(8,4) | Y |  |
| 11 | CapitalReturn | 资本收益率(%) | number(8,4) | Y |  |
| 12 | TotalAssetTRate | 总资产周转率(次) | number(8,4) | Y |  |
| 13 | AcctReceivableR | 应收账款周转率(次) | number(8,4) | Y |  |
| 14 | BadAssetRatioNew | 不良资产比率(新制度)(%) | number(8,4) | Y |  |
| 15 | CurrentTRate | 流动资产周转率(次) | number(8,4) | Y |  |
| 16 | OperCashInToAsset | 资产现金回收率(%) | number(8,4) | Y |  |
| 17 | DebtAssetsRatio | 资产负债率(%) | number(8,4) | Y |  |
| 18 | IntEarnedMultiple | 已获利息倍数 | number(8,4) | Y |  |
| 19 | QuickRatio | 速动比率(%) | number(8,4) | Y |  |
| 20 | OpeCashInToCurDebt | 现金流动负债比率(%) | number(8,4) | Y |  |
| 21 | IntBearingDebtRto | 带息负债比率(%) | number(8,4) | Y |  |
| 22 | OrDebtRatio | 或有负债比率(%) | number(8,4) | Y |  |
| 23 | SalesGrowthRatio | 销售(营业)增长率(%) | number(8,4) | Y |  |
| 24 | EquityGrowRate | 资本保值增值率(%) | number(8,4) | Y |  |
| 25 | ProfitOnSaleGrowth | 销售(营业)利润增长率(%) | number(8,4) | Y |  |
| 26 | TotalAssetGrowRate | 总资产增长率(%) | number(8,4) | Y |  |
| 27 | TechnicalInputRto | 技术投入比率(%) | number(8,4) | Y |  |
| 28 | InventoryTRate | 存货周转率(次) | number(8,4) | Y |  |
| 29 | CapitalAccumRto | 资本积累率(%) | number(8,4) | Y |  |
| 30 | ThreeYrAvCapGrowRt | 三年资本平均增长率(%) | number(8,4) | Y |  |
| 31 | ThreeYrAvSaleGrowRt | 三年销售平均增长率(%) | number(8,4) | Y |  |
| 32 | BadAssetRatioOld | 不良资产比率(旧制度)(%) | number(8,4) | Y |  |
| 33 | AcctReceivableInvToCARto | 两金占流动资产比重(%) | number(8,4) | Y |  |
| 34 | EconGrowthRate | 经济增加值率(%) | number(8,4) | Y |  |
| 35 | CostRevenueRatio | 成本费用占营业总收入比重(%) | number(8,4) | Y |  |
| 36 | EBITDARate | EBITDA率(%) | number(8,4) | Y |  |
| 37 | RDInputRatio | 研发经费投入强度(%) | number(8,4) | Y |  |
| 38 | LabourProductivity | 全员劳动生产率(万元/人) | number(8,4) | Y |  |
| 39 | RevenueCashRatio | 营业现金比率(%) | number(8,4) | Y |  |
| 40 | StateOwnedROIC | 国有资本回报率(%) | number(8,4) | Y |  |
| 41 | CostForPerhundredIncome | 百元收入支付的成本费用(元) | number(8,4) | Y |  |
| 42 | TotalProfeiGrowRate | 利润总额增长率(%) | number(8,4) | Y |  |
| 43 | TotalOpeRevGrowRate | 营业总收入增长率(%) | number(8,4) | Y |  |
| 44 | UpdateTime | 修改时间 | date | N |  |
| 45 | JSID | JSID | number(19) | N |  |

**常量关联**:

- `IndicatorRange`: 指标范围(IndicatorRange)与(CT_SystemConst)表中的DM字段关联，令LB = 1713，得到指标范围的具体描述：1-全行业，2-大型企业，3-中型企业，4-小型企业，5-地方国有企业，6-国际企业。
- `Industry`: 所属行业(Industry)与(CT_SystemConst)表中的DM字段关联，令LB = 1715，得到所属行业的具体描述：110000-工业，110100-煤炭工业，110200-石油石化工业，110201-天然原油和天然气开采业，110202-石油加工及炼焦业，110300-冶金工业，110301-黑色金属矿采选业，110302-有色金属矿采选业，110303-黑色金属冶炼业，110304
- `IndicatorType`: 指标类型(IndicatorType)与(CT_SystemConst)表中的DM字段关联，令LB = 1714 ，得到指标类型的具体描述：1-优秀值，2-良好值，3-平均值，4-较低值，5-较差值。

---

## C_ED_IndicatorTree — 宏观指标树

**描述**: 收录各类宏观指标的树形目录结构

- 数据范围: 
- 更新频率: 不定期更新

**字段 (13)**:

| # | 列名 | 中文名 | 类型 | 可空 | 备注 |
|--:|------|--------|------|:----:|------|
| 1 | ID | ID | number(19) | N |  |
| 2 | NodeCode | 节点代码 | number(10) | N | 节点代码（NodeCode）：宏观指标树节点代码。当“节点类型（NoteCategory）”= 2-叶节点时，节点代码是一个宏观指标代码。此时与“宏观指标主表（C_ED_IndicatorMain）”中的“指标代码（Indicator... |
| 3 | NodeName | 节点名称 | varchar2(300) | Y |  |
| 4 | NodeAbbr | 节点简称 | varchar2(300) | Y |  |
| 5 | ChiSpelling | 拼音简称 | varchar2(150) | Y |  |
| 6 | ParentNode | 父节点代码 | number(10) | Y | 父节点代码（ParentNode）：与“宏观指标树（C_ED_IndicatorTree）”中的“节点代码（NodeCode）”关联，得到上一级节点的信息。 |
| 7 | BrotherNo | 同一层级序号 | number(10) | Y | 同一层级序号（BrotherNo）：同级兄弟节点序号。 |
| 8 | LevelNumber | 层级深度 | number(3) | Y |  |
| 9 | NoteCategory | 节点类型 | number(3) | Y | 节点类型（NoteCategory），该字段固定以下常量：0-根节点；1-中间节点；2-叶节点 。 |
| 10 | NodeState | 节点状态 | number(3) | Y | 节点状态（NodeState），该字段固定以下常量：1-有效 ； 5-终止。 |
| 11 | VersionCode | 版本类别 | number(10) | Y | 版本类别（VersionCode），该字段固定以下常量：3401-宏观树形表-2011版；3402-宏观树形表-2020版。 |
| 12 | UpdateTime | 更新时间 | date | N |  |
| 13 | JSID | JSID | number(19) | N |  |
