---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_fi_index_basicinfo — 债券指数基本信息

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

收录中国市场主要债券指数 (中债/上证/深证/中证/中信等) 的静态档案, 含代码/简称/全称/发布机构/基日基点/成份数量/停用日期等。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `Bond_IndexBasicInfo` (table_id=827) |
| 导出脚本 | gild_export.py (key=bond_index_basic) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 中债/上证/深证/中证/中信/银行间/富时等 |
| 时间 | base_date 1984-12-31 ~ 2025-06-03; pub_date 1999-12-30 ~ 2026-05-07 |
| 频率 | 快照 (snapshot), 无时间序列 |

## 3. 数据组织形式

**OV** — 一行一个债券指数的静态档案, 全表行键 = `inner_code`。无 trade_date 维度; base_date/pub_date/end_date 为业务里程碑日期。

## 4. 主键与唯一性

业务主键: `inner_code` — 10,260 行内唯一。`secu_code` 同样唯一 (一一对应)。

## 5. 注意事项

1. 本地 SQL 仅取 13 列, 官方 22 个真字段缺 9 列 (`ComponentType`/`WAMethod` 等), 需要债券子类/加权方式须重写 SQL
2. `index_type` 全部 = 46 (债券类指数), 无过滤价值
3. `secu_market` 集中在 84-其他市场 (99.7%), 因债券指数主要在银行间或场外
4. 未导出 `UpdateTime`/`JSID`, 无字段级增量判断能力
5. 未派生中文名 — `index_type`/`secu_market` 为裸编码, 消费侧需自行 mapping
6. `component_sum` 高 NULL 率 (89%), 大多债券指数不维护此字段
7. 已停用指数 727 行 (`end_date` 非空), 仍保留在本表

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 10,260 |
| 列数 | 13 |
| 文件大小 | ~248 KB |

## 字段定义

> 列: `列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出`
> 备注列保留官方 `[注N]` 编号 + 完整中文枚举映射。
> "是否导出" = 当前 `_sql_bond_index_basic()` SQL 是否包含该列。

### Group: Bond_IndexBasicInfo 列 (bi.*) — 已导出 13 列

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| IndexCode | inner_code | number(10) | False | 指数内部代码 | [注1] 与 SecuMain.InnerCode 关联可取指数代码/简称 (本表已含同源 SecuCode/SecuAbbr, 无须二次 JOIN); 本地 10,260 行内唯一, 作为主键 | ✅ |
| SecuCode | secu_code | varchar2(30) | True | 指数代码 | bi.SecuCode 直出, 本地 10,260 行内唯一; CBA 前缀 4,443 行 (中债 CCDC 系列) | ✅ |
| SecuAbbr | secu_abbr | varchar2(100) | True | 指数简称 | bi.SecuAbbr 直出 | ✅ |
| ChiName | chi_name | varchar2(200) | True | 指数名称 | bi.ChiName 直出, 指数中文全称 | ✅ |
| IndexType | index_type | number(10) | False | 指数类别 | [注2] 与 CT_SystemConst (LB=1266) 关联; 本表 10,260 行全部 = `46-债券类指数` (Bond_IndexBasicInfo 本身就是债券类专表) | ✅ |
| SecuMarket | secu_market | number(10) | True | 证券市场 | [注3] 与 CT_SystemConst (LB=201) 关联; 取值: 71-柜台交易市场, 83-上海证券交易所, 84-其他市场, 89-银行间债券市场, 90-深圳证券交易所; 本地分布: 84 → 10,233 行, 90 → 19 行, 83 → 8 行 (无 71/89) | ✅ |
| PubOrgName | pub_org | varchar2(200) | True | 发布机构名称 | bi.PubOrgName 直出; 本地 Top: 中央国债登记结算 5,455 行, 中证指数 2,540 行, 中证+上交所 841 行, 银行间清算所 436 行, 中国外汇交易中心 404 行 | ✅ |
| CreatIndexOrgName | create_org | varchar2(200) | True | 编制机构名称 | bi.CreatIndexOrgName 直出 | ✅ |
| PubDate | pub_date | date | True | 发布日期 | 官方 value_rate 97.86%; 本地 209 行 NULL | ✅ |
| BaseDate | base_date | date | True | 基日 | 官方 value_rate 97.91%; 本地 211 行 NULL | ✅ |
| BasePoint | base_point | number(10) | True | 基点(点) | 官方 value_rate 97.69%; 本地 234 行 NULL | ✅ |
| ComponentSum | component_sum | number(10) | True | 成份证券数量 | 官方 value_rate 11.69%; 本地 9,138 行 NULL (仅 1,122 行有值, 大多债券指数不维护本字段) | ✅ |
| EndDate | end_date | date | True | 停用日期 | 官方 value_rate 6.6%; 本地 9,533 行 NULL (在用), 727 行已停用 | ✅ |

