---
matrix_schema:
  symbol_col: secucode
  form: OV
  field_roles:
    symbol: secucode
---

# hk_eq_stock_basicinfo — 港股证券基础信息

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

港股全市场证券基本档案 (代码/中英文名/上市状态/公司类别/联系方式/注册信息), 由 `HK_SecuMain` LEFT JOIN `HK_StockArchives` 拼合。含衍生权证/牛熊证等非股票品种, 股票研究需按 `secucategory` 过滤。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `HK_SecuMain` (table_id=718) + `HK_StockArchives` (table_id=719) |
| 导出脚本 | gild_export.py (key=hk_stock_basic) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港交所全市场 (主板 + 创业板 + 衍生品) |
| 时间 | listeddate 1921-01-01 ~ 2026-05-20 (快照, 非时间序列) |
| 频率 | 快照 (snapshot) |

## 3. 数据组织形式

**OV** — 一行一只证券的基本档案快照 (非时间序列)。全量覆盖型, 同一 innercode 仅一行。

## 4. 主键与唯一性

业务主键: `innercode` — 523,249 行完全唯一。`secucode` 在 `listedstate=1` 股票子集内可作主键。

## 5. 注意事项

1. 衍生权证 + 牛熊证占 97%+, 因子研究取股票必须 `secucategory IN (3, 51, 53)` (H 股/港股/红筹)
2. 公司侧字段 (business/chairman/regcapital 等) 空值率 ~95%, 因衍生品无公司档案
3. 退市日期 `DelistingDate` 未导出, 生存偏差校正需补
4. `regcapital` 币种不统一 (港元/美元/人民币等), 用前按 `regcapitalcurrency` 换算
5. 行业分类源表 `InduCHKE/InduCHS` 已不维护, 需改用 `HK_ExgIndustry`
6. `listeddate` 含未来值 (已公告但未上市新股), 时间序列回测需过滤

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 523,249 |
| 列数 | 26 |
| 文件大小 | 15.77 MB |

## 字段定义

### A. 证券标识 / 上市状态 (来自 HK_SecuMain)

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 1 | HK_SecuMain.InnerCode | innercode | number(10) | 否 | 证券内部编码 | 聚源全局唯一主键 (本表 1:1) | ✓ |
| 2 | HK_SecuMain.SecuCode | secucode | varchar2(10) | 是 | 证券代码 | 港股 5 位代码 (如 `00700`) | ✓ |
| 3 | HK_SecuMain.SecuAbbr | secuabbr | varchar2(20) | 是 | 证券简称 | — | ✓ |
| 4 | HK_SecuMain.ChiName | chiname | varchar2(200) | 是 | 中文名称 | 公司中文全称 | ✓ |
| 5 | HK_SecuMain.EngName | engname | varchar2(200) | 是 | 英文名称 | 公司英文全称, 空值率 ~0.21% | ✓ |
| 6 | HK_SecuMain.SecuCategory | secucategory | number(10) | 是 | 证券类别 | [注1] 与 CT_SystemConst.DM 关联 (LB=1177); 主要值: 3-H股, 4-大盘, 10-其他, 20-衍生权证, 21-股本权证, 25-牛熊证, 51-港股, 52-合订证券, 53-红筹股, 55-优先股, 60-基金, 61-信托基金, 62-ETF基金, 63-参与证书, 64-杠杆及反向产品, 65-债务证券, 68-界内证, 69-美国证券(交易试验计划), 71-普通预托证券, 72-优先预托证券, 78-临时证券, 81-SPAC股份, 82-SPAC权证 | ✓ |
| 7 | (派生 CT_SystemConst.MS) | secu_category_name | string | 是 | 证券类别名 | 由 `secucategory → CT_SystemConst (LB=1177)` LEFT JOIN 派生 | ✓ |
| 8 | HK_SecuMain.ListedDate | listeddate | date | 是 | 上市日期 | 空值率 ~0.31% (未上市 / 数据缺) | ✓ |
| 9 | HK_SecuMain.ListedState | listedstate | number(10) | 是 | 上市状态 | [注2] 与 CT_SystemConst.DM 关联 (LB=1176): 1-上市, 5-终止, 9-其他 | ✓ |
| 10 | (派生 CT_SystemConst.MS) | listed_state_name | string | 是 | 上市状态名 | 由 `listedstate → CT_SystemConst (LB=1176)` LEFT JOIN 派生 | ✓ |
| 11 | HK_SecuMain.ListedSector | listedsector | number(10) | 是 | 上市板块 | [注3] 与 CT_SystemConst.DM 关联 (LB=207): 1-主板, 4-其他, 6-创业板 | ✓ |
| 12 | HK_SecuMain.CompanyCode | companycode | number(10) | 是 | 公司代码 | [注4] 与 HK_StockArchives.CompanyCode 关联 | ✓ |
| 13 | HK_SecuMain.ISIN | isin | varchar2(20) | 是 | ISIN 代码 | 空值率 ~31.4% (官方填充率 ~68.47%) | ✓ |

