---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# hk_eq_index_basicinfo — 港股指数基本信息

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

港股指数静态档案: 上市/发布日期、基日基点、加权方式、成分类别、币种、与主指数关系、指数摘要等。主要来自恒生指数有限公司发布的指数系列。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `HK_SecuMain` (SecuCategory=4) UNION `SecuMain` (SecuCategory=4, SecuMarket=3) LEFT JOIN `LC_IndexBasicInfo` |
| 导出脚本 | gild_export.py (key=hk_index_basic) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港交所指数 (恒生系列为主) |
| 时间 | base_date 1964-07-31 ~ 2024-09-27 (快照) |
| 频率 | 快照 (snapshot) |

## 3. 数据组织形式

**OV** — 一行一个港股指数的静态档案。含代码+名称双轨 (index_type + index_type_name 等)。

## 4. 主键与唯一性

业务主键: `secu_code` — 866 行内唯一。港股指数代码为字母数字混合 (如 HSI/HSCEI/AHXA), 非 6 位纯数字。

## 5. 注意事项

1. 本地 866 行 100% 来自 `HK_SecuMain` (恒生系列), `SecuMain` 分支无数据
2. `secu_market` (上市市场, LB=201) 与 `index_secu_market` (成分市场, LB=2015) 是不同字段
3. `industry_standard` 78% NULL, 仅行业类指数子集有效
4. `index_series` 几乎全 NULL (港股库基本未维护)
5. `index_remark` 是 CLOB 截断 2000 字符, 超长内容被截断
6. 在用 702 行, 已停用 164 行 (end_date 非空)

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 866 |
| 列数 | 40 |

## 字段定义

> 列: `列名(官方/SQL alias) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出`

### Group: sm_all UNION 主表列

| 列名(SQL alias) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| sm_all.SecuCode | secu_code | varchar2(30) | False | 证券代码 | 主键; 港股指数 SecuCode (字母数字混合, 长度 3-10), 来自 SecuMain.SecuCode 或 HK_SecuMain.SecuCode (CAST 对齐); 本地 866 行全部唯一 | ✅ |
| sm_all.SecuAbbr | secu_abbr | varchar2(100) | False | 证券简称 | SecuMain.SecuAbbr 或 HK_SecuMain.SecuAbbr (CAST 对齐), 例 "恒生AH股A指数" | ✅ |
| sm_all.SecuMarket | secu_market | number(10) | False | 上市市场 | [注1] 与 CT_SystemConst (LB=201) 关联, 本地全部 = 72 (香港联交所); **不要** 与 ib.SecuMarket (LB=2015) 混淆 | ✅ |
| sm_all.InnerCode | inner_code | number(10) | False | 证券内部编码 | 主表 InnerCode, 与 ib.IndexCode 一对一关联; 本地全部 > 1000000 (HK_SecuMain 来源) | ✅ |
| sm_all.ChiName | chi_name | varchar2(200) | False | 中文名称 | 主表 ChiName (CAST 对齐), 例 "恒生沪深港通AH股A指数" | ✅ |
| sm_all.EngName | eng_name | varchar2(200) | False | 英文名称 | 主表 EngName (CAST 对齐), 例 "Hang Seng Stock Connect China AH (A) Index" | ✅ |
| sm_all.ListedDate | listed_date | date | False | 上市日期 | 港股主表 ListedDate, 1969-11-24 ~ 2026-04-30 | ✅ |
| sm_all.ListedSector | listed_sector | number(10) | False | 上市板块 | [注2] 与 CT_SystemConst (LB=1176) 关联; 本地取值: 1=主板 (626), 4=其他 (240) | ✅ |
| sm_all.ListedState | listed_state | number(10) | False | 上市状态 | [注3] 与 CT_SystemConst (LB=1632) 关联; 本地取值: 1=上市 (702, 在用), 5=终止上市 (164, 已停用) | ✅ |
| sm_all.SrcMain | src_main | varchar2(11) | False | 主表来源 | SQL 派生: 'SecuMain' (A 股证券主表, sm.SecuMarket=3 国证港股通系列) / 'HK_SecuMain' (港股证券主表, 恒生系列); 本地 866 行全部 'HK_SecuMain' | ✅ |

