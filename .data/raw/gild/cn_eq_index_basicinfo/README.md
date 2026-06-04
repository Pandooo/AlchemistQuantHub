---
matrix_schema:
  symbol_col: secucode
  form: OV
  field_roles:
    symbol: secucode
---

# cn_eq_index_basicinfo — 指数基本信息

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

全资产类指数的基础静态档案, 含发布/编制机构、基日基点、加权方式、成分证券类别/市场/数量等。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_IndexBasicInfo (table_id=295) + SecuMain (table_id=27) |
| 导出脚本 | gild_export.py (key=index_basic) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 全资产类指数 (股票/债券/基金/期货/商品/外汇等, SecuCategory=4) |
| 时间 | snapshot (无时间序列, 仅 basedate/pubdate 里程碑) |
| 频率 | 全量快照, 不定时更新 |

## 3. 数据组织形式

OV (单帧 snapshot) — 一行一个指数, 无时间维度。代码 + 名称双轨呈现 (indextype + index_type_name 等)。

## 4. 主键与唯一性

业务主键: `(secucode)` — 47,210 行唯一。

## 5. 注意事项

1. 名实不符 — 目录名暗示 A 股指数, 实际含全资产类指数; A 股指数需自加 componenttype IN (1000,1001) 过滤
2. exchange 大量 NULL — 仅 693/47,210 行非空 (仅识别 SH/SZ), 非沪深指数一律 NULL
3. secumarket 列是 ib.SecuMarket (成份证券市场, LB=2015), 不是 sm.SecuMarket (上市市场, LB=201), 不可混用
4. snapshot 无时间序列 — 历史某日的成分数/加权方式需走 LC_IndexComponent 等历史变更表

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 47,210 |
| 列数 | 36 |

## 字段定义

> 列: `列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出`
> 备注列保留官方 `[注N]` 编号 + 完整中文枚举映射 (单元格内换行用 `<br>`)。

### Group: SecuMain 列 (sm.*)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| SecuCode | secucode | varchar2(30) | True | 证券代码 | 主键; sm.SecuCode 直出, 指数 6 位数字代码 | ✅ |
| SecuAbbr | secuabbr | varchar2(100) | True | 证券简称 | sm.SecuAbbr 直出 | ✅ |
| (派生) | exchange | varchar2(2) | True | 交易所 | SQL 派生: `CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' END`; 非沪深一律 NULL (本地 47,210 行中仅 693 行非空) | ✅ |