### B. 公司概况 (来自 HK_StockArchives, 仅对应 CompanyCode 有公司档案的证券有值)

| # | 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|---|
| 14 | HK_StockArchives.EstablishmentDate | establishmentdate | date | 是 | 成立日期 | 公司成立日期; 衍生品 / 牛熊证无对应公司档案故空值率 ~94.95% | ✓ |
| 15 | HK_StockArchives.CompanyType | companytype | number(10) | 是 | 公司类别 | [注5] 与 CT_SystemConst.DM 关联 (LB=1501): 1-境内注册内地国资控制, 2-境内注册内地个人控制, 5-境外注册内地国资控制, 6-境外注册内地个人控制, 9-其他 | ✓ |
| 16 | HK_StockArchives.CompanyTypeDesc | companytypedesc | varchar2(50) | 是 | 公司类别描述 | 与 `companytype` 文字对照 | ✓ |
| 17 | HK_StockArchives.Business | business | varchar2(1000) | 是 | 公司业务 | 主营业务文本描述 | ✓ |
| 18 | HK_StockArchives.Chairman | chairman | varchar2(100) | 是 | 主席 | 董事长 / 主席姓名 | ✓ |
| 19 | HK_StockArchives.CompanySecretary | companysecretary | varchar2(100) | 是 | 公司秘书 | — | ✓ |
| 20 | HK_StockArchives.AuditInstitution | auditinstitution | varchar2(500) | 是 | 审计机构 | — | ✓ |
| 21 | HK_StockArchives.RegCapital | regcapital | number(19,4) | 是 | 注册资本(万元) | 单位 = 万元, 需结合 `regcapitalcurrency` 换算 | ✓ |
| 22 | HK_StockArchives.RegCapitalCurrency | regcapitalcurrency | number(10) | 是 | 注册资本货币单位 | [注6] 与 CT_SystemConst.DM 关联 (LB=1548), 港股常用: 1000-美元, 1100-港元, 1120-印度尼西亚卢比, 1330-韩国元, 1420-人民币元, 1430-台湾元, 1540-以色列新谢克尔, 3000-欧元, 3030-英镑, 3440-俄罗斯卢布 (完整 ~200 项见官方字典) | ✓ |
| 23 | HK_StockArchives.RegisteredOffice | registeredoffice | varchar2(200) | 是 | 注册办事处 | — | ✓ |
| 24 | HK_StockArchives.GeneralOffice | generaloffice | varchar2(200) | 是 | 总办事处及主要营业地点 | — | ✓ |
| 25 | HK_StockArchives.Tel | tel | varchar2(50) | 是 | 电话 | — | ✓ |
| 26 | HK_StockArchives.Website | website | varchar2(200) | 是 | 网址 | — | ✓ |

### C. 未导出字段 (官方有, 本地暂未抽取)

