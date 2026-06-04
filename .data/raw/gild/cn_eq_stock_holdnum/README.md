---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
---

# cn_eq_stock_holdnum — A 股股东户数

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股上市公司各报告期截止日的股东户数、户均持股数、户均持股比例及衍生增长率指标 (总体/A 股/无限售 A 股三组口径)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_SHNumber (table_id=308) + LC_STIBSHNumber (table_id=2488, 科创板补丁) |
| 导出脚本 | gild_export.py (key=holder_num) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (SH/SZ, 含科创板 688/689, 不含北交所) |
| 时间 | 1992 ~ 至今 (增量基于 InfoPublDate) |
| 频率 | 季频 (EndDate 以季末为主, 含少量非季末临时公告) |

## 3. 数据组织形式

OTV (Object x EndDate x Value) — 每股票每报告期截止日 1 行, 27 个度量字段分 3 组口径 (总体/A 股/无限售 A 股)。PIT 锚点: `infopubldate`。

## 4. 主键与唯一性

业务主键: `(secucode, enddate)` — 已验证 0 重复。

## 5. 注意事项

1. B/H/CDR 字段未导出 — 主表含 31 列, 本地仅取总体 + A 股 + 无限售 A 股口径
2. 科创板通过 LC_STIBSHNumber 纵向合并补齐, STIB 行扩展字段非空率 ~85% (主表已覆盖大部分科创板数据)
3. `numapproximark=1` 表示户数为估算值, 默认 NaN 即精确值, 占比约 1.4%
4. PIT 必须用 `infopubldate` 切片, 不能用 `enddate` (披露滞后数日到一个季度)
5. `incr.parquet` 与年文件存在 (secucode, enddate) 重叠, 消费侧需去重并以 incr 为准

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~475,250 (35 个年文件合计) |
| 列数 | 29 |

## 字段定义

