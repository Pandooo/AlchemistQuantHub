---
matrix_schema:
  symbol_col: secucode
  form: OOTV
  ann_date_col: excutedate
  biz_date_col: excutedate
  object1_col: secucode
  object2_col: industrynum
  start_date_col: excutedate
  end_date_col: canceldate
  indicator_col: classification
  visibility_semantics: effective_date_assumed_no_separate_announcement_date
  state_semantics: interval_classification_state
  missing_semantics: explicit_no_classification_after_state_expand
  field_roles:
    ann_date: excutedate
    biz_date: excutedate
    symbol: secucode
    object1: secucode
    object2: industrynum
    indicator: classification
    start_date: excutedate
    end_date: canceldate
---

# hk_eq_stock_industry — 港股公司行业划分 (恒生分类)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

港股上市公司的恒生行业分类 (HSI 体系) 历史归属, 含一/二/三级分类的区间式进出记录。通过 `[excutedate, canceldate)` 半开区间表达归属关系。

## 时间语义

- `ann_date`: `excutedate`。raw 未导出独立公告/发布日期, 当前以区间生效日近似可见日。
- `biz_date`: `excutedate`。该字段同时表示状态区间起点；区间终点为 `canceldate`。
- 下游 matrix metadata 必须保留 `visibility_semantics=effective_date_assumed_no_separate_announcement_date`; 如未来补到真实公告日, 需要重建对应 matrix。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `HK_ExgIndustry` (table_id=720) + `HK_IndustryCategory` (table_id=721) + `HK_SecuMain` |
| 导出脚本 | gild_export.py (key=hk_industry) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港交所上市公司 (仅 Standard=100 恒生分类) |
| 时间 | excutedate 2005-11-25 ~ 2026-05-11 (canceldate >= 2016-01-01 过滤) |
| 频率 | 区间式快照 (非时间序列) |

## 3. 数据组织形式

**OOTV (区间式归属)** — 证券 (secucode) × 行业三元组 (standard, classification, industrynum) × 时间区间 [excutedate, canceldate)。同公司同时点占据 3 行 (一/二/三级各一)。

## 4. 主键与唯一性

业务主键: `(secucode, standard, classification, industrynum, excutedate)` — 无重复。

## 5. 注意事项

1. 仅恒生分类 (Standard=100), 其他标准 (GICS/MSCI 等) 被过滤
2. `CancelDate >= 2016-01-01` 时间窗, 2016 前已撤销的归属不在本地
3. 同公司同时点同时占据 3 行 (classification=1/2/3), 只要一级行业需先过滤
4. 区间式归属, 非按日快照; 时点查询用 `excutedate <= t AND (canceldate IS NULL OR canceldate > t)`
5. `industrynum` 跨级可能重复, 应以 `(classification, industrynum)` 或 `industrycode` 标识行业
6. `ifexecuted=1` 仅反映当前快照, 历史回测必须走时点切片

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 97,183 |
| 列数 | 14 |
| 证券数 | 27,151 (distinct secucode) |

## 字段定义

> 列: `列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出`
> 备注列保留官方 `[注N]` 编号 + 完整中文枚举映射 (单元格内换行用 `<br>`).
> 本地列名全部 lower-case, 由 pandas 读 Oracle 后转小写得到.