### Group: LC_IndexBasicInfo 列 (ib.*)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | id | number(19) | False | ID | ib.ID, 表主键, 不参与业务关联 | ✅ |
| IndexCode | indexcode | number(10) | False | 指数内部编码 | [注1] 与 SecuMain.InnerCode 关联得到指数代码、简称 | ✅ |
| IndustryStandard | industrystandard | number(10) | True | 行业标准 | [注2] 与 CT_SystemConst (LB=1081) 关联; 取值: 1-CSRC行业分类, 3-中信行业分类, 5-SSE行业分类, 6-聚源行业分类(旧), 7-SSE-GICS, 9-申万行业分类, 12-中证指数行业分类, 13-中信标普GICS, 14-新华ICB, 20-国证行业分类, 24-申万行业分类2014版, 28-中证指数行业分类(2016版), 30-聚源行业分类2016, 37-中信行业2019分类, 38-申万行业分类(新), 40-中证指数行业分类(2021版), 44-中国上市公司协会上市公司行业统计分类指引, 49-长江行业分类, 51-高技术产业(制造业)分类(2017), 52-高技术产业(服务业)分类(2018), 53-知识产权(专利)密集型产业统计分类(2019), 54-农业及相关产业统计分类(2020), 55-养老产业统计分类(2020), 56-数字经济及其核心产业统计分类(2021), 57-GICS全球行业分类标准, 58-绿色低碳转型产业指导目录(2024年版), 59-绿色金融支持项目目录(2025年版), 60-工业战略性新兴产业分类目录(2023), 61-全国乡村重点产业指导目录(2021年版), 100-恒生行业分类 | ✅ |
| IndustryType | industrytype | number(10) | True | 行业类别 | [注3] 多分支关联: IndustryStandard ∈ (1,3,5,6,7,9,12,20,24,28,30,37,44,49) → CT_IndustryType.IndustryNum + Standard=IndustryStandard; IndustryStandard=13 → CT_IndustryType.IndustryNum + Standard=6; IndustryStandard ∈ (38,40) → CT_IndustryType.IndustryCode + Standard=IndustryStandard; IndustryStandard=14 → CT_SystemConst.DM (LB=1529); IndustryStandard=100 → HK_IndustryCategory.IndustryNum (Standard=100) | ✅ |
| PubOrgName | puborgname | varchar2(200) | True | 发布机构名称 | ib.PubOrgName 直出 | ✅ |
| CreatIndexOrgName | creatindexorgname | varchar2(200) | True | 编制机构名称 | ib.CreatIndexOrgName 直出 | ✅ |
| PubDate | pubdate | date | True | 发布日期 | value_rate 52.45% | ✅ |
| BaseDate | basedate | date | True | 基日 | value_rate 92.06% | ✅ |
| BasePoint | basepoint | number(16,4) | True | 基点(点) | value_rate 91.97% | ✅ |
| WAMethod | wamethod | number(10) | True | 加权方式 | [注4] 与 CT_SystemConst (LB=1265) 关联; 取值: 1-持仓市值加权, 2-产量加权, 3-自由流通市值加权, 6-分档自由流通市值加权, 7-调整自由流通市值加权, 33-债券发行量加权, 34-债券流通托管量加权, 41-调整流通市值加权, 42-流通市值加权, 43-总市值加权, 44-风格评分加权法, 45-基本面加权, 46-等权, 47-股息加权, 48-市盈率加权, 49-流动性加权, 51-消费量加权, 52-波动率倒数加权, 53-固定权重, 55-贝塔系数加权, 56-收益率加权, 57-调整总市值加权, 60-等风险加权, 61-ESG评分加权, 62-持股金额加权, 64-消费金额加权, 65-债券余额加权, 66-份额加权 | ✅ |
| IndexType | indextype | number(10) | True | 指数类别 | [注5] 与 CT_SystemConst (LB=1266) 关联; 取值: 10-综合类指数, 30-行业类指数, 42-策略类指数, 43-风格类指数, 44-主题类指数, 45-基金类指数, 46-债券类指数, 47-规模类指数, 50-期货类指数, 57-其他类指数, 60-多资产指数, 61-外汇指数 | ✅ |
| PubIndexType | pubindextype | number(10) | True | 指数类别(发布机构) | [注6] 与 CT_SystemConst (LB=1266 AND DM>100) 关联; 取值过多 (见官方字典 295), 例: 121xxx 申万系列, 131xxx 国证旧版, 141xxx 天相, 161xxx 中信, 461xxx 中债, 471xxx 中证, 481xxx 恒生, 491xxx 央视/国证, 501xxx 华证, 511xxx 聚源, 515xxx 聚源可转债, 516001 聚源基金分类, 601xxx 长江 | ✅ |
| IndexSeries | indexseries | number(10) | True | 指数系列 | [注7] 与 CT_SystemConst (LB=2395) 关联; 取值: 101000-中证系列, 101100-上证系列, 101200-新三板系列, 101300-中华交易系列, 101400-AMAC系列, 101600-北证系列, 201000-国证系列, 201100-深证系列, 201200-央视指数, 201300-国际合作 | ✅ |
| IndexPriceType | indexpricetype | number(10) | True | 指数计算类别 | [注8] 与 CT_SystemConst (LB=2012) 关联; 取值: 1-价格指数, 2-全收益指数, 3-净收益指数, 4-股息点指数, 5-成交量指数, 6-全价指数, 7-利息及再投资指数 | ✅ |
| IndexDesignType | indexdesigntype | number(10) | True | 指数设计类别 | [注9] 与 CT_SystemConst (LB=2013) 关联; 取值: 1-主指数, 2-衍生指数 | ✅ |
| Relationship | relationship | number(10) | True | 与主指数关系 | [注10] 与 CT_SystemConst (LB=2014) 关联; 取值: 1-币种不同, 2-分红规则不同, 3-分红规则和币种都不同, 4-税后分红, 5-主指数, 6-待偿期限不同, 7-分红规则和待偿期限都不同, 8-税后分红和待偿期限不同, 9-对冲指数, 30-转发指数, 31-加权方式不同 | ✅ |
| RelaMainIndexCode | relamainindexcode | varchar2(20) | True | 对应主指数代码 | value_rate 67.51% | ✅ |
| RelaMainCode | relamaincode | number(10) | True | 对应主指数内码 | [注11] 个数<7 位 → SecuMain.InnerCode 关联得指数代码/简称; 否则 → HK_SecuMain.InnerCode 关联; 空或等于 IndexCode 表示该指数为主指数; 多层衍生时维护权重一致前提下"层级最远的主指数 (最上级)", 对冲指数和等权指数特别处理为"层级最近的主指数" | ✅ |
| ComponentType | componenttype | number(10) | True | 成份证券类别 | [注12] 与 CT_SystemConst (LB=1008) 关联; 取值: 1000-股票, 1001-A股, 1003-B股, 1004-H股, 1005-红筹股, 1300-基金, 1301-封闭式基金, 1303-开放式基金, 1500-债券, 1503-国债, 1506-企债, 1509-金融债, 1515-可转债, 1521-资产证券化产品, 1522-同业存单, 1703-票据, 1900-理财产品, 1901-银行理财产品, 2100-组合资产, 3100-期货, 3200-商品, 4110-金融货币, 9999-其他 | ✅ |
| SecuMarket | secumarket | number(10) | True | 成份证券市场 | [注13] **★ 与 SecuMain.SecuMarket 同名冲突**: 本地 `secumarket` 列实际是 `ib.SecuMarket` (成份证券市场, LB=2015), 与 SQL 派生 `exchange` 所用的 `sm.SecuMarket` (上市市场) **不同**; 本列取值: 1-全球市场, 2-沪深港市场, 3-香港证券交易所, 4-大中华市场, 5-沪深市场, 6-大陆市场, 7-上海证券交易所, 8-深圳证券交易所, 9-新三板市场, 10-银行间市场, 11-中国债券市场, 12-跨市场, 13-中国期货市场, 14-开放式基金市场, 15-深港市场, 16-沪港市场, 17-封闭式基金市场, 18-境外市场, 19-韩国市场, 20-新加坡市场, 21-台湾证券交易所, 22-印度尼西亚证券交易所, 23-马来西亚证券交易所, 24-特拉维夫证券交易所, 25-巴基斯坦卡拉奇证券交易所, 26-伦敦证券交易所, 27-法国巴黎证券交易所, 28-德国市场, 29-荷兰阿姆斯特丹证券交易所, 30-布鲁塞尔证券交易所, 31-西班牙市场, 32-布达佩斯证券交易所, 33-爱尔兰证券交易所, 34-维也纳证券交易所, 35-瑞士市场, 36-美国市场, 37-澳大利亚证券交易所, 38-新西兰证券交易所, 39-沪深京市场, 40-北京证券交易所, 41-阿根廷市场, 42-埃及市场, 43-挪威市场, 44-巴西市场, 45-保加利亚市场, 46-日本市场, 47-菲律宾市场, 48-丹麦市场, 49-越南市场, 50-加拿大市场, 51-摩洛哥市场, 52-卡塔尔市场, 53-斯里兰卡市场, 54-葡萄牙市场, 55-孟加拉国市场, 56-意大利市场, 57-俄罗斯市场, 58-墨西哥市场, 59-瑞典市场, 60-泰国市场, 61-土耳其市场, 62-印度市场; 4 位起为细分子市场 (2801, 3101, 3102, 3601-3605, 4601-4603, 4901-4902, 5001-5002, 6201-6202) | ✅ |
| ComponentSum | componentsum | number(10) | True | 成份证券数量 | value_rate 18.59% (大多指数不维护该字段) | ✅ |
| ComponentAdPeriod | componentadperiod | number(10) | True | 成份证券调整周期 | [注14] 与 CT_SystemConst (LB=1264) 关联; 取值: 1-每日, 7-每周, 15-半个月, 30-一个月, 60-两个月, 90-三个月, 120-四个月, 183-半年, 365-一年, 997-自动调整, 998-不定期调整, 999-其他 | ✅ |
| CurrencyCode | currencycode | number(10) | True | 币种 | [注15] 与 CT_SystemConst (LB=1548) 关联; 常用取值: 1100-港元, 1160-日本元, 1420-人民币元, 1810-人民币(离岸), 3000-欧元, 3030-英镑, 1000-美元; 完整 100+ 币种枚举见官方字典 | ✅ |
| IndexAbstract | indexabstract | varchar2(1000) | True | 指数摘要 | value_rate 58.0%, 自由文本简介 | ✅ |
| IndexRemark | indexremark | clob | True | 指数介绍 | value_rate 16.1%, 详细介绍 (大字段) | ✅ |
| EndDate | enddate | date | True | 停用日期 | value_rate 5.57%, NULL 表示在用 | ✅ |
| XGRQ | xgrq | date | False | 更新时间 | 本地最新 2026-05-12 | ✅ |
| JSID | jsid | number(19) | False | JSID | 内部记录序列, 不参与业务关联 | ✅ |
| PubOrgCode | puborgcode | number(10) | True | 发布机构代码 | [注16] 与 LC_InstiArchive.CompanyCode 关联 | ✅ |
| CreatIndexOrgCode | creatindexorgcode | number(10) | True | 编制机构代码 | [注17] 与 LC_InstiArchive.CompanyCode 关联 | ✅ |

