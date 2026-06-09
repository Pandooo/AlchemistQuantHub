---
matrix_schema:
  ann_date_col: enddate
  biz_date_col: enddate
  symbol_col: stockcode
  form: OOTV
  object1_col: indexcode
  object2_col: stockcode
  snapshot_date_col: enddate
  value_col: weight
  state_semantics: weight_snapshot
  missing_semantics: absence_unknown_unless_complete_snapshot
  field_roles:
    ann_date: enddate
    biz_date: enddate
    symbol: stockcode
    object1: indexcode
    object2: stockcode
    value: weight
    snapshot_date: enddate
---

# cn_eq_index_weight — 指数成分股权重

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

主要指数成分证券的权重快照, 含中证/上证/深证/国证/申万等发布机构的日/月末权重数据。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_IndexComponentsWeight (table_id=296) |
| 导出脚本 | gild_export.py (key=index_weight) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股成分股 (SH/SZ + OTHER) |
| 时间 | 1997 ~ 至今 |
| 频率 | 非统一 — 中证 300/500 月末, 部分指数日度 |

## 3. 数据组织形式

OOTV (指数 x 成分股 x 快照日期 x 权重) — 四维稀疏表。非稠密日频面板, 相邻 enddate 间可能跳过多个交易日。

## 5. 主键与唯一性

业务主键: `(indexcode, stockcode, enddate)` — 极少量重复 (<0.001%), 消费时 drop_duplicates(keep='last')。

## 6. 注意事项

1. 频率非统一日频 — 不同指数发布频率差异极大, 下游需按 indexcode 探测发布节奏
2. 负权重存在 — 部分增强/对冲指数, 不可一刀切 weight > 0 过滤
3. 基金指数权重为 0 — 源表口径, 非缺失
4. 仅 A 股范围 — 港股/美股/基金成分被 INNER JOIN SecuMain 过滤掉

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~2.36 亿 (30 个年文件合计) |
| 列数 | 5 |

## 字段定义

源表 `LC_IndexComponentsWeight` 共 8 列, 本地落地 5 列 (经 SQL JOIN + 派生改写后)。

### LC_IndexComponentsWeight (源表, 8 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | 否 | ID | — | 否 |
| IndexCode | (派生为 indexcode) | number(10) | 否 | 指数内部编码 | [注1] 指数内部编码 (IndexCode): 与"证券主表 (SecuMain)"中的"证券内部编码 (InnerCode)"关联, 得到指数的代码、简称等。 — 导出 SQL 已 JOIN SecuMain 翻译为 SecuCode, 不保留原始 InnerCode | 派生 |
| InnerCode | (派生为 stockcode + stockexchange) | number(10) | 否 | 成份股内部编码 | [注2] 成份股内部编码 (InnerCode): 关联不同主表查询证券基本信息。当 0<InnerCode<=1000000 时, 与 SecuMain.InnerCode 关联; 当 1000000<InnerCode<=2000000 时与 HK_SecuMain 关联; 当 7000000<InnerCode<=10000000 时与 US_SecuMain 关联; 当 4000000<InnerCode<=6000000 或 12000000<InnerCode<=13000000 或 25000000<InnerCode<=26000000 时与 FM_AMACProduct 关联。 — 导出 SQL 仅 JOIN SecuMain (A 股 + B 股), 港股 / 美股 / 基金类成份股翻译会失败, 当前不在本地落地范围 | 派生 |
| InfoSource | — | varchar2(200) | 是 | 信息来源 | — | 否 |
| EndDate | enddate | date | 否 | 截止日期 | 权重快照截止日 (官方未声明含义边界, 实测为权重生效日) | 是 |
| Weight | weight | number(18,6) | 否 | 权重(%) | 单位为百分比, 0-100; 中证基金指数暂展示为 0 | 是 |
| UpdateTime | — | date | 否 | 更新时间 | 聚源行级更新时间, 用于去重时保留最新, 本地未导出 | 否 |
| JSID | — | number(19) | 否 | JSID | 聚源行 ID, 本地未导出 | 否 |

### SecuMain (关联表, 20 列, 仅列与本导出相关字段)