### Group: HK_ExgIndustry 列 (ei.*) — 港股公司行业划分主表

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | False | ID | 表主键, 不参与业务关联; SQL 未 SELECT | ❌ |
| CompanyCode | companycode | number(10) | False | 公司内码 | [注1] 与 HK_SecuMain.CompanyCode 关联, 得港股交易代码、简称等. 本地保留为 companycode 列, 同时通过 JOIN 派生 secucode / secuabbr | ✅ |
| Standard | standard | number(10) | False | 行业划分标准 | [注2] 具体描述: 8-聚源行业分类, 12-中证指数行业分类, 17-聚源全球行业分类B, 22-证监会行业分类2012版, 24-申万行业分类2014版(停更), 37-中信行业2019分类, 38-申万行业分类(新), **100-恒生行业分类**. 本表 SQL 锁 Standard=100, 单一值 | ✅ |
| IndustryNum | industrynum | number(10) | False | 行业编码 | [注3] 行业内部编码 — 当 Standard ∈ (8,12,22,24,100) 时, 与 HK_IndustryCategory.IndustryNum 关联得行业名称; 当 Standard ∈ (17,37,38) 时, 与 CT_IndustryType.IndustryNum 关联. 本表 Standard=100 走 HK_IndustryCategory 分支, 一级 14 个 / 二级 44 个 / 三级 162 个 distinct 值 | ✅ |
| ExcuteDate | excutedate | date | False | 生效日期 | 该公司进入该行业的起始日 | ✅ |
| CancelDate | canceldate | date | True | 取消日期 | value_rate 28.15%, NULL 表示当前仍在该行业 (与 ifexecuted=1 对齐) | ✅ |
| IfExecuted | ifexecuted | number(3) | True | 是否执行 | [注4] 固定常量: **1-是 (当前有效), 2-否 (已撤销)**. 本地分布: 1 共 33,162 行 (34.1%), 2 共 64,021 行 (65.9%) | ✅ |
| XGRQ | updatetime | date | False | 修改时间 | 记录最近一次 Oracle 端修改时间; SQL 别名为 UpdateTime | ✅ |
| JSID | — | number(19) | False | JSID | 内部记录序列, SQL 未 SELECT | ❌ |

### Group: HK_IndustryCategory 列 (ic.*) — 港股行业分类字典 (LEFT JOIN 解码)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | False | ID | 字典表主键; SQL 未 SELECT | ❌ |
| Standard | — | number(10) | False | 行业分类标准 | [注5] 具体描述: 8-聚源, 12-中证指数, 22-证监会2012, 24-申万2014, **100-恒生**. JOIN 条件 ei.Standard = ic.Standard, 与 ei.Standard 等价, 本地通过 ei.Standard 保留, ic 侧未单独导出 | ❌ (与 ei.standard 同源) |
| InfoPublDate | — | date | True | 发布日期 | 行业分类标准的官方发布日 (非个股归属生效日); SQL 未 SELECT | ❌ |
| ExcuteDate | — | date | False | 生效日期 | 行业分类标准本身的生效日 (非个股归属生效日); SQL 未 SELECT — 个股侧 ExcuteDate 已用 ei.ExcuteDate | ❌ |
| CancelDate | — | date | True | 取消日期 | 行业分类标准本身的撤销日; SQL 未 SELECT | ❌ |
| IfExecuted | — | number(3) | True | 是否有效 | [注6] 固定常量 1-是, 2-否. 行业分类标准自身是否有效; SQL 未 SELECT (个股侧已有 ei.IfExecuted) | ❌ |
| PubOrgCode | — | number(10) | True | 发布机构代码 | [注7] 与 LC_InstiArchive.CompanyCode 关联得发布机构名称; SQL 未 SELECT | ❌ |
| IndustryNum | (内部 JOIN 键) | number(10) | False | 行业编码 | JOIN 条件 ei.IndustryNum = ic.IndustryNum, 与 ei.IndustryNum 等价, 本地通过 ei.IndustryNum 保留 | ❌ (与 ei.industrynum 同源) |
| IndustryName | industryname | varchar2(50) | True | 行业名称 | 中文行业名 (如 "金融业" / "软件服务" / "数码解决方案服务") | ✅ |
| IndustryNameFT | — | varchar2(50) | True | 行业名称(繁体) | 繁体中文行业名; SQL 未 SELECT | ❌ |
| IndustryNameAbbr | industrynameabbr | varchar2(50) | True | 行业名称简称 | 英文/拼音简称 (如 "Conglomerates" / "Utilities"). value_rate 15.82% 官方, 本地 91.1% (88,547/97,183 非空) — JOIN 后未匹配的较少 | ✅ |
| ChiSpelling | — | varchar2(50) | True | 行业拼音简称 | 中文拼音简称; SQL 未 SELECT | ❌ |
| IndustryCode | industrycode | varchar2(10) | True | 行业代码 | 恒生体系行业代码, 一级 2 位 (如 "80" 综合企业 / "40" 公用事业) / 二级 4 位 (如 "8000") / 三级 6 位 (如 "800010") | ✅ |
| FatherIndustryCode | fatherindustrycode | varchar2(10) | True | 父类行业代码 | 上一级行业的 IndustryCode; classification=1 时全 NULL (顶层无父); classification=2/3 时全非空, 形成 IndustryCode → FatherIndustryCode 的树状链 | ✅ |
| Classification | classification | number(10) | True | 行业级别 | 层级编号 — 1 (一级, 31,570 行) / 2 (二级, 32,052 行) / 3 (三级, 33,561 行); 同公司同时点存在 3 行平行归属 | ✅ |
| XGRQ | — | date | False | 更新时间 | 字典记录最近修改时间; SQL 未 SELECT (个股侧已有 ei.XGRQ → updatetime) | ❌ |
| JSID | — | number(19) | False | JSID | 内部记录序列, SQL 未 SELECT | ❌ |

