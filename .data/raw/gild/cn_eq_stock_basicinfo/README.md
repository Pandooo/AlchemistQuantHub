---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_eq_stock_basicinfo — A 股基本信息

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_basicinfo_listeddate|listeddate]]

A 股上市公司基本档案信息 (公司证券品种 + 联系方式 + 注册信息 + 中介机构 + 行业产品 + 背景资料), 一行一只证券品种快照, 由 SecuMain + LC_StockArchives + LC_STIBStockArchives 三表拼合.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | SecuMain (table_id=27) + LC_StockArchives (table_id=286) |
| 合并表 | LC_STIBStockArchives (科创板, table_id=2459) |
| 导出脚本 | gild_export.py (key=stock_basic) + gild_starboard_backfill.py (STIB 补拉) + gild_starboard_merge.py (合并) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪市 (主板/科创板) + 深市 (主板/中小板/创业板) A 股 |
| 时间 | listeddate 1990-12-01 ~ 2026-05-11; xgrq 2023-03-06 ~ 2026-05-12 |
| 频率 | 快照型 (非时间序列), 仅在源表行变动时产生新 jsid 增量 |

## 3. 数据组织形式

OV (one-value) — 一行一证券快照, 非时间序列. 全量覆盖型: 每次导出后 all.parquet 内是聚源源表多版本叠加.

## 5. 主键与唯一性

业务主键: `(secucode, jsid)`

secucode 非全局唯一 — all.parquet 中 8,547 行 / 7,151 唯一 secucode, 同 secucode 多行的差异通常出在 ashareabbr / bshareabbr / xgrq / jsid 等可变字段上. 取最新需 `sort_values('xgrq').drop_duplicates('secucode', keep='last')`.

## 6. 注意事项

1. secucode 非全局唯一, 消费前必须去重取最新行
2. 科创板已合并到 all.parquet (448 行, listedsector=7), 字段映射: Province->state, City->citycode, LegalPersonRepr->legalrepr, AExtendedAbbr->extendedabbr
3. STIB 独有的 CreditCode / RegCapital / CurrencyUnit / InsertTime 当前未导出, 需要时改 gild_starboard_backfill.py
4. 行业代码 inducsrc 填充率 99.6% 但派生列 industry_csrc_name 仅 1.6% 命中 (映射表覆盖不足), 行业研究优先用 matrix 层中信/申万/聚源行业分类
5. 聚源源表字段 ConatactZipCode 拼写错误, 本地保留原名以便回溯
6. listedstate 分布: 1-上市 6,026 / 9-其他 2,153 / 5-终止 368, 回测注意按 listeddate / listedstate 过滤
7. exchange 派生自 SecuMarket: 83->SH, 90->SZ; listedsector: 1-主板, 2-中小企业板, 6-创业板, 7-科创板, 8-北交所
8. 未导出 SecuMain 字段: InnerCode / ChiNameAbbr / EngName / ChiSpelling / SecuCategory / ISIN 等

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 8,547 (7,151 唯一 secucode) |
| 列数 | 64 |
| 文件大小 | ~6.5 MB (all.parquet) |
| incr.parquet | 5,161 行, ~4.3 MB |

## 字段定义

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|