JOIN 用途: `idx.InnerCode = LC_IndexComponentsWeight.IndexCode` 取 `idx.SecuCode` 作为 `indexcode`; `stk.InnerCode = LC_IndexComponentsWeight.InnerCode` 取 `stk.SecuCode` 作为 `stockcode`, 同时按 `stk.SecuMarket` 派生 `stockexchange`。

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | 否 | ID | — | 否 |
| InnerCode | (JOIN 键) | number(10) | 否 | 证券内部编码 | 聚源全库统一证券键, 用于 JOIN, 不落地 | 否 |
| CompanyCode | — | number(10) | 是 | 公司代码 | [注1] 公司代码 (CompanyCode): 当本表 SecuCategory IN (8,13) 即基金相关时, 对应基金管理人代码可通过 InnerCode 关联 MF_FundArchives.InnerCode 取 InvestAdvisorCode | 否 |
| SecuCode | indexcode (来自 idx) / stockcode (来自 stk) | varchar2(30) | 是 | 证券代码 | 6 位证券代码字符串 (指数 6 位代码 / 股票 6 位代码) | 是 |
| ChiName | — | varchar2(200) | 是 | 中文名称 | — | 否 |
| ChiNameAbbr | — | varchar2(100) | 是 | 中文名称缩写 | — | 否 |
| EngName | — | varchar2(200) | 是 | 英文名称 | — | 否 |
| EngNameAbbr | — | varchar2(50) | 是 | 英文名称缩写 | — | 否 |
| SecuAbbr | — | varchar2(100) | 是 | 证券简称 | — | 否 |
| ChiSpelling | — | varchar2(50) | 是 | 拼音证券简称 | — | 否 |
| ExtendedAbbr | — | varchar2(100) | 是 | 扩位简称 | — | 否 |
| ExtendedSpelling | — | varchar2(50) | 是 | 拼音扩位简称 | — | 否 |
| SecuMarket | (派生为 stockexchange) | number(10) | 是 | 证券市场 | [注2] 证券市场 (SecuMarket) 与 CT_SystemConst.DM 关联 (LB=201)。导出 SQL 仅显式翻译 83→SH, 90→SZ, 其他→OTHER。完整码表 (节选): 10-上海期货, 13-大商所, 15-郑商所, 18-北交所, 72-港交所, 78-纽交所, 83-上交所, 84-其他, 89-银行间债券, 90-深交所, 310-机构间私募。 | 派生 |
| SecuCategory | — | number(10) | 是 | 证券类别 | [注3] 证券类别 (SecuCategory) 与 CT_SystemConst.DM 关联 (LB=1177)。常用值: 1-A股, 2-B股, 4-大盘 (指数), 8-开放式基金, 9-可转债, 13-投资基金, 41-中国存托凭证, 55-优先股, 79-深市代理港交所股票, 80-沪市代理港交所股票。 | 否 |
| ListedDate | — | date | 是 | 上市日期 | — | 否 |
| ListedSector | — | number(10) | 是 | 上市板块 | [注4] 上市板块 (ListedSector) 与 CT_SystemConst.DM 关联 (LB=207): 1-主板, 2-中小企业板, 3-三板, 4-其他, 5-大宗交易系统, 6-创业板, 7-科创板, 8-北交所股票。 | 否 |
| ListedState | — | number(10) | 是 | 上市状态 | [注5] 上市状态 (ListedState) 与 CT_SystemConst.DM 关联 (LB=1176): 1-上市, 3-暂停, 5-终止, 9-其他。 | 否 |
| ISIN | — | varchar2(20) | 是 | ISIN代码 | — | 否 |
| XGRQ | — | date | 否 | 更新时间 | — | 否 |
| JSID | — | number(19) | 否 | JSID | — | 否 |

### 落地 parquet 字段 schema

| 列名 | 类型 | 来源 SQL 表达式 | 说明 |
|---|---|---|---|
| indexcode | string (object) | `idx.SecuCode` | 指数 6 位证券代码 (例 `000300`, `000905`) |
| stockcode | string (object) | `stk.SecuCode` | 成份股 6 位证券代码 |
| stockexchange | string (object) | `CASE stk.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' ELSE 'OTHER' END` | 交易所 (派生): SH / SZ / OTHER |
| enddate | datetime64[us] | `cw.EndDate` | 权重快照日期 |
| weight | float64 | `cw.Weight` | 权重 (%) |

## 备注汇总

源表 `LC_IndexComponentsWeight` 备注:
- **[注1] IndexCode**: 指数内部编码 (IndexCode): 与"证券主表 (SecuMain)"中的"证券内部编码 (InnerCode)"关联, 得到指数的代码、简称等
- **[注2] InnerCode**: 成份股内部编码 (InnerCode): 关联不同主表查询证券基本信息。当 0<InnerCode<=1000000 时与 SecuMain.InnerCode 关联; 当 1000000<InnerCode<=2000000 时与 HK_SecuMain 关联; 当 7000000<InnerCode<=10000000 时与 US_SecuMain 关联; 当 4000000<InnerCode<=6000000 或 12000000<InnerCode<=13000000 或 25000000<InnerCode<=26000000 时与 FM_AMACProduct 关联

源表 `SecuMain` 备注 (仅与本导出相关条目):
- **[注1] CompanyCode**: 当 SecuCategory IN (8,13) 基金相关时, 对应基金管理人代码可通过 InnerCode 关联 MF_FundArchives.InnerCode 取 InvestAdvisorCode
- **[注2] SecuMarket**: 与 CT_SystemConst.DM 关联 (LB=201), 主要代码: 83-上交所, 90-深交所, 18-北交所, 72-港交所, 78-纽交所, 89-银行间债券
- **[注3] SecuCategory**: 与 CT_SystemConst.DM 关联 (LB=1177), 主要代码: 1-A股, 2-B股, 4-大盘 (指数), 8-开放式基金, 9-可转债, 41-CDR, 55-优先股
- **[注4] ListedSector**: 与 CT_SystemConst.DM 关联 (LB=207): 1-主板, 2-中小企业板, 3-三板, 6-创业板, 7-科创板, 8-北交所股票
- **[注5] ListedState**: 与 CT_SystemConst.DM 关联 (LB=1176): 1-上市, 3-暂停, 5-终止, 9-其他

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是指数 x 成分股 x 权重日期的 OOTV 权重快照。转 matrix 时每个 enddate 必须作为完整权重截面解释；未出现在该快照的成分不得沿用旧权重。