主表官方 71 列, STIB 官方 63 列; 本地导出 27 字段 (主表 SELECT 列表) + 派生 `secucode` / `exchange` = **29 列**。两路 SQL 列对齐到主表 schema, STIB 子表跳过的 18 列在 STIB 行落 NaN (实际由于科创板公司 SecuMarket=83 也在主表覆盖范围, STIB 行扩展字段非空率 ~85%, 见已知限制).

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | — | number(19) | N | ID | 主键 (内部 ID) | ✗ |
| `CompanyCode` | — (JOIN) | number(10) | N | 公司代码 | [注 1] 关联 `SecuMain.CompanyCode` 取上市公司交易代码 / 简称 | ✗ |
| `InfoPublDate` | `infopubldate` | date | Y | 信息发布时间 | **PIT 锚点**, 见 `macro_cycle_rf_stock` SPEC §5.2; STIB 表中文名为 "信息发布日期" | ✓ |
| `InfoSource` | — | varchar2(50) | Y | 信息来源 | 招股说明书 / 上市公告书 / 定报 / 临时公告 / 深交所互动易 / 上证 e 互动等 | ✗ |
| `EndDate` | `enddate` | date | N | 截止日期 | 报告期截止日 (季末为主) | ✓ |
| `NumApproxiMark` | `numapproximark` | float (官方 number(10)) | Y | 户数约数标识 | [注 2] 与 `CT_SystemConst` 关联 (LB=999 AND DM=1), 1=户数为估值; NaN=精确; 主表 value_rate≈1.39%, STIB 仅 0.06% | ✓ |
| — (分组标题) | — | — | — | 总体情况 | 官方分组标题行 (order=7) | ✗ |
| `SHNum` | `shnum` | float (官方 number(10)) | Y | 股东总户数(户) | 全市场口径; 主表 value_rate=99.58% | ✓ |
| `AverageHoldSum` | `averageholdsum` | float (官方 number(18,2)) | Y | 户均持股数(股/户) | [注 3] = 总股本 / 股东总户数; value_rate=99.53% | ✓ |
| `HoldProportionPAccount` | `holdproportionpaccount` | float | Y | 户均持股比例(%) | 全市场口径; value_rate=99.58% | ✓ |
| `ProportionChange` | `proportionchange` | float | Y | 相对上一期报告期户均持股比例变化(%) | = 本报告期 - 上一报告期 (差值, 非比率); value_rate=98.05% | ✓ |
| `AvgHoldSumGRQuarter` | `avgholdsumgrquarter` | float (官方 number(18,4)) | Y | 户均持股数季度增长率(%) | = (本季 / 上季 - 1)×100%; value_rate=71.89% | ✓ |
| `ProportionGRQuarter` | `proportiongrquarter` | float | Y | 户均持股比例季度增长率(%) | = (本季 / 上季 - 1)×100%; value_rate=71.89% | ✓ |
| `AvgHoldSumGRHalfAYear` | `avgholdsumgrhalfayear` | float (官方 number(18,4)) | Y | 户均持股数半年增长率(%) | = (本期 / 前推两季 - 1)×100%; value_rate=71.65% | ✓ |
| `ProportionGRHalfAYear` | `proportiongrhalfayear` | float | Y | 户均持股比例半年增长率(%) | value_rate=71.66% | ✓ |
| — (分组标题) | — | — | — | A 股情况 | 官方分组标题行 (order=16) | ✗ |
| `ASHNum` | `ashnum` | float (官方 number(10)) | Y | A 股股东户数(户) | A 股口径; value_rate=97.30% | ✓ |
| `AAverageHoldSum` | `aaverageholdsum` | float (官方 number(18,2)) | Y | A 股股东户均持股数(股/户) | [注 4] = A 股股本 / A 股股东户数; value_rate=92.55% | ✓ |
| `AHoldProportionPAccount` | `aholdproportionpaccount` | float | Y | A 股户均持股比例(%) | A 股专属; 因子 `holder_avgpctchange` (SPEC v1.2) 直接读此列 | ✓ |
| `AProportionChange` | `aproportionchange` | float | Y | A 股相对上一期报告期户均持股比例变化(%) | A 股专属变化值 | ✓ |
| `AAvgHoldSumGRQuarter` | `aavgholdsumgrquarter` | float (官方 number(18,4)) | Y | A 股户均持股数季度增长率(%) | A 股专属季度增长 | ✓ |
| `AProportionGRQuarter` | `aproportiongrquarter` | float | Y | A 股户均持股比例季度增长率(%) | A 股专属季度增长 | ✓ |
| `AAvgHoldSumGRHalfAYear` | `aavgholdsumgrhalfayear` | float (官方 number(18,4)) | Y | A 股户均持股数半年增长率(%) | A 股专属半年增长 | ✓ |
| `AProportionGRHalfAYear` | `aproportiongrhalfayear` | float | Y | A 股户均持股比例半年增长率(%) | A 股专属半年增长 | ✓ |
| `StaffSHNum` | `staffshnum` | object (官方 number(10), 含 None) | Y | 职工股户数(户) | 旧数据为主, 新股通常为 NaN; value_rate ≈ 0.23%; STIB 表 0.0% | ✓ |
| — (分组标题) | — | — | — | 无限售流通 A 股情况 | 官方分组标题行 (order=26) | ✗ |
| `AFAverageHoldSum` | `afaverageholdsum` | float (官方 number(10)) | Y | 无限售 A 股股东户均持股数(股/户) | [注 5] = 无限售 A 股 / A 股股东户数; value_rate=92.47% | ✓ |
| `AFHoldProportionPAccount` | `afholdproportionpaccount` | float | Y | 无限售 A 股户均持股比例(%) | 流通 A 股专属 | ✓ |
| `AFProportionChange` | `afproportionchange` | float | Y | 无限售 A 股相对上一期报告期户均持股比例变化(%) | 流通 A 股变化值 | ✓ |
| `AFAvgHoldSumGRQuarter` | `afavgholdsumgrquarter` | float (官方 number(18,4)) | Y | 无限售 A 股户均持股数季度增长率(%) | 流通 A 股季度增长 | ✓ |
| `AFProportionGRQuarter` | `afproportiongrquarter` | float | Y | 无限售 A 股户均持股比例季度增长率(%) | 流通 A 股季度增长 | ✓ |
| `AFAvgHoldSumGRHalfAYear` | `afavgholdsumgrhalfayear` | float (官方 number(18,4)) | Y | 无限售 A 股户均持股数半年增长率(%) | 流通 A 股半年增长 | ✓ |
| `AFProportionGRHalfAYear` | `afproportiongrhalfayear` | float | Y | 无限售 A 股户均持股比例半年增长率(%) | 流通 A 股半年增长 | ✓ |
| — (分组标题) | — | — | — | B 股情况 | 官方分组标题行 (order=34); 8 列 B 股字段全部跳过 | ✗ |
| `BSHNum` | — | number(10) | Y | B 股股东户数(户) | value_rate=1.33%, A 股研究场景不需要 | ✗ |
| `BAverageHoldSum` | — | number(18,2) | Y | B 股股东户均持股数(股/户) | [注 6] = B 股股本 / B 股股东户数 | ✗ |
| `BHoldProportionPAccount` | — | float | Y | B 股户均持股比例(%) | — | ✗ |
| `BProportionChange` | — | float | Y | B 股相对上一期报告期户均持股比例变化(%) | — | ✗ |
| `BAvgHoldSumGRQuarter` | — | number(18,4) | Y | B 股户均持股数季度增长率(%) | — | ✗ |
| `BProportionGRQuarter` | — | float | Y | B 股户均持股比例季度增长率(%) | — | ✗ |
| `BAvgHoldSumGRHalfAYear` | — | number(18,4) | Y | B 股户均持股数半年增长率(%) | — | ✗ |
| `BProportionGRHalfAYear` | — | float | Y | B 股户均持股比例半年增长率(%) | — | ✗ |
| — (分组标题) | — | — | — | H 股情况 | 官方分组标题行 (order=43); 8 列 H 股字段全部跳过 | ✗ |
| `HSHNum` | — | number(10) | Y | H 股股东户数(户) | value_rate=1.12%, A 股研究场景不需要 | ✗ |
| `HAverageHoldSum` | — | number(18,2) | Y | H 股股东户均持股数(股/户) | [注 7] = H 股股本 / H 股股东户数 | ✗ |
| `HHoldProportionPAccount` | — | float | Y | H 股户均持股比例(%) | — | ✗ |
| `HProportionChange` | — | float | Y | H 股相对上一期报告期户均持股比例变化(%) | — | ✗ |
| `HAvgHoldSumGRQuarter` | — | number(18,4) | Y | H 股户均持股数季度增长率(%) | — | ✗ |
| `HProportionGRQuarter` | — | float | Y | H 股户均持股比例季度增长率(%) | — | ✗ |
| `HAvgHoldSumGRHalfAYear` | — | number(18,4) | Y | H 股户均持股数半年增长率(%) | — | ✗ |
| `HProportionGRHalfAYear` | — | float | Y | H 股户均持股比例半年增长率(%) | — | ✗ |
| — (分组标题) | — | — | — | CDR 情况 | 官方分组标题行 (order=52); 8 列 CDR 字段全部跳过 | ✗ |
| `CDRSHNum` | — | number(10) | Y | CDR 股东户数(户) | value_rate≈0% (主表), STIB 0.16% | ✗ |
| `CDRAverageHoldSum` | — | number(18,2) | Y | CDR 股东户均持股数(份/户) | [注 8] = CDR 份数 / CDR 股东总户数 | ✗ |
| `CDRHoldPropPAccount` | — | number(19,8) | Y | CDR 户均持股比例(%) | — | ✗ |
| `CDRProportionChange` | — | number(19,8) | Y | CDR 相对上一期报告期户均持股比例变化(%) | — | ✗ |
| `CDRAvgHoldSumGRQtr` | — | number(18,4) | Y | CDR 户均持股数季度增长率(%) | — | ✗ |
| `CDRPropGRQuarter` | — | number(19,8) | Y | CDR 户均持股比例季度增长率(%) | — | ✗ |
| `CDRAvgHoldSumGRHalfAY` | — | number(18,4) | Y | CDR 户均持股数半年增长率(%) | — | ✗ |
| `CDRPropGRHalfAYear` | — | number(19,8) | Y | CDR 股户均持股比例半年增长率(%) | — | ✗ |
| — (分组标题) | — | — | — | 无限售 CDR 情况 | 官方分组标题行 (order=61); 7 列无限售 CDR 字段全部跳过 | ✗ |
| `CDRFAverageHoldSum` | — | number(10) | Y | 无限售 CDR 股东户均持股数(份/户) | [注 9] = 无限售 CDR 份数 / CDR 股东总户数 | ✗ |
| `CDRFHoldPropPAccount` | — | number(19,8) | Y | 无限售 CDR 户均持股比例(%) | — | ✗ |
| `CDRFProportionChange` | — | number(19,8) | Y | 无限售 CDR 相对上一期报告期户均持股比例变化(%) | — | ✗ |
| `CDRFAvgHoldSumGRQtr` | — | number(18,4) | Y | 无限售 CDR 户均持股数季度增长率(%) | — | ✗ |
| `CDRFPropGRQuarter` | — | number(19,8) | Y | 无限售 CDR 户均持股比例季度增长率(%) | — | ✗ |
| `CDRFAvgHoldSumGRHalfAY` | — | number(18,4) | Y | 无限售 CDR 户均持股数半年增长率(%) | — | ✗ |
| `CDRFPropGRHalfAYear` | — | number(19,8) | Y | 无限售 CDR 户均持股比例半年增长率(%) | — | ✗ |
| `XGRQ` | — | date | N | 更新时间 | 源端行更新时间 | ✗ |
| `JSID` | — | number(19) | N | JSID | 内部序列 | ✗ |
| `AFHoldPropTA` | — | number(10) | Y | 无限售 A 股 / 股东总户数(股/户) | 主表独有派生; value_rate=70.55%; 本地未导出, 可由 `afaverageholdsum` × `ashnum / shnum` 派生 | ✗ |
| — | `secucode` | str (派生, JOIN) | N | 证券代码 | 由 `SecuMain.SecuCode` 派生; 6 位数字 | ✓ |
| — | `exchange` | str (派生) | N | 交易所 | 由 `SecuMain.SecuMarket` 派生: `83→SH / 90→SZ` | ✓ |