### A. 公司证券品种 / 头部标识 (来自 LC_StockArchives + SecuMain)

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 1 | LC_StockArchives.ID | id | number(19) | 否 | ID | LC_StockArchives 行主键 | ✓ |
| 2 | LC_StockArchives.CompanyCode | companycode | number(10) | 否 | 公司代码 | [注1] 与 SecuMain.CompanyCode 关联取证券信息 (一家公司可对应多个 SecuMain 行) | ✓ |
| 3 | SecuMain.SecuCode | secucode | varchar2(30) | 是 | 证券代码 | 6 位股票代码 (如 600519) | ✓ |
| 4 | SecuMain.SecuAbbr | secuabbr | varchar2(100) | 是 | 证券简称 | — | ✓ |
| 5 | (派生 SecuMain.SecuMarket) | exchange | string | 是 | 交易所 | 自 SecuMarket 派生: 83→SH, 90→SZ; 见 [注10] | ✓ |
| 6 | SecuMain.ListedDate | listeddate | date | 是 | 上市日期 | — | ✓ |
| 7 | SecuMain.ListedSector | listedsector | number(10) | 是 | 上市板块 | [注11] 1-主板, 2-中小企业板, 3-三板, 4-其他, 5-大宗交易系统, 6-创业板, 7-科创板, 8-北交所股票 | ✓ |
| 8 | SecuMain.ListedState | listedstate | number(10) | 是 | 上市状态 | [注12] 1-上市, 3-暂停, 5-终止, 9-其他 | ✓ |
| 9 | LC_StockArchives.ChiName | chiname | varchar2(200) | 是 | 公司中文名称 | — | ✓ |
| 10 | LC_StockArchives.ExtendedAbbr | extendedabbr | varchar2(100) | 是 | 扩位简称 | STIB 来自 LC_STIBStockArchives.AExtendedAbbr (见 [注13]); 主板该字段空值率高 (~93%) | ✓ |
| 11 | LC_StockArchives.UnprofitableMark | unprofitablemark | varchar2(10) | 是 | 尚未盈利标识 | [注2] 上市时未盈利者标识为 "U"; 首次盈利后取消 (空值) | ✓ |
| 12 | LC_StockArchives.SpecialVoteMark | specialvotemark | varchar2(10) | 是 | 特殊表决权标识 | [注3] 上市时具表决权差异安排者标识为 "W"; 取消后空值 | ✓ |
| 13 | LC_StockArchives.VIEMark | viemark | varchar2(10) | 是 | 协议控制架构标识 | [注4] 上市时具 VIE 结构者标识为 "V"; 取消后空值. 本地 0% 命中, 主板未填 | ✓ |
| 14 | LC_StockArchives.RedChipMark | redchipmark | varchar2(10) | 是 | 红筹企业标识 | [注5] 红筹企业=「是」, 否则空 | ✓ |

