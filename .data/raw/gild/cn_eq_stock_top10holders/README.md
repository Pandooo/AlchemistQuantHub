---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OOTV
  object1_col: secucode
  object2_col: shserial
  indicator_col: infotypecode
  snapshot_date_col: enddate
  value_col: holdsum
  state_semantics: topn_holder_snapshot
  missing_semantics: outside_topn_unknown
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
    object1: secucode
    object2: shserial
    indicator: infotypecode
    value: holdsum
    snapshot_date: enddate
---

# cn_eq_stock_top10holders — A 股前十大股东

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股上市公司前十大股东与前十大流通股东明细, 每条记录对应"某公司 x 某报告期 x 一位股东"的快照, 含持股数、持股比例、限售/无限售拆分、变动方向、质押/冻结、关联关系等. 来源聚源 LC_MainSHListNew (主表) + LC_STIBMainSHList (科创板), 按年分区合并.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_MainSHListNew (table_id=314) + LC_STIBMainSHList (table_id=2513) |
| 导出脚本 | gild_export.py (key=top10_shareholders, type=by_year) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股 (含科创板 688*), SecuCategory=1, SecuMarket IN (83, 90), 不含北交所 |
| 时间 | 1992-02-28 至今 (主表), 2019 起 (STIB) |
| 频率 | 季频为主 (含半年报/年报披露), 不规则 (发行前/临时公告) |

## 3. 数据组织形式

OOTV (Object1 x Object2 x Time x Value) — 多对多 panel. Object1=secucode (股票), Object2=shno+shserial (股东排名+序号), Time=enddate (报告期截止日), Value=持股数/占比/限售拆分/变动/质押冻结等. InfoTypeCode=1 (前十大股东) 与 =2 (前十流通股东) 各自独立, 按年分区.

## 4. 目录结构

    cn_eq_stock_top10holders/
    ├── 1990.parquet ~ 2026.parquet   # 按 enddate 年份分区, 主表 + STIB 合并
    ├── incr.parquet                  # 增量 (仅主表, 28 列)
    └── README.md

## 5. 主键与唯一性

业务主键: `(secucode, exchange, enddate, infotypecode, shno, shserial)` (主表); STIB 段无 shserial, 退化为 `(secucode, exchange, enddate, infotypecode, shno)`.

主表中 shserial ~20% NaN; 主表非 STIB 段约 8-10% 行存在 5x 重复 (集中在 118xxx 特殊代码段), 消费前需 drop_duplicates.

## 6. 注意事项

1. InfoTypeCode 仅覆盖 1 (前十大股东) 和 2 (前十流通股东), 4/5/6/7 类型未本地化
2. STIB 字段差异: SHSN->SHNo, SHName->SHList, PCTOfAFloatShares->PCTOfFloatShares; STIB 无 SHSerial / SHTypeCode / SHType
3. 5x 重复行需 drop_duplicates 处理
4. shserial 主表 ~20% NaN, STIB 100% NaN
5. shtype / shtypecode STIB 段 100% NaN
6. incr.parquet 仅含主表 SQL (28 列), 不含 STIB 段
7. 本地合并 48 列 (主表 27 列 + STIB 独有扩展列)
8. 1990/1991 parquet 仅极少回填数据

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 (总计) | ~6,106,528 (1990-2026 全部年文件) |
| 列数 | 48 |
| 频率 | 季频为主, 按 enddate 年份分区 |
| incr.parquet | 仅主表 SQL, 28 列, 不含 STIB |
| 时间跨度 | 1992-02-28 ~ 2026-04-21 (enddate) |

## 字段定义

主表 (`LC_MainSHListNew`) 官方 65 列 (含 5 个分组占位), STIB (`LC_STIBMainSHList`) 官方 55 列 (含 5 个分组占位)。本地合并落 **48 列** — 主表导出 27 列 + STIB 独有 `RefinanceLoanShare / ShareCharacterStatement / PrefShareWithVotRight / VotingRightsVol / VotingRightsRatio / SpecialVotingRightsVol / HoldOthterShareSum / HoldShareASum / RestrainedShareA / UnstintedShareA / HoldShareBSum / RestrainedShareB / UnstintedShareB / HoldShareCSum / HoldShareDSum / HoldOthterComShareSum / PFStatement / ConnectionStatement / ActInConcertStatement / InfoSource` 等扩展列 (STIB 段有值时填入, 主表段为 NaN)。