### Group: Bond_IndexBasicInfo 列 (bi.*) — 未导出 11 列

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | False | ID | 官方表内主键, 不参与业务关联, 本地 SQL 未取; 不影响消费 | ❌ |
| ComponentType | — | number(10) | True | 成份证券类别 | [注4] 与 CT_SystemConst (LB=1008, DM LIKE '15%' OR DM LIKE '17%') 关联; 取值: 1500-债券, 1503-国债, 1506-企债, 1507-公司债, 1509-金融债, 1512-回购, 1515-可转债, 1521-资产证券化产品, 1522-同业存单, 1700-央行公开市场业务, 1703-票据; **未导出** — 本地无法区分国债/企债/可转债等子类指数, 如有此诉求需重写 SQL | ❌ |
| (子标题) | — | — | False | 发布/编制机构 | 官方字典内的分组标题占位符 (无字段), 提示后续 4 列为机构维度 | ❌ |
| PubOrgCode | — | number(10) | True | 发布机构代码 | [注5] 与 LC_InstiArchive.CompanyCode 关联可取机构详细资料; 本地仅有 `pub_org` 文本名, 没有 CompanyCode | ❌ |
| CreatIndexOrgCode | — | number(10) | True | 编制机构代码 | [注6] 与 LC_InstiArchive.CompanyCode 关联可取机构详细资料; 本地仅有 `create_org` 文本名 | ❌ |
| (子标题) | — | — | False | 指数要素 | 官方字典内的分组标题占位符 (无字段), 提示后续若干列为指数构造要素 | ❌ |
| WAMethod | — | number(10) | True | 加权方式 | [注7] 与 CT_SystemConst (LB=1265) 关联; 取值: 1-持仓市值加权, 2-产量加权, 3-自由流通市值加权, 4-自由流通股本加权, 5-调整自由流通股本加权, 6-分档自由流通市值加权, 7-调整自由流通市值加权, 10-流通股加权, 11-派许加权, 12-预期股息率加权, 13-流通股比例分级靠档加权, 30-总股本加权, 33-债券发行量加权, 34-债券流通托管量加权, 40-调整流通股本加权, 41-调整流通市值加权, 42-流通市值加权, 43-总市值加权, 44-风格评分加权法, 45-基本面加权, 46-等权, 47-股息加权, 48-市盈率加权, 49-流动性加权, 50-持仓量加权, 51-消费量加权, 52-波动率倒数加权, 53-固定权重, 54-波幅加权, 55-贝塔系数加权, 56-收益率加权, 57-调整总市值加权, 60-等风险加权, 61-ESG评分加权, 62-持股金额加权, 63-成交量加权, 64-消费金额加权, 65-债券余额加权, 66-份额加权; 官方 value_rate 92.09%; **未导出** — 债券指数主要使用 33/34/65 等债券特有加权方式, 如有此诉求需重写 SQL | ❌ |
| ComponentAdPeriod | — | number(10) | True | 成份证券调整周期 | [注8] 与 CT_SystemConst (LB=1264) 关联; 取值: 1-每日, 7-每周, 15-半个月, 30-一个月, 60-两个月, 90-三个月, 120-四个月, 183-半年, 365-一年, 997-自动调整, 998-不定期调整, 999-其他; 官方 value_rate 97.16%; **未导出** | ❌ |
| IndexRemark | — | clob | True | 指数简介 | 官方 value_rate 54.85%, 自由文本简介; **未导出** — clob 字段加载体积大, 本地 SQL 主动避开 | ❌ |
| UpdateTime | — | date | False | 更新时间 | 字段级最新更新时间; **未导出** — 导致本地无法做字段级增量判断, 仅能靠 parquet mtime 估计跑批时间 | ❌ |
| JSID | — | number(19) | False | JSID | 官方内部记录序列, 不参与业务关联; **未导出** | ❌ |

### 字段对齐汇总

- 官方 `Bond_IndexBasicInfo` 含 **22 个真字段 + 2 个分组标题占位符**, 共 24 行 (order_id 1-24)
- 本地 SQL 导出 **13 列** (全部为官方真字段, 列名重命名为 snake_case)
- 缺 9 列真字段: `ID` / `ComponentType` / `PubOrgCode` / `CreatIndexOrgCode` / `WAMethod` / `ComponentAdPeriod` / `IndexRemark` / `UpdateTime` / `JSID`
- 缺 2 个官方分组标题占位符 (无业务字段, 不影响消费)
- 本地 parquet `shape = (10260, 13)`, 与 SQL 导出列数一致

### Group: 派生中文名 (本地未生成)

cn_eq_index_basicinfo 在 SQL 中 LEFT JOIN CT_SystemConst 派生了 `index_type_name` / `wa_method_name` / `component_type_name`; 本表当前 SQL **未派生任何中文名**, 消费侧需要时只能手工 mapping (`{46: '债券类指数'}` 等)。

## 备注汇总

| 注号 | 字段 | 关联表/常量库 | 摘要 |
|---|---|---|---|
| 注1 | IndexCode | SecuMain.InnerCode | 取指数代码、简称 (本表已含同源 SecuCode/SecuAbbr) |
| 注2 | IndexType | CT_SystemConst (LB=1266 AND DM IN (46)) | 债券类指数 (本表恒为 46) |
| 注3 | SecuMarket | CT_SystemConst (LB=201 AND DM IN (83,84,89,90,71)) | 证券市场枚举 |
| 注4 | ComponentType | CT_SystemConst (LB=1008, DM LIKE '15%' OR '17%') | 债券子类 (国债/企债/可转债等), **本地未导出** |
| 注5 | PubOrgCode | LC_InstiArchive.CompanyCode | 发布机构代码, **本地未导出** |
| 注6 | CreatIndexOrgCode | LC_InstiArchive.CompanyCode | 编制机构代码, **本地未导出** |
| 注7 | WAMethod | CT_SystemConst (LB=1265) | 加权方式枚举, **本地未导出** |
| 注8 | ComponentAdPeriod | CT_SystemConst (LB=1264) | 调仓周期枚举, **本地未导出** |

> 官方字典对应的注号为 `注1~注7` (按 remark_no 排列), 此处按本地业务重要性重新编号 (注4/注7/注8 对应官方注4/注7); 实际查询官方原始 remark_no 请回到 https://dd.gildata.com/#/tableShow/827/column 。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