### Group: 派生列

| 列名(SQL alias) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| (常量) | exchange | varchar2(2) | False | 交易所 | SQL 派生常量 'HK', 与 cn_eq 的 SH/SZ 派生对应 | ✅ |

### Group: LC_IndexBasicInfo 列 (ib.*, LEFT JOIN)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| IndexCode | index_code_in_lib | number(10) | True | 指数内部编码 | [注4] 与 sm_all.InnerCode 关联; 本地 866 行全部命中 (100%) | ✅ |
| IndexType | index_type | number(10) | True | 指数类别 | [注5] 与 CT_SystemConst (LB=1266) 关联; 港股本地取值: 10-综合类 (13), 30-行业类 (190), 42-策略类 (266), 44-主题类 (304), 45-基金类 (2), 46-债券类 (9), 47-规模类 (65), 50-期货类 (6), 57-其他类 (4), 60-多资产 (4), 61-外汇 (3) | ✅ |
| ComponentType | component_type | number(10) | True | 成份证券类别 | [注6] 与 CT_SystemConst (LB=1008) 关联; 港股本地取值: 1000-股票 (241), 1001-A股 (92), 1004-H股 (479), 1300-基金 (2), 1500-债券 (8), 1503-国债 (1), 2100-组合资产 (18), 3100-期货 (6), 9999-其他 (19) | ✅ |
| IndustryStandard | industry_standard | number(10) | True | 行业标准 | [注7] 与 CT_SystemConst (LB=1081) 关联; 港股本地全部 = 100 (恒生行业分类) 或 NULL (676 行 ≈ 78% NULL); 仅 190 行 (行业类指数子集) 有效 | ✅ |
| IndustryType | industry_type | number(10) | True | 行业类别 | [注8] 港股 industry_standard=100 时, IndustryType 与 `HK_IndustryCategory.IndustryNum` 关联 (Standard=100); 本地 187 行非空 | ✅ |
| PubOrgCode | pub_org_code | number(10) | True | 发布机构代码 | [注9] 与 LC_InstiArchive.CompanyCode 关联; 本地 680/866 (78.52%) 非空 | ✅ |
| PubOrgName | pub_org_name | varchar2(200) | True | 发布机构名称 | 本地 100% 非空; top: 恒生指数有限公司 (840), 香港交易及结算所有限公司 (9), 恒生指数有限公司、深圳证券信息有限公司 (6), 中国银行业协会 (4), 恒生指数有限公司、香港联交所 (3), 恒生指数有限公司、中证指数有限公司 (2), 标普道琼斯指数有限公司 (2) | ✅ |
| CreatIndexOrgCode | creat_index_org_code | number(10) | True | 编制机构代码 | [注10] 与 LC_InstiArchive.CompanyCode 关联; 本地 680/866 (78.52%) 非空 | ✅ |
| CreatIndexOrgName | creat_index_org_name | varchar2(200) | True | 编制机构名称 | 本地 100% 非空 | ✅ |
| PubDate | pub_date | date | True | 发布日期 | 本地 100% 非空, 1969-11-24 ~ 2026-04-30 | ✅ |
| BaseDate | base_date | date | True | 基日 | 本地 100% 非空 (注意: cn_eq 该字段 8% NULL, 港股全部维护), 1964-07-31 ~ 2024-09-27 | ✅ |
| BasePoint | base_point | number(16,4) | True | 基点(点) | 本地 99.88% 非空 (1 行 NULL) | ✅ |
| WAMethod | wa_method | number(10) | True | 加权方式 | [注11] 与 CT_SystemConst (LB=1265) 关联; 港股本地取值: 2-产量加权 (2), 3-自由流通市值加权 (91), 7-调整自由流通市值加权 (86), 41-调整流通市值加权 (30), 42-流通市值加权 (494, 主流), 43-总市值加权 (5), 46-等权 (5), 47-股息加权 (18), 55-贝塔系数加权 (2), 60-等风险加权 (3), 62-持股金额加权 (3); 127 行 NULL (14.67%) | ✅ |
| ComponentSum | component_sum | number(10) | True | 成份证券数量 | 本地 26.56% 非空, 大多港股指数不维护该字段 | ✅ |
| ComponentAdPeriod | component_ad_period | number(10) | True | 成份证券调整周期 | [注12] 与 CT_SystemConst (LB=1264) 关联; 取值含义参考 cn_eq README; 本地 92.49% 非空 | ✅ |
| DBMS_LOB.SUBSTR(IndexRemark, 2000, 1) | index_remark | varchar2(2000) | True | 指数介绍 | CLOB 截断为 VARCHAR2(2000) 输出; 本地 95.84% 非空, 含发布日期/基日/基值/币种/成份股数目/指数代号等结构化文本 (Bloomberg/Reuters Ticker) | ✅ |
| EndDate | end_date | date | True | 停用日期 | 本地 18.94% 非空 (164 行已停用, 702 行在用); 2010-03-05 ~ 2026-03-16 | ✅ |
| IndexPriceType | index_price_type | number(10) | True | 指数计算类别 | [注13] 与 CT_SystemConst (LB=2012) 关联; 港股本地取值: 1-价格指数 (408), 2-全收益指数 (292), 3-净收益指数 (164), 4-股息点指数 (2) | ✅ |
| IndexDesignType | index_design_type | number(10) | True | 指数设计类别 | [注14] 与 CT_SystemConst (LB=2013) 关联; 港股本地取值: 1-主指数 (410), 2-衍生指数 (456) | ✅ |
| RelaMainIndexCode | rela_main_index_code | varchar2(20) | True | 对应主指数代码 | 本地 52.77% 非空; 示例: H-FIN / HKEXT100 / HSABA (港股指数代码格式) | ✅ |
| ib.SecuMarket | index_secu_market | number(10) | True | 成份证券市场 | [注15] **★ 与 sm_all.SecuMarket 同名冲突, 本地 alias 为 `index_secu_market` 避免歧义**; 与 CT_SystemConst (LB=2015) 关联; 港股本地取值 (前 10): 3-香港证券交易所 (551), 2-沪深港市场 (146), 5-沪深市场 (77), 1-全球市场 (36), 39-沪深京市场 (28), 12-跨市场 (14), 15-深港市场 (6), 4-大中华市场 (4), 8-深圳证券交易所 (2), 16-沪港市场 (2) | ✅ |
| CurrencyCode | currency_code | number(10) | True | 币种 | [注16] 与 CT_SystemConst (LB=1548) 关联; 港股本地取值: 1100-港元 (571, 主流), 1420-人民币元 (254), 1000-美元 (14), 1330 (11), 3000-欧元 (4), 1810-人民币(离岸) (3), 3030-英镑 (2), 1160-日本元 (2); 5 行 NULL (0.58%) | ✅ |
| IndexAbstract | index_abstract | varchar2(1000) | True | 指数摘要 | 本地 99.54% 非空; 自由文本简介 | ✅ |
| RelaMainCode | rela_main_code | number(10) | True | 对应主指数内码 | [注17] 个数<7 位 → SecuMain.InnerCode 关联; 否则 → HK_SecuMain.InnerCode 关联; 空或等于 IndexCode 表示该指数为主指数; 本地 52.77% 非空 | ✅ |
| PubIndexType | pub_index_type | number(10) | True | 指数类别(发布机构) | [注18] 与 CT_SystemConst (LB=1266 AND DM>100) 关联; 港股本地取值集中在 481xxx (恒生系列): 481001-恒生市值指数 (173), 481002-恒生行业指数 (323), 481003-恒生因子及策略指数 (267), 481004-恒生可持续发展指数 (65), 481005-恒生固定收益产品指数 (9); 29 行 NULL (3.35%) | ✅ |
| IndexSeries | index_series | number(10) | True | 指数系列 | [注19] 与 CT_SystemConst (LB=2395) 关联; 港股本地仅 1 行非空 (SHHKSI 中证恒生沪港通AH股精, index_series=101000 中证系列); **该字段在港股指数库中基本未维护**, value_rate 0.12% | ✅ |