> 列出顺序按 `LC_MainSHListNew` 官方 order_id; STIB 独有列以 ★ 标注; "是否导出"指本地 parquet 是否含该列。

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | — | number(19) | N | ID | 主键 (内部 ID) | ✗ |
| `CompanyCode` | — (JOIN) | number(10) | N | 公司代码 | [注 1] 关联 `SecuMain.CompanyCode` 取交易代码/简称; 本地已 JOIN 后落 `secucode` | ✗ |
| `EndDate` | `enddate` | date | N | 截止日期 | 报告期截止日 (季频为主); 按年份分块 | ✓ |
| `InfoPublDate` | `infopubldate` | date | Y | 信息发布日期 | PIT 锚点; 增量列 (`incr_pub_col`) | ✓ |
| `InfoSource` | `infosource` | varchar2(50/200) | Y | 信息来源 | 公告类型 (年报/季报/临时公告等); ★ STIB 与主表均有 | ✓ |
| `InfoTypeCode` | `infotypecode` | number(3/10) | N | 信息类别编码 | [注 2] 本地硬过滤 ∈ {1=前十大股东, 2=前十大流通股东}; 字典还包括 4/5/6/7 未本地化 | ✓ |
| `SHNo` | `shno` | number(10) | N | 股东排名 | [注 3] `InfoTypeCode=1` 时为前十大排名, `=2` 时为流通股东排名; STIB 表对应字段是 `SHSN` (别名映射) | ✓ |
| `SHSerial` | `shserial` | number(10) | N (主) / — (STIB) | 股东序号 | 行内序号; **STIB 表无此字段**, STIB 行恒为 NaN | ✓ |
| `GDID` / `SHID` | — | number(10) | Y | 股东 ID | [注 4] 关联企业码表 (`EP_CompanyMain`) 或证券码表 (`SecuMainAll`) 取标准名称; 主表 `GDID` / STIB `SHID` 当前**未导出** | ✗ |
| `SHList` / `SHName` | `shlist` | varchar2(200) | Y | 股东名称 | [注 5] 公告原始披露值; STIB 字段名 `SHName` 别名映射为 `SHList` | ✓ |
| `SHAttribute` | `shattribute` | number(10) | Y | 股东属性 | [注 6] 字典 LB=1783: 1=自然人 / 2=企业 / 3=证券品种 / 99=其他 | ✓ |
| `SHKindCode` | `shkindcode` | number(10) | Y | 股东性质编码 | [注 7] 字典 LB=1026 (NOT IN 13/16/40/50/60/61/67): 1-封闭式投资基金/2-开放式投资基金/3~6-金融机构(信托/保险/期货/银行)/7-公益基金/8-投资咨询/9-风险投资/10-金融租赁/11-院校/12-研究院/14-工会/15-财务公司/17-资产管理/18-自然人/19-国资局/20-基金管理/21-基金专户/22-证券公司/30-社保/35-企业年金/37-券商集合资管/38-信托单一/39-信托集合/64-保险投资组合/66-保险资管产品/68-基本养老/98-一般企业/99-其他金融产品 | ✓ |
| `SHKind` | `shkind` | varchar2(50) | Y | 股东性质 | `SHKindCode` 的文本描述 | ✓ |
| `SHTypeCode` | `shtypecode` | number(10) | Y | 股东类别编码 | [注 8] 字典 LB=1368: 10-国有股东 / 20-外资股东 / 90-其他股东; **STIB 表无此字段**, STIB 行恒为 NaN (合并后本地约 40% notna) | ✓ |
| `SHType` | `shtype` | varchar2(50) | Y | 股东类别 | `SHTypeCode` 的文本描述; STIB 行恒 NaN | ✓ |
| `HoldSum` | `holdsum` | number(16,0) | Y | 持股数(股) | [注 9] `InfoTypeCode=1`: 总持股数; `=2`: 无限售股数 | ✓ |
| `RestrainedTShare` | `restrainedtshare` | number(16,0) | Y | 其中:有限售股数(股) | 本地 2024 notna≈45.5% (字典 value_rate 38.78%) | ✓ |
| `UnstintedTShare` | `unstintedtshare` | number(16,0) | Y | 其中:无限售股数(股) | 本地 2024 notna≈94.6% | ✓ |
| `RefinanceLoanShare` | `refinanceloanshare` | number(16,0) | Y | 包含转融通借出股份的限售股数(股) | ★ 主表 value_rate=0% (近全空); STIB 段 value_rate=24.75%, 本地 2024 notna≈5.7% (主要来自 STIB 段) | ✓ |
| `ShareCharacterStatement` | `sharecharacterstatement` | varchar2(50) | Y | 股本性质描述 | ★ 主表官方 value_rate=98.21% 实际此列**未由主表 SQL 导出**; 本地此列数据全部来自 STIB 段 (`LC_STIBMainSHList`), 2024 notna≈20.7% | ✓ |
| `HoldChangeType` | `holdchangetype` | number(10) | Y | 持股变动类型 | [注 10] 字典 主表: `1-不变/2-增加/3-减少/4-新进`; STIB 表注 6: `1-不变/2-增加/3-减少/4-新进` | ✓ |
| `HoldSumChange` | `holdsumchange` | number(16,0) | Y | 持股数量增减(股) | 相对上一报告期的增减股数 | ✓ |
| `HoldSumChangeRate` | `holdsumchangerate` | number(16/19, 6/10) | Y | 持股比例增减幅度(%) | 相对上一报告期的占比增减 | ✓ |
| `PCTOfTotalShares` | `pctoftotalshares` | number(10,6) | Y | 占总股本比例(%) | [注 11] `InfoTypeCode=1`: 持股数/总股本 ×100; `=2`: 无限售股数/总股本 ×100 | ✓ |
| `PCTOfFloatShares` / `PCTOfAFloatShares` | `pctoffloatshares` | number(10,6) | Y | 占流通 A 股比例(%) | [注 12] = 无限售流通 A 股 / 已上市无限售人民币普通股 × 100; STIB 字段名 `PCTOfAFloatShares` 别名映射 | ✓ |
| `PCTOfNRShares` | `pctofnrshares` | number(10,6) | Y | 占无限售股份比例(%) | [注 13] = 无限售条件股数 / 已上市无限售条件股份 × 100 | ✓ |
| (分组) | — | — | — | 基础股票持股明细 | 分组占位 | ✗ |
| `HoldAShareSum` | `holdasharesum` | number(16,0) | Y | 持有 A 股数量(股) | 2024 notna≈98.5% | ✓ |
| `RestrainedAShare` | `restrainedsharea` (★列名不同, 实际本地为 `restrainedsharea`) | number(16,0) | Y | 其中:有限售 A 股数(股) | **注意: 主表官方字段是 `RestrainedAShare`, 本地列名为 `restrainedsharea` — 数据来自 STIB 段; 主表 SQL 未导出此字段** | ✓ |
| `UnstintedAShare` | `unstintedsharea` | number(16,0) | Y | 其中:无限售 A 股数(股) | 同上, 数据来自 STIB 段 | ✓ |
| `HoldBShareSum` | `holdbsharesum` | number(16,0) | Y | 持有 B 股数量(股) | 2024 notna≈0.3% | ✓ |
| `HoldHShareSum` | `holdhsharesum` | number(16,0) | Y | 持有 H 股数量(股) | 2024 notna≈9.4% | ✓ |
| `HoldOthterShareSum` | `holdothtersharesum` | number(16,0) | Y | 持有其他股数量(股) | (官方字段拼写 `Othter` 非 `Other`) | ✓ |
| (分组) | — | — | — | 普通股持股明细 | 分组占位 | ✗ |
| `HoldShareASum` | `holdshareasum` | number(16,0) | Y | 持有 A 类普通股数量(股) | 同股不同权; 2024 notna≈9.0% (主要来自 STIB) | ✓ |
| `RestrainedShareA` | `restrainedsharea` (★命名碰撞) | number(16,0) | Y | 其中:有限售 A 类普通股数量(股) | ★ 与 `RestrainedAShare` 在本地都映射到 `restrainedsharea` — 数据混合 | ✓ |
| `UnstintedShareA` | `unstintedsharea` (★命名碰撞) | number(16,0) | Y | 其中:无限售 A 类普通股数量(股) | ★ 与 `UnstintedAShare` 同上命名碰撞 | ✓ |
| `HoldShareBSum` | `holdsharebsum` | number(16,0) | Y | 持有 B 类普通股数量(股) | STIB 同股不同权扩展 | ✓ |
| `RestrainedShareB` | `restrainedshareb` | number(16,0) | Y | 其中:有限售 B 类普通股数量(股) | | ✓ |
| `UnstintedShareB` | `unstintedshareb` | number(16,0) | Y | 其中:无限售 B 类普通股数量(股) | | ✓ |
| `HoldShareCSum` | `holdsharecsum` | number(16,0) | Y | 持有 C 类普通股数量(股) | | ✓ |
| `HoldShareDSum` | `holdsharedsum` | number(16,0) | Y | 持有 D 类普通股数量(股) | | ✓ |
| `HoldOtherComShareSum` / `HoldOthterComShareSum` | `holdothtercomsharesum` | number(16,0) | Y | 持有其他类普通股数量(股) | 主表官方 `HoldOtherComShareSum`, STIB 官方 `HoldOthterComShareSum` (拼写不一致) | ✓ |
| `PrefShareWithVotRight` | `prefsharewithvotright` | number(16,0) | Y | 有投票权的优先股数量(股) | 2024 notna≈0%, 字段几乎全空 | ✓ |
| (分组) | — | — | — | 表决权情况 | 分组占位 | ✗ |
| `VotingRightsVol` | `votingrightsvol` | number(16,0) | Y | 表决权总数(股) | ★ 主表 value_rate=0% (近全空); STIB value_rate=1.34%, 本地 2024 notna≈0% | ✓ |
| `VotingRightsRatio` | `votingrightsratio` | number(10,6) | Y | 表决权比例 | 同上 | ✓ |
| `SpecialVotingRightsVol` | `specialvotingrightsvol` | number(16,0) | Y | 特别表决权(数量/股份数量) | ★ 主表官方"特别表决权数量(股)", STIB "特别表决权股份数量(股)" (中文名略有差异); 2024 notna≈0% | ✓ |
| (分组) | — | — | — | 质押冻结情况 | 分组占位 | ✗ |
| `PledgeInvolvedSum` | `pledgeinvolvedsum` | number(16,0) | Y | 股权质押涉及股数(股) | 2024 notna≈11.8% (有质押股东才有值) | ✓ |
| `FreezeInvolvedSum` | `freezeinvolvedsum` | number(16,0) | Y | 股权冻结涉及股数(股) | 2024 notna≈9.7% | ✓ |
| `PFStatement` | `pfstatement` | varchar2(200) | Y | 股权质押冻结情况说明 | ★ 主表 value_rate=0.27%, STIB value_rate=0%; 本地几乎全空 | ✓ |
| (分组) | — | — | — | 关联关系情况 | 分组占位 | ✗ |
| `ConnectionRelation` | `connectionrelation` | varchar2(50) | Y | 股东关联关系 | 逗号分隔的关联代码 (如 `"1001,1002,1004"`), 需参照聚源代码表解读; 2024 notna≈12.8% | ✓ |
| `ConnectionStatement` | `connectionstatement` | varchar2(2000) | Y | 与其他股东关联关系说明 | ★ 主表 value_rate=10.34%, STIB value_rate=11.52%; 文本描述 | ✓ |
| `ActInConcertStatement` | `actinconcertstatement` | varchar2(2000) | Y | 与其他股东同属一致行动人说明 | ★ 主表 value_rate=5.46%, STIB value_rate=8.89% | ✓ |
| `Notes` | — | varchar2(255) | Y | 备注 | ★ 仅主表有, value_rate=0.05% (几乎全空); 未导出 | ✗ |
| `XGRQ` / `UpdateTime` | — | date | N | 更新时间 | 主表 `XGRQ` / STIB `UpdateTime` (字段名不一致); 未导出 | ✗ |
| `InsertTime` | — | date | Y/N | 发布时间 | 未导出 | ✗ |
| `JSID` | — | number(19) | N | JSID | 内部序列; 未导出 | ✗ |
| `SecuCoBelongedCode` | — | number(10) | Y | 归属机构编码 | [注 14] **官方已标注"该字段已废弃, 以股东 ID 替换"**; 未导出 | ✗ |
| `SecuCoBelongedName` | — | varchar2(200) | Y | 归属机构名称 | 未导出 | ✗ |
| `SecuInnerCode` | — | number(10) | Y | 所属基金/股票内部编码 | [注 15] `SHAttribute=3` (证券品种) 时关联 `SecuMain.InnerCode`; 未导出 | ✗ |
| `SecuCode` | — | varchar2(10) | Y | 所属基金/股票代码 | 未导出 | ✗ |
| `SecuAbbr` | — | varchar2(20) | Y | 所属基金/股票简称 | 未导出 | ✗ |
| — | `secucode` | str (派生) | N | 证券代码 | 6 位数字 (来自 `SecuMain.SecuCode` JOIN) | ✓ |
| — | `exchange` | str (派生) | N | 交易所 | 由 `SecuMain.SecuMarket` 派生: `83→SH / 90→SZ` | ✓ |