| # | 列名(官方) | 类型 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| 27 | HK_SecuMain.ID | number(19) | ID | 表行主键, 已用 InnerCode 取代 | ✗ |
| 28 | HK_SecuMain.ChiNameAbbr | varchar2(100) | 中文名称缩写 | 官方填充率 ~0.7%, 暂未抽 | ✗ |
| 29 | HK_SecuMain.EngNameAbbr | varchar2(50) | 英文名称缩写 | 官方填充率 ~99.58%, 暂未抽 | ✗ |
| 30 | HK_SecuMain.ChiSpelling | varchar2(50) | 拼音证券简称 | 暂未抽 | ✗ |
| 31 | HK_SecuMain.SecuMarket | number(10) | 证券市场 | [注7] 与 CT_SystemConst.DM 关联 (LB=201): 72-香港联交所; 港股库恒为 72, 信息量低暂未抽 | ✗ |
| 32 | HK_SecuMain.FormerName | varchar2(200) | 曾用名 | 官方填充率 ~0.31%, 暂未抽 | ✗ |
| 33 | HK_SecuMain.DelistingDate | date | 退市日期 | 官方填充率 ~96.21%, 暂未抽 (若需做生存偏差校正需补) | ✗ |
| 34 | HK_SecuMain.TradingUnit | number(18,4) | 买卖单位(股/手) | 港股每手股数, 暂未抽 | ✗ |
| 35 | HK_SecuMain.TraCurrUnit | number(10) | 交易货币类别 | [注8] 与 CT_SystemConst.DM 关联 (LB=1068): 1000-美元, 1100-港元, 1160-日本元, 1320-新加坡元, 1420-人民币元, 3000-欧元, 3030-英镑, 5010-加拿大元, 6010-澳大利亚元 | ✗ |
| 36 | HK_SecuMain.InsertTime | date | 发布时间 | 源表行级时间戳, 暂未抽 | ✗ |
| 37 | HK_SecuMain.XGRQ | date | 更新时间 | 源表行级版本时间戳, 暂未抽 | ✗ |
| 38 | HK_SecuMain.JSID | number(19) | JSID | 聚源行级版本号, 暂未抽 | ✗ |
| 39 | HK_StockArchives.ID | number(19) | ID | HK_StockArchives 行主键, 已用 CompanyCode 取代 | ✗ |
| 40 | HK_StockArchives.ChiName | varchar2(200) | 公司名称 | 与 HK_SecuMain.ChiName 重名重义, 当前导出取 HK_SecuMain.ChiName 一列 | ✗ |
| 41 | HK_StockArchives.RegAbbr | number(10) | 注册地点 | [注9] 与 CT_SystemConst.DM 关联 (LB=1023), ~200+ 国家地区枚举 (3-中国港澳台 / 110-中国香港 / 142-中国 / 411-开曼群岛 / 446-英属维尔京群岛 / 504-百慕大 等), 暂未抽 | ✗ |
| 42 | HK_StockArchives.InduCHKE | number(10) | 所属行业-港交所 | [注10] 源表字段已不维护, 暂未抽 | ✗ |
| 43 | HK_StockArchives.InduCHS | number(10) | 所属行业-恒生 | [注11] 源表字段已不维护, 可在 `HK_ExgIndustry` 表取代, 暂未抽 | ✗ |
| 44 | HK_StockArchives.CertifiedAccountant | varchar2(100) | 合资格会计师 | 官方填充率 ~21.55%, 暂未抽 | ✗ |
| 45 | HK_StockArchives.Registrars | varchar2(200) | 股份过户处(香港) | 官方填充率 ~68.94%, 暂未抽 | ✗ |
| 46 | HK_StockArchives.Fax | varchar2(50) | 传真 | 官方填充率 ~68.49%, 暂未抽 | ✗ |
| 47 | HK_StockArchives.Eail | varchar2(50) | 邮箱 | 官方拼写错误 (应为 Email), 官方填充率 ~82.65%, 暂未抽 | ✗ |
| 48 | HK_StockArchives.BriefIntroduction | clob | 公司简介 | 官方填充率 ~3.75%, 暂未抽 | ✗ |
| 49 | HK_StockArchives.XGRQ | date | 修改日期 | 行级版本时间戳, 暂未抽 | ✗ |
| 50 | HK_StockArchives.JSID | number(19) | JSID | 聚源行级版本号, 暂未抽 | ✗ |