### Group: 派生中文名 (LEFT JOIN CT_SystemConst)

| 列名(SQL alias) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| cst1.MS | index_type_name | varchar2(?) | True | 指数类别名 | LEFT JOIN CT_SystemConst ON DM=ib.IndexType AND LB=1266; 本地 100% 非空 | ✅ |
| cst2.MS | wa_method_name | varchar2(?) | True | 加权方式名 | LEFT JOIN CT_SystemConst ON DM=ib.WAMethod AND LB=1265; 本地 85.33% 非空 (与 wa_method 同步, 127 行 NULL) | ✅ |
| cst3.MS | component_type_name | varchar2(?) | True | 成份证券类别名 | LEFT JOIN CT_SystemConst ON DM=ib.ComponentType AND LB=1008; 本地 100% 非空 | ✅ |

### 字段对齐汇总

- 主表 UNION ALL: 10 列 (InnerCode/SecuCode/SecuAbbr/SecuMarket/ChiName/EngName/ListedDate/ListedSector/ListedState/SrcMain)
- 派生 1 列: `exchange = 'HK'` 常量
- LC_IndexBasicInfo 26 列 (LEFT JOIN, 含 IndexCode 重命名为 index_code_in_lib + ib.SecuMarket 重命名为 index_secu_market 避免与 sm_all 字段冲突)
- 派生中文名 3 列
- 合计 40 列, 与 parquet `shape[1]` 完全一致