### Group: HK_SecuMain 列 (sm.*) — 港股证券主表 (JOIN 解码)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| SecuCode | secucode | varchar2(30) | True | 证券代码 | sm.SecuCode 直出, 港股 5 位代码 (如 00700 腾讯, 09988 阿里-W) | ✅ |
| SecuAbbr | secuabbr | varchar2(100) | True | 证券简称 | sm.SecuAbbr 直出, 中文 / 英文简称混合 (如 "长和" / "中电控股") | ✅ |
| CompanyCode | (内部 JOIN 键) | number(10) | False | 公司内码 | JOIN 条件 ei.CompanyCode = sm.CompanyCode, 本地通过 ei.companycode 保留 | ❌ (与 ei.companycode 同源) |
| (其余 ~18 列) | — | — | — | — | InnerCode / SecuMarket / ListedDate / DelistedDate 等; SQL 仅取 SecuCode / SecuAbbr | ❌ |

### 字段对齐汇总

- `HK_ExgIndustry` 官方 9 列 → 本地导出 6 列 (companycode, standard, industrynum, excutedate, canceldate, ifexecuted, updatetime); ID / JSID 跳过 (运维信息)
- `HK_IndustryCategory` 官方 17 列 → 本地导出 5 列 (industryname, industrynameabbr, industrycode, fatherindustrycode, classification); Standard / IndustryNum 与 ei 侧同源跳过, InfoPublDate / ExcuteDate / CancelDate / IfExecuted (字典自身版本)/ IndustryNameFT / ChiSpelling / PubOrgCode / XGRQ / ID / JSID 跳过
- `HK_SecuMain` 仅按需取 2 列 (secucode, secuabbr); CompanyCode 与 ei 侧同源跳过
- 合计 14 列 (6 + 5 + 2 + 1 updatetime), 与 parquet `shape[1]=14` 完全一致

## 备注汇总

| 注号 | 字段 | 关联表/常量库 | 摘要 |
|---|---|---|---|
| 注1 | ei.CompanyCode | HK_SecuMain.CompanyCode | 取港股交易代码、简称等 (本地已 JOIN 为 secucode / secuabbr) |
| 注2 | ei.Standard | 固定枚举 (无关联表) | 8 / 12 / 17 / 22 / 24 / 37 / 38 / 100 — 本表 SQL 锁 100 (恒生分类) |
| 注3 | ei.IndustryNum | HK_IndustryCategory.IndustryNum (Standard ∈ {8,12,22,24,100}) / CT_IndustryType.IndustryNum (Standard ∈ {17,37,38}) | 行业编码分流; 本表 Standard=100 走 HK_IndustryCategory 分支, 本地已 LEFT JOIN 解码 |
| 注4 | ei.IfExecuted | 固定常量 (无关联表) | 1-是 (当前有效) / 2-否 (已撤销) |
| 注5 | ic.Standard | 固定枚举 (无关联表) | 8 / 12 / 22 / 24 / 100 — 字典侧描述比 ei 侧少, 不含 17 / 37 / 38 (这三套走 CT_IndustryType) |
| 注6 | ic.IfExecuted | 固定常量 (无关联表) | 1-是 / 2-否 — 注意这是 **行业分类标准自身**是否有效, 与 ei.IfExecuted (个股归属是否有效) 是两层语义, 易混淆 |
| 注7 | ic.PubOrgCode | LC_InstiArchive.CompanyCode | 行业分类的发布机构 (本表 Standard=100 对应恒生指数公司, 不重要), SQL 未 SELECT |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是证券 x 行业层级 x 区间的 OOTV 归属。转 matrix 必须生成事件日完整状态快照；ifexecuted/current 字段只可作当前状态辅助，不能回填历史。