> 数量小结: 本地 `all.parquet` 共 26 列 (2 列为派生 `*_name`), 全部为 ✓ 导出列; 官方 `HK_SecuMain` 23 列 + `HK_StockArchives` 26 列 = 共 49 个源字段, 当前抽取 22 个 + 派生 2 个 = 26 列, 未抽 ~24 列 (核心缺漏: `DelistingDate` (退市日期) / `TradingUnit` (每手股数) / `TraCurrUnit` (交易货币) / `RegAbbr` (注册地国家) / `XGRQ` (行级时间戳)).

## 备注汇总

### HK_SecuMain

- **[注1] SecuCategory**: 与 `CT_SystemConst.DM` 关联 (LB=1177), 证券类别. 港股库覆盖 22 个值, 含股票类 (3-H股, 51-港股, 53-红筹股, 81-SPAC股份) 与衍生品类 (20-衍生权证, 21-股本权证, 25-牛熊证, 82-SPAC权证) 及债券基金等. 本地派生列 `secu_category_name` 已落. 因子研究取股票时建议 `secucategory IN (3, 51, 53)` 或 `IN (3, 4, 51, 53)` (含大盘). 当前 526 万行中衍生权证 + 牛熊证占 ~97%, 必须过滤.
- **[注2] ListedState**: 与 `CT_SystemConst.DM` 关联 (LB=1176): **1-上市, 5-终止, 9-其他**. 本地分布: 1-上市 18,901 / 5-终止 502,923 / 9-其他 1,425 (注: 大量"终止"是衍生品到期, 非真正退市). 本地派生列 `listed_state_name` 已落.
- **[注3] ListedSector**: 与 `CT_SystemConst.DM` 关联 (LB=207): **1-主板, 4-其他, 6-创业板**. 本地在市股票分布: 1-主板 18,180 / 4-其他 409 / 6-创业板 312. 港股创业板自 2018 年起新规, 与 A 股创业板含义不同.
- **[注7] SecuMarket**: 与 `CT_SystemConst.DM` 关联 (LB=201): **72-香港联交所** (港股库恒为 72, 信息量低, 故当前未导出原列也未派生 exchange).
- **[注8] TraCurrUnit (未导出)**: 与 `CT_SystemConst.DM` 关联 (LB=1068): **1000-美元, 1100-港元, 1160-日本元, 1320-新加坡元, 1420-人民币元, 3000-欧元, 3030-英镑, 5010-加拿大元, 6010-澳大利亚元**. 港股双柜台 / 美元柜台研究需补.

### HK_StockArchives

- **[注4] CompanyCode**: 与 `HK_SecuMain.CompanyCode` 关联, 得到港股的交易代码、简称等. 本表用此关联做 LEFT JOIN.
- **[注5] CompanyType**: 与 `CT_SystemConst.DM` 关联 (LB=1501): **1-境内注册内地国资控制, 2-境内注册内地个人控制, 5-境外注册内地国资控制, 6-境外注册内地个人控制, 9-其他**. 用于识别中资股 (1/2/5/6) vs 非中资 (9).
- **[注6] RegCapitalCurrency**: 与 `CT_SystemConst.DM` 关联 (LB=1548), 注册资本货币单位完整枚举 ~200 项. 港股常见: **1000-美元, 1100-港元, 1420-人民币元, 1430-台湾元, 3000-欧元, 3030-英镑, 3440-俄罗斯卢布**. 本地分布 (非空): 1100 港元 ~80%, 1420 人民币 ~7.6%, 1000 美元 ~4.1%, 其余 < 1%.
- **[注9] RegAbbr (未导出)**: 与 `CT_SystemConst.DM` 关联 (LB=1023), 注册地点 ~200+ 国家地区枚举, 港股常见: **3-中国港澳台, 110-中国香港, 142-中国, 411-开曼群岛, 446-英属维尔京群岛, 504-百慕大**. 红筹 / VIE 结构识别可用此字段, 当前未导出.
- **[注10] InduCHKE (未导出)**: 源表字段已不维护.
- **[注11] InduCHS (未导出)**: 源表字段已不维护, 行业分类需改用 `HK_ExgIndustry` 表.

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