## 备注汇总

| 编号 | 字段 | 内容 |
|---|---|---|
| 注 1 | `CompanyCode` | 公司代码 (CompanyCode): 与"证券主表 (SecuMain)"中的"公司代码 (CompanyCode)"关联, 得到上市公司的交易代码、简称等. STIB 表注 1 同义. |
| 注 2 | `InfoTypeCode` | 信息类别编码 (InfoTypeCode) 与 CT_SystemConst LB=1025 AND DM IN (1,2,4,5,6,7) 关联: **1-前十大股东 / 2-前十流通股东** / 4-十大有限售条件股东 / 5-发行前股东 / 6-前十大表决权数量股东 / 7-5% 以上股东持股变动. **本地仅导出 1 和 2**. |
| 注 3 | `SHNo` | 股东排名 (SHNo): `InfoTypeCode=1` 时表示前十大股东排名; `InfoTypeCode=2` 时表示流通股东排名. STIB 表对应字段为 `SHSN`. |
| 注 4 | `GDID` / `SHID` | 股东 ID (主表 GDID / STIB SHID): 当 `SHAttribute=2` (企业) 时, 与 `EP_CompanyMain.CompanyCode` 关联; `SHAttribute=3` (证券品种) 时, 与 `SecuMainAll.InnerCode` 关联. **本地未导出**, 需要标准股东名称时考虑后续接入. |
| 注 5 | `SHList` / `SHName` | 股东名称: 本字段为公告原始披露值; 如需标准名称, 可使用股东 ID 与企业码表/证券码表关联 (见注 4). |
| 注 6 | `SHAttribute` | 股东属性: 1-自然人 / 2-企业 / 3-证券品种 / 99-其他 (字典 LB=1783). |
| 注 7 | `SHKindCode` | 股东性质编码: 字典 LB=1026 AND DM NOT IN (13,16,40,50,60,61,67), 共 32 个取值 — 完整枚举见上表"备注"列. |
| 注 8 | `SHTypeCode` | 股东类别编码: 10-国有股东 / 20-外资股东 / 90-其他股东 (字典 LB=1368). **STIB 表无此字段**. |
| 注 9 | `HoldSum` | 持股数 (HoldSum): `InfoTypeCode=1` 时 = 总持股数; `InfoTypeCode=2` 时 = 无限售股数. |
| 注 10 | `HoldChangeType` | 持股变动类型: 主表 `1-不变 / 2-增加 / 3-减少 / 4-新进`; STIB 表注 6 取值定义一致 (`1-不变 / 2-增加 / 3-减少 / 4-新进`). |
| 注 11 | `PCTOfTotalShares` | 占总股本比例 (%): `InfoTypeCode=1`: 持股数 / 总股本 × 100; `InfoTypeCode=2`: 无限售股数 / 总股本 × 100. |
| 注 12 | `PCTOfFloatShares` | 占流通 A 股比例 (%) = 无限售流通 A 股 / 已上市无限售人民币普通股 × 100. STIB 字段名 `PCTOfAFloatShares`. |
| 注 13 | `PCTOfNRShares` | 占无限售股份比例 (%) = 无限售条件股数 / 已上市无限售条件股份 × 100. |
| 注 14 | `SecuCoBelongedCode` | 归属机构编码: 与 `LC_InstiArchive.CompanyCode` 关联; **官方已标注"该字段已废弃, 以股东 ID 替换"** — 本地未导出. |
| 注 15 | `SecuInnerCode` | 所属基金/股票内部编码: 与 `SecuMain.InnerCode` 关联, 得到所属基金/股票的交易代码、简称. 仅 `SHAttribute=3` (证券品种) 时有意义, 本地未导出. |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是股票 x 股东排名 x 报告期的 OOTV 前十大披露，不是完整股东名册。转 matrix 时必须保留 infotype/rank/shareholder 维度或先定义聚合口径。