## 备注汇总

| 注号 | 字段 | 关联表/常量库 | 摘要 |
|---|---|---|---|
| 注1 | sm_all.SecuMarket | CT_SystemConst (LB=201) | 上市市场枚举, 本地全 72-香港联交所 |
| 注2 | ListedSector | CT_SystemConst (LB=1176) | 上市板块枚举 |
| 注3 | ListedState | CT_SystemConst (LB=1632) | 上市状态枚举 |
| 注4 | IndexCode | sm_all.InnerCode | 主表与 LC_IndexBasicInfo 关联 |
| 注5 | IndexType | CT_SystemConst (LB=1266) | 指数类别枚举; 本地已 LEFT JOIN 为 `index_type_name` |
| 注6 | ComponentType | CT_SystemConst (LB=1008) | 成份证券类别枚举; 本地已 LEFT JOIN 为 `component_type_name` |
| 注7 | IndustryStandard | CT_SystemConst (LB=1081) | 行业分类标准枚举; 港股全 100-恒生行业分类或 NULL |
| 注8 | IndustryType | HK_IndustryCategory (Standard=100) | 港股 industry_standard=100 时跳转该表 |
| 注9 | PubOrgCode | LC_InstiArchive.CompanyCode | 发布机构代码 |
| 注10 | CreatIndexOrgCode | LC_InstiArchive.CompanyCode | 编制机构代码 |
| 注11 | WAMethod | CT_SystemConst (LB=1265) | 加权方式枚举; 本地已 LEFT JOIN 为 `wa_method_name` |
| 注12 | ComponentAdPeriod | CT_SystemConst (LB=1264) | 调仓周期 |
| 注13 | IndexPriceType | CT_SystemConst (LB=2012) | 价格/全收益/净收益 等 |
| 注14 | IndexDesignType | CT_SystemConst (LB=2013) | 1-主指数, 2-衍生指数 |
| 注15 | ib.SecuMarket | CT_SystemConst (LB=2015) | 成份证券市场枚举 (注意与 sm_all.SecuMarket 不同, 本地 alias `index_secu_market`) |
| 注16 | CurrencyCode | CT_SystemConst (LB=1548) | 币种枚举; 港股主流 1100-港元 / 1420-人民币元 |
| 注17 | RelaMainCode | SecuMain.InnerCode / HK_SecuMain.InnerCode | 按位数走 A 股或港股主表 |
| 注18 | PubIndexType | CT_SystemConst (LB=1266 AND DM>100) | 港股集中在 481xxx 恒生系列 |
| 注19 | IndexSeries | CT_SystemConst (LB=2395) | 指数系列枚举; **港股库基本未维护此字段** |

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