### 科创板补丁表 `LC_STIBSHNumber` 字段差异

STIB 表官方 63 列, 本地 `_sql_stib_holder_num` SELECT 9 列: `secucode/exchange/enddate/infopubldate/shnum/averageholdsum/ashnum/aaverageholdsum/staffshnum`。STIB 表相对主表的差异:

| 差异 | 主表 LC_SHNumber | STIB 表 LC_STIBSHNumber |
|---|---|---|
| 数据起始 | 1991-01-01 | 2016-12-31 |
| 更新频率 | 不定时更新 | 日更新 |
| `numapproximark` 位置 | order=6 (基础块, value_rate 1.39%) | order=7 (在 `SHNum` 之后, value_rate 0.06%) |
| A 股户均持股比例列名 | `AHoldProportionPAccount` | `AHoldPropPAccount` (缩写) |
| 无限售 A 股户均持股比例列名 | `AFHoldProportionPAccount` | `AFHoldPropPAccount` (缩写) |
| 无限售 A 股户均持股数半年增长率列名 | `AFAvgHoldSumGRHalfAYear` | `AFAvgHoldSumGRHalfYear` (少一个 A) |
| 无限售 A 股户均持股比例半年增长率列名 | `AFProportionGRHalfAYear` | `AFPropGRHalfAYear` (缩写) |
| H 股户均持股比例 / 变化 / 增长率列名 | `HHoldProportionPAccount` 等全称 | `HHoldPropPAccount` 等缩写 |
| B 股分组 | 存在 (order=34, 8 列) | **不存在** (科创板无 B 股) |
| InsertTime / UpdateTime | 用 `XGRQ` (更新时间) | 用 `InsertTime` (发布时间) + `UpdateTime` (修改时间) 两列 |
| `AFHoldPropTA` (无限售 A 股 / 股东总户数) | 存在 (value_rate 70.55%) | 存在 (value_rate 35.69%) |

