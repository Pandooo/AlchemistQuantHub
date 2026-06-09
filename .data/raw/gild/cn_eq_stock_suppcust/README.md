---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OOTV
  object1_col: secucode
  object2_col: serialnumber
  indicator_col: relationtype
  snapshot_date_col: enddate
  value_col: tradingvalue
  state_semantics: multi_object_disclosure_snapshot
  missing_semantics: absence_unknown_not_zero
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
    object1: secucode
    object2: serialnumber
    indicator: relationtype
    value: tradingvalue
    snapshot_date: enddate
---

# cn_eq_stock_suppcust — A 股供应商与客户

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股上市公司主要供应商与客户清单 (含交易金额、占比), 主要来自年报/半年报/招股说明书. 来源聚源 LC_SuppCustDetail, snapshot 全量覆盖.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_SuppCustDetail (table_id=2641, 公司供应商与客户) |
| 导出脚本 | gild_export.py (key=supp_cust, type=snapshot, since_col=t.UpdateTime) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股 (含科创板 688/689, 已自然包含), 不含北交所 |
| 时间 | enddate 2010-12-31 ~ 2025-12-31; infopubldate 2013-12-31 ~ 2026-05-11 |
| 频率 | 半年频 (年报 4-5 月 / 半年报 8-9 月集中披露) |

## 3. 数据组织形式

OOTV (Object1 x Object2 x Time x Value) — Object1=secucode (上市公司), Object2=(relationtype, serialnumber, relatedpartyname) 客户/供应商槽位, Time=enddate (报告期) + infopubldate (PIT 锚), Value=tradingvalue (交易金额) + ratio (占比). Snapshot 全量覆盖.

## 4. 目录结构

    cn_eq_stock_suppcust/
    ├── all.parquet         # 全量快照 (643,405 行, 10 列)
    ├── incr.parquet        # 增量 (54,158 行)
    └── README.md

## 5. 主键与唯一性

业务主键: `(secucode, enddate, relationtype, serialnumber)` (单期唯一); PIT 唯一键需加 infopubldate.

存在 84 行同报告期多版本披露重复 (更正稿). 消费时按 infopubldate 降序 keep='last' 去重.

## 6. 注意事项

1. relationtype 编码: 4=客户, 6=供应商 (非 1/2)
2. serialnumber: 1-5 前 5 大明细, 6-76 超额披露 (IPO 招股书), 990=关联方合计, 999=前 5 大合计 (部分公司为前 10 大合计)
3. ratio 异常值范围 [-50.93, 170.71]%, 消费侧需 winsorize 或卡 [0, 100]
4. SN=990 金额常 NaN (24,426 行), 仅 ratio 有效
5. X 前缀代码 76,620 行 (~11.9%), 是招股书阶段临时代码, 做股票因子需过滤
6. 同一报告期多版本披露 (84 行), PIT 因子必须保留 infopubldate 维度
7. 官方 19 列, 本地导出 10 列 + 派生 exchange; 未导出 InfoSourceCode / RelatedPartyCode / TargetName 等
8. 披露集中度高, 半年频实际只在 4-5 月 / 8-9 月集中

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 (all.parquet) | 643,405 |
| 行数 (incr.parquet) | 54,158 |
| 列数 | 10 (+ 派生 exchange) |
| 披露滞后中位数 | 116 天 (enddate -> infopubldate) |
| X 前缀代码 | 76,620 行 (~11.9%) |

## 字段定义