### Group: 派生中文名 (LEFT JOIN CT_SystemConst)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| cst1.MS | index_type_name | varchar2(?) | True | 指数类别名 | LEFT JOIN CT_SystemConst ON DM=ib.IndexType AND LB=1266 | ✅ |
| cst2.MS | wa_method_name | varchar2(?) | True | 加权方式名 | LEFT JOIN CT_SystemConst ON DM=ib.WAMethod AND LB=1265 | ✅ |
| cst3.MS | component_type_name | varchar2(?) | True | 成份证券类别名 | LEFT JOIN CT_SystemConst ON DM=ib.ComponentType AND LB=1008 | ✅ |

### 字段对齐汇总

- LC_IndexBasicInfo 官方 30 列 → 本地全数导出 (含 PubOrgCode / CreatIndexOrgCode)
- SecuMain 官方 20 列 → 仅按需取 2 列 (`SecuCode`, `SecuAbbr`) + 1 列派生 `exchange`(由 sm.SecuMarket 派生)
- 派生中文名 3 列 (`index_type_name`, `wa_method_name`, `component_type_name`)
- 合计 36 列, 与 parquet `shape[1]` 完全一致

## 备注汇总

| 注号 | 字段 | 关联表/常量库 | 摘要 |
|---|---|---|---|
| 注1 | IndexCode | SecuMain.InnerCode | 取指数代码、简称 (本地已 JOIN) |
| 注2 | IndustryStandard | CT_SystemConst (LB=1081) | 行业分类标准枚举 |
| 注3 | IndustryType | CT_IndustryType / CT_SystemConst / HK_IndustryCategory | 按 IndustryStandard 多分支关联 |
| 注4 | WAMethod | CT_SystemConst (LB=1265) | 加权方式枚举; 本地已 LEFT JOIN 为 `wa_method_name` |
| 注5 | IndexType | CT_SystemConst (LB=1266) | 指数类别枚举; 本地已 LEFT JOIN 为 `index_type_name` |
| 注6 | PubIndexType | CT_SystemConst (LB=1266 AND DM>100) | 发布机构细分指数类别 |
| 注7 | IndexSeries | CT_SystemConst (LB=2395) | 指数系列枚举 |
| 注8 | IndexPriceType | CT_SystemConst (LB=2012) | 价格/全收益/净收益 等 |
| 注9 | IndexDesignType | CT_SystemConst (LB=2013) | 1-主指数, 2-衍生指数 |
| 注10 | Relationship | CT_SystemConst (LB=2014) | 与主指数关系枚举 |
| 注11 | RelaMainCode | SecuMain.InnerCode / HK_SecuMain.InnerCode | 按位数走 A 股或港股主表 |
| 注12 | ComponentType | CT_SystemConst (LB=1008) | 成份证券类别枚举; 本地已 LEFT JOIN 为 `component_type_name` |
| 注13 | ib.SecuMarket | CT_SystemConst (LB=2015) | 成份证券市场枚举 (注意与 SecuMain.SecuMarket 不同) |
| 注14 | ComponentAdPeriod | CT_SystemConst (LB=1264) | 调仓周期 |
| 注15 | CurrencyCode | CT_SystemConst (LB=1548) | 币种枚举 |
| 注16 | PubOrgCode | LC_InstiArchive.CompanyCode | 发布机构代码 |
| 注17 | CreatIndexOrgCode | LC_InstiArchive.CompanyCode | 编制机构代码 |

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