由于两路 SQL 都按主表列名 SELECT, `gild_starboard_merge.py` 纵向 concat 时 STIB 行只保留 9 个字段, 其余 18 列默认 NaN。但实测 2024 年 STIB 行扩展字段非空率 ~85% — 是因为科创板公司在主表 LC_SHNumber 里也被覆盖 (`SecuMarket=83` 已纳入), STIB 补丁只补主表缺漏的科创板行 (主表已经合并科创板数据, STIB 仅作冗余兜底)。

## 备注汇总

| 编号 | 字段 | 内容 |
|---|---|---|
| 注 1 | `CompanyCode` | 公司代码 (CompanyCode): 与 "证券主表 (SecuMain)" 中的 "公司代码 (CompanyCode)" 关联, 得到上市公司的交易代码、简称等. STIB 表注 1 额外要求 `ListedSector=7` (科创板). |
| 注 2 | `NumApproxiMark` | 户数约数标识 (NumApproxiMark) 与 (CT_SystemConst) 表中的 DM 字段关联, 令 LB=999 AND DM IN (1), 得到户数约数标识的具体描述: 1-是 (即户数为估值, 非精确). |
| 注 3 | `AverageHoldSum` | 户均持股数 (AverageHoldSum) = 总股本 / 股东总户数. |
| 注 4 | `AAverageHoldSum` | A 股股东户均持股数 (AAverageHoldSum) = A 股股本 / A 股股东户数. |
| 注 5 | `AFAverageHoldSum` | 无限售 A 股股东户均持股数 (AFAverageHoldSum) = 无限售 A 股 / A 股股东户数. |
| 注 6 | `BAverageHoldSum` | B 股股东户均持股数 (BAverageHoldSum) = B 股股本 / B 股股东户数. (本地未导出) |
| 注 7 | `HAverageHoldSum` | H 股股东户均持股数 (HAverageHoldSum) = H 股股本 / H 股股东户数. (本地未导出) |
| 注 8 | `CDRAverageHoldSum` | CDR 股东户均持股数 (份/户) (CDRAverageHoldSum) = CDR 份数 / CDR 股东总户数. (本地未导出) |
| 注 9 | `CDRFAverageHoldSum` | 无限售 CDR 股东户均持股数 (份/户) (CDRFAverageHoldSum) = 无限售 CDR 份数 / CDR 股东总户数. (本地未导出) |

> 注 6–9 的字段虽未导出, 但保留备注定义, 便于日后扩展 SQL 时直接对照官方公式.