官方共 **19 列**, 本地导出 **10 列** (跳过 `ID / CompanyCode / InfoSource / InfoSourceCode / RelatedPartyCode / RelatedPartyAttribute / TargetName / TargetCode / InsertTime / UpdateTime / JSID`), 额外新增派生列 `exchange` (由 `SecuMain.SecuMarket` 派生)。

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | — | number(19) | N | ID | 主键 (内部 ID) | ✗ |
| `InfoPublDate` | `infopubldate` | date | Y | 信息发布日期 | PIT 时间锚 (披露日); value_rate 100% | ✓ |
| `CompanyCode` | — (JOIN) | number(10) | N | 公司代码 | [注 1] 关联 `SecuMain.CompanyCode` 取证券代码; 本地已 JOIN 后落 `secucode` | ✗ |
| `InfoSource` | — | varchar2(100) | Y | 信息来源 | 文本描述; 用 `InfoSourceCode` 替代 | ✗ |
| `InfoSourceCode` | — | number(10) | Y | 信息来源编码 | [注 2] 110101=年报 / 110102=半年报 / 130106=招股说明书 等 (LB=2181 字典) | ✗ |
| `EndDate` | `enddate` | date | N | 截止日期 | 报告期截止日 (一般 6/30 或 12/31; 招股书可含历史年份 12/31) | ✓ |
| `RelationType` | `relationtype` | number(10) | N | 关系类型 | [注 3] `4=客户 / 6=供应商` (LB=1590 字典). **不是 1/2** | ✓ |
| `SerialNumber` | `serialnumber` | number(10) | N | 序号 | [注 4] `1..5` 前 5 大明细 / `6..76` 超额披露 / `990` 前 5 大关联方合计 / `999` 前 5 大合计 | ✓ |
| `RelatedPartyName` | `relatedpartyname` | varchar2(600) | Y | 供应商/客户名称 | `第一名/第二名/...` 占位匿名披露 + 真实公司名; SN=999 时为 `前5大客户/前10大客户/前5大供应商` 等汇总标签 | ✓ |
| `RelatedPartyCode` | — | number(10) | Y | 供应商/客户代码 | [注 5] 关联 `LC_InstiArchive.CompanyCode` 取关联方机构资料; value_rate 仅 23.09% (大部分供应商/客户未入聚源机构主表) | ✗ |
| `RelatedPartyAttribute` | — | number(10) | Y | 供应商/客户属性 | [注 6] `1=自然人 / 2=企业 / 3=证券品种 / 99=其他` (LB=1783 字典) | ✗ |
| `TargetName` | — | varchar2(100) | Y | 交易标的名称 | value_rate 15.36% (多数公司不分标的细分) | ✗ |
| `TargetCode` | — | number(10) | Y | 交易标的代码 | value_rate 7.21% | ✗ |
| `TradingValue` | `tradingvalue` | number(19,4) | Y | 交易金额(元) | value_rate 97.07%; 本地仍存在 24,426 行 NaN (主要为 SN=990 关联方合计未单列金额时) | ✓ |
| `Ratio` | `ratio` | number(9,6) | Y | 占比(%) | value_rate 99.23%; **本地实际范围 [-50.93, 170.71], 含异常值** (源端披露错误或货币单位不一致, 消费侧需 winsorize / 卡 [0, 100]) | ✓ |
| `Remark` | `remark` | varchar2(1000) | Y | 备注 | 文本; 本地非空率 11.6% (74,614 / 643,405) | ✓ |
| `InsertTime` | — | date | N | 发布时间 | 源端插入时间 | ✗ |
| `UpdateTime` | — | date | N | 修改时间 | 源端行更新时间; 在 `gild_export.py` 内作为 `since_col` 增量锚, 本地不落 | ✗ |
| `JSID` | — | number(19) | N | JSID | 内部序列 | ✗ |
| — | `secucode` | str (派生) | N | 证券代码 | 由 `SecuMain.SecuCode` 派生; 含 X 前缀临时代码 (招股书阶段公司) | ✓ |
| — | `exchange` | str (派生) | N | 交易所 | 由 `SecuMain.SecuMarket` 派生: `83→SH / 90→SZ` | ✓ |

## 备注汇总

| 编号 | 字段 | 内容 |
|---|---|---|
| 注 1 | `CompanyCode` | 公司代码 (CompanyCode): 与"证券主表 (SecuMain)"中的"公司代码 (CompanyCode)"关联, 得到 A 股上市公司的交易代码、简称等。 |
| 注 2 | `InfoSourceCode` | 信息来源编码 (InfoSourceCode): 与 (CT_SystemConst) 表中的 DM 字段关联, 令 `LB = 2181 AND DM IN (110101, 110102, 120102, 120103, 120106, 120205, 130102, 130103, 130104, 130106, 130107, 130111)`, 得到信息来源编码的具体描述: 110101-定期报告:年度报告, 110102-定期报告:半年度报告, 120102-临时公告:年度报告(更正后), 120103-临时公告:半年度报告(更正后), 120106-临时公告:公开转让说明书(更正后), 120205-临时公告:其他, 130102-发行上市书:招股说明书(申报稿), 130103-发行上市书:招股意向书, 130104-发行上市书:上市公告书, 130106-发行上市书:招股说明书, 130107-发行上市书:公开转让说明书, 130111-发行上市书:其他。 |
| 注 3 | `RelationType` | 关系类型 (RelationType): 与 (CT_SystemConst) 表中的 DM 字段关联, 令 `LB = 1590 AND DM IN (4, 6)`, 得到关系类型的具体描述: 4-客户, 6-供应商。 |
| 注 4 | `SerialNumber` | 序号 (SerialNumber): 999 表示前 5 大客户、前 5 大供应商的合计值; 990 表示前 5 大客户、前 5 大供应商关联方合计值。 |
| 注 5 | `RelatedPartyCode` | 供应商/客户代码 (RelatedPartyCode): 与"机构基本资料 (LC_InstiArchive)"中的"企业编号 (CompanyCode)"关联, 得到所属公司的基础信息。 |
| 注 6 | `RelatedPartyAttribute` | 供应商/客户属性 (RelatedPartyAttribute): 与 (CT_SystemConst) 表中的 DM 字段关联, 令 `LB = 1783`, 得到供应商/客户属性的具体描述: 1-自然人, 2-企业, 3-证券品种, 99-其他。 |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是公司 x 客户/供应商槽位 x 报告期的 OOTV 披露。转 matrix 时必须保留 relationtype/serialnumber/party 维度或先定义聚合口径；匿名 TopN 标签不能当稳定对象。