### B. 联系方式 (来自 LC_StockArchives / LC_STIBStockArchives.联系方式 分组)

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 15 | State / Province | state | number(10) | 否 | 省份 (LC_StockArchives) / 注册地省份 (STIB) | [注6/注14] 与 LC_AreaCode.AreaInnerCode 关联; STIB 字段名原为 Province, merge 时映射为 state | ✓ |
| 16 | SecretaryBD | secretarybd | varchar2(100) | 是 | 董事会秘书 | — | ✓ |
| 17 | SecretaryBDTel | secretarybdtel | varchar2(100) | 是 | 董秘电话 | — | ✓ |
| 18 | SecretaryBDFax | secretarybdfax | varchar2(100) | 是 | 董秘传真 | — | ✓ |
| 19 | SecretaryBDEmail | secretarybdemail | varchar2(100) | 是 | 董秘电子邮件 | — | ✓ |
| 20 | LC_StockArchives.SecuAffairsRepr | secuaffairsrepr | varchar2(100) | 是 | 证券事务代表 | 仅 LC_StockArchives 有; STIB 无此字段 | ✓ |
| 21 | LC_StockArchives.SecuAffairsReprTel | secuaffairsreprtel | varchar2(100) | 是 | 证券事务代表电话 | 仅 LC_StockArchives | ✓ |
| 22 | LC_StockArchives.SecuAffairsReprFax | secuaffairsreprfax | varchar2(100) | 是 | 证券事务代表传真 | 仅 LC_StockArchives | ✓ |
| 23 | LC_StockArchives.SecuAffairsReprEmail | secuaffairsrepremail | varchar2(100) | 是 | 证券事务代表电子邮件 | 仅 LC_StockArchives | ✓ |
| 24 | LC_StockArchives.AuthReprSBD | authreprsbd | varchar2(20) | 是 | 董秘授权代表 | 仅 LC_StockArchives; 本地 0% 命中 | ✓ |
| 25 | ContactTel | contacttel | varchar2(60) / varchar2(100) | 是 | 联系人电话 | LC_StockArchives 为 varchar2(60); STIB 为 varchar2(100) | ✓ |
| 26 | ContactFax | contactfax | varchar2(60) / varchar2(100) | 是 | 联系人传真 | 同上 | ✓ |
| 27 | LC_StockArchives.ContactEmail / STIB.Email | contactemail | varchar2(100) | 是 | 联系人电子邮箱 / 联系人电邮 | STIB 字段名为 Email (与公司邮箱 Email 冲突), merge 时映射为 contactemail | ✓ |
| 28 | RegAddr | regaddr | varchar2(200) | 是 | 公司注册地址 / 注册地址 | — | ✓ |
| 29 | LC_StockArchives.RegZipCode | regzipcode | varchar2(50) | 是 | 公司注册地址邮编 | 仅 LC_StockArchives; STIB 无 | ✓ |
| 30 | OfficeAddr | officeaddr | varchar2(200) | 是 | 公司办公地址 / 办公地址 | — | ✓ |
| 31 | OfficeZipCode | officezipcode | varchar2(50) | 是 | 办公地址邮编 | — | ✓ |
| 32 | ContactAddr | contactaddr | varchar2(200) | 是 | 公司联系地址 / 联系地址 | — | ✓ |
| 33 | LC_StockArchives.ConatactZipCode / STIB.ContactZip | conatactzipcode | varchar2(50) | 是 | 公司联系地址邮编 | LC_StockArchives 拼写为 ConatactZipCode (官方拼写错误, 本地保留); STIB 用 ContactZip, merge 时映射 | ✓ |
| 34 | LC_StockArchives.Email | email | varchar2(100) | 是 | 公司电子邮箱 | LC_StockArchives 字段; STIB 的 Email 是「联系人电邮」, 映射到 contactemail (见 #27) | ✓ |
| 35 | Website | website | varchar2(100) | 是 | 公司网址 / 公司官方网站 | — | ✓ |
| 36 | LC_StockArchives.DisclosureWebsites | disclosurewebsites | varchar2(160) | 是 | 信息披露网址 | 仅 LC_StockArchives | ✓ |
| 37 | LC_StockArchives.DisclosurePapers | disclosurepapers | varchar2(160) | 是 | 信息披露报纸 | 仅 LC_StockArchives | ✓ |

### C. 公司注册信息 (来自 LC_StockArchives / LC_STIBStockArchives.公司注册信息 分组)

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 38 | EstablishmentDate | establishmentdate | date | 是 | 公司成立日期 / 成立日期 | — | ✓ |
| 39 | IRegPlace | iregplace | varchar2(100) | 是 | 首次注册登记地点 | — | ✓ |
| 40 | LC_STIBStockArchives.CreditCode | (未导出) | varchar2(20) | 是 | 统一社会信用代码 | 仅 STIB 有, 当前未导出 | ✗ |
| 41 | LC_STIBStockArchives.RegCapital | (未导出) | number(19,4) | 是 | 注册资本 (元) | 仅 STIB 有, 当前未导出 | ✗ |
| 42 | LC_STIBStockArchives.CurrencyUnit | (未导出) | number(10) | 是 | 货币单位 | [注15] 仅 STIB; 1000-美元, 1100-港元, 1420-人民币元; 当前未导出 | ✗ |
| 43 | LC_StockArchives.BusinessRegNumber | businessregnumber | varchar2(100) | 是 | 企业法人营业执照注册号 | 仅 LC_StockArchives | ✓ |
| 44 | LegalRepr / LegalPersonRepr | legalrepr | varchar2(100) | 是 | 法人代表 | STIB 字段名为 LegalPersonRepr, merge 时映射为 legalrepr | ✓ |
| 45 | GeneralManager | generalmanager | varchar2(100) | 是 | 总经理 | — | ✓ |

### D. 注册地域归属 (STIB 独有分组; 主板复用 LC_StockArchives 末段字段)

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 46 | LC_StockArchives.CityCode / STIB.City | citycode | number(10) | 是 | 地区代码 / 注册地城市 | [注7/注16] 与 LC_AreaCode 关联; STIB 字段为 City, merge 时映射为 citycode | ✓ |
| 47 | LC_StockArchives.RegArea / STIB.RegArea | regarea | number(10) | 是 | 所属区县 / 注册地区县 | [注8/注17] 与 LC_AreaCode 关联 | ✓ |

### E. 中介机构 (仅 LC_StockArchives)

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 48 | LegalConsultant | legalconsultant | varchar2(200) | 是 | 法律顾问 | — | ✓ |
| 49 | AccountingFirm | accountingfirm | varchar2(200) | 是 | 会计师事务所 | — | ✓ |

### F. 行业和产品 (仅 LC_StockArchives)

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 50 | InduCSRC | inducsrc | number(10) | 是 | 公司所属证监会行业 (聚源) | [注9] 与 CT_IndustryType.IndustryNum 关联 (LB=Standard) | ✓ |
| 51 | BusinessMajor | businessmajor | clob | 是 | 经营范围-主营 | — | ✓ |
| 52 | BusinessMinor | businessminor | clob | 是 | 经营范围-兼营 | — | ✓ |

### G. 公司证券品种 (仅 LC_StockArchives)

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 53 | LC_StockArchives.AShareAbbr | ashareabbr | varchar2(100) | 是 | A 股证券简称 | — | ✓ |
| 54 | LC_StockArchives.AStockCode | astockcode | varchar2(10) | 是 | A 股证券代码 | — | ✓ |
| 55 | LC_StockArchives.BShareAbbr | bshareabbr | varchar2(100) | 是 | B 股证券简称 | — | ✓ |
| 56 | LC_StockArchives.BStockCode | bstockcode | varchar2(10) | 是 | B 股证券代码 | — | ✓ |
| 57 | LC_StockArchives.HShareAbbr | hshareabbr | varchar2(20) | 是 | H 股证券简称 | — | ✓ |
| 58 | LC_StockArchives.HStockCode | hstockcode | varchar2(10) | 是 | H 股证券代码 | — | ✓ |
| 59 | LC_StockArchives.CDRShareAbbr | cdrshareabbr | varchar2(100) | 是 | CDR 证券简称 | 本地 0% 命中 | ✓ |
| 60 | LC_StockArchives.CDRStockCode | cdrstockcode | varchar2(10) | 是 | CDR 证券代码 | 本地 0% 命中 | ✓ |

### H. 背景资料

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 61 | BriefIntroText | briefintrotext | clob | 是 | 公司简介 | — | ✓ |

### I. 时间戳 / 系统字段

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 62 | XGRQ | xgrq | date | 否 | 更新时间 | LC_StockArchives 字段; STIB 用 UpdateTime, 当前未独立保留 STIB.InsertTime/UpdateTime | ✓ |
| 63 | JSID | jsid | number(19) | 否 | JSID | 聚源行级版本号 | ✓ |
| 64 | SecuMain.ID | (未导出) | number(19) | 否 | SecuMain.ID | 已被 LC_StockArchives.ID 覆盖, 不单独保留 | ✗ |
| 65 | SecuMain.InnerCode | (未导出) | number(10) | 否 | 证券内部编码 | 当前未导出 (业务侧用 secucode + companycode 已足够) | ✗ |
| 66 | SecuMain.ChiNameAbbr | (未导出) | varchar2(100) | 是 | 中文名称缩写 | 当前未导出 | ✗ |
| 67 | SecuMain.EngName | (未导出) | varchar2(200) | 是 | 英文名称 | 当前未导出 | ✗ |
| 68 | SecuMain.EngNameAbbr | (未导出) | varchar2(50) | 是 | 英文名称缩写 | 当前未导出 | ✗ |
| 69 | SecuMain.ChiSpelling | (未导出) | varchar2(50) | 是 | 拼音证券简称 | 当前未导出 | ✗ |
| 70 | SecuMain.ExtendedSpelling | (未导出) | varchar2(50) | 是 | 拼音扩位简称 | 当前未导出 | ✗ |
| 71 | SecuMain.SecuMarket | (派生 exchange) | number(10) | 是 | 证券市场 | [注10] 已经派生为 exchange 列 (SH/SZ), 原列未保留 | ✗ |
| 72 | SecuMain.SecuCategory | (未导出) | number(10) | 是 | 证券类别 | [注18] 1-A股, 2-B股, 7-金融债券, 41-中国存托凭证, 55-优先股 等 | ✗ |
| 73 | SecuMain.ISIN | (未导出) | varchar2(20) | 是 | ISIN 代码 | 当前未导出 | ✗ |
| 74 | LC_STIBStockArchives.InsertTime | (未导出) | date | 否 | 发布时间 | 仅 STIB; 当前未保留 | ✗ |
| 75 | LC_STIBStockArchives.UpdateTime | (未导出, merge 进 xgrq) | date | 否 | 修改时间 | 仅 STIB; merge 时映射为 xgrq | ✗ |

### J. 本地派生字段 (非聚源源表, 由 export 流程 join LC_AreaCode / CT_IndustryType 等附加)

| # | 列名(本地) | 类型 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| 76 | state_name | object | 省份名 | 由 state → LC_AreaCode 映射 (e.g. 广东省) | ✓ |
| 77 | city_name | object | 城市名 | 由 citycode → LC_AreaCode 映射 (e.g. 深圳市) | ✓ |
| 78 | reg_area_name | object | 区县名 | 由 regarea → LC_AreaCode 映射 (e.g. 罗湖区) | ✓ |
| 79 | industry_csrc_name | object | 证监会行业名 | 由 inducsrc → CT_IndustryType 映射; 本地命中率 ~1.6% (大部分行业代码未维护映射) | ✓ |

> 数量小结: 本地 `all.parquet` 共 64 列, 全部为 ✓ 导出列; 未导出的官方字段共 ~15 列 (主要是 SecuMain 的拼音/英文名/InnerCode/ISIN/SecuCategory, LC_STIBStockArchives 的 CreditCode/RegCapital/CurrencyUnit, 以及 LC_StockArchives 的 ID 与 SecuMain.ID 冲突的那一列).

## 备注汇总

### LC_StockArchives (主表)

- **[注1] CompanyCode**: 与「证券主表 (SecuMain)」中的「公司代码 (CompanyCode)」关联, 得到上市公司的交易代码、简称等.
- **[注2] UnprofitableMark**: 在上市时发行人尚未盈利的, 其股票或存托凭证的特别标识为「U」; 发行人首次实现盈利的, 该特别标识取消, 数据值为空.
- **[注3] SpecialVoteMark**: 在上市时发行人具有表决权差异安排的, 其股票或存托凭证的特别标识为「W」; 上市后不再具有表决权差异安排的, 该特别标识取消, 数据值为空.
- **[注4] VIEMark**: 在上市时发行人具有协议控制架构或者类似特殊安排的, 其股票或存托凭证的特别标识为「V」; 上市后不再具有相关安排的, 该特别标识取消, 数据值为空.
- **[注5] RedChipMark**: 发行人属于红筹企业, 则数据值=「是」; 空值则指无此标识.
- **[注6] State**: 与「国家城市代码表 (LC_AreaCode)」中的「地区内部编码 (AreaInnerCode)」关联, 得到省份具体信息.
- **[注7] CityCode**: 与 LC_AreaCode.AreaInnerCode 关联, 得到城市具体信息.
- **[注8] RegArea**: 与 LC_AreaCode.AreaInnerCode 关联, 得到所属区县具体信息.
- **[注9] InduCSRC**: 与 CT_IndustryType.IndustryNum 字段关联, 当 Standard=1/22/25/26 时分别对应 LB=1/22/25/26 的行业分类.

### SecuMain

- **[注10] SecuMarket**: 与 CT_SystemConst.DM 关联 (LB=201), 取得证券市场具体描述. 完整枚举见聚源官方文档, 常用值: **18-北京证券交易所, 83-上海证券交易所, 90-深圳证券交易所**, 其余还包含全球各地交易所 / 银行间市场 / 碳排放交易等. 本地通过派生列 `exchange` (SH/SZ) 简化使用.
- **[注11] ListedSector**: 与 CT_SystemConst.DM 关联 (LB=207), 上市板块: **1-主板, 2-中小企业板, 3-三板, 4-其他, 5-大宗交易系统, 6-创业板, 7-科创板, 8-北交所股票**.
- **[注12] ListedState**: 与 CT_SystemConst.DM 关联 (LB=1176), 上市状态: **1-上市, 3-暂停, 5-终止, 9-其他**.

### LC_STIBStockArchives (科创板合并表; 注号沿用 STIB 字典)

- **[注13] AExtendedAbbr**: 根据相关规定, 科创板股票及存托凭证应同时提供扩位证券简称. 扩位证券简称不少于 4 个汉字 (6 个字符), 且不超过 8 个汉字 (16 个字符). merge 后落到本地 `extendedabbr` 列.
- **[注14] STIB.Province**: 与 LC_AreaCode.AreaInnerCode 关联, 得到注册地省份具体信息. merge 后落到本地 `state` 列.
- **[注15] STIB.CurrencyUnit**: 与 CT_SystemConst.DM 关联 (LB=1068), 货币单位: **1000-美元, 1100-港元, 1420-人民币元**. 当前未导出.
- **[注16] STIB.City**: 与 LC_AreaCode.AreaInnerCode 关联, 得到注册地城市具体信息. merge 后落到本地 `citycode` 列.
- **[注17] STIB.RegArea**: 与 LC_AreaCode.AreaInnerCode 关联, 得到注册地区县具体信息.
- **[注18] SecuMain.SecuCategory**: 与 CT_SystemConst.DM 关联 (LB=1177), 证券类别完整枚举见官方; A 股研究常用值: **1-A股, 2-B股, 41-中国存托凭证, 55-优先股**.

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
