---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: exdividate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: exdividate
    symbol: secucode
---

# cn_eq_stock_dividinfo — A 股分红送转拆股事件

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股上市公司分红送转拆股事件明细 — 含派现、送股、转增、面值拆分四类事件, 一行一次方案 (含预案/决案/实施/否决/放弃等阶段). 来源聚源 LC_Dividend (主表) + LC_STIBDividend (科创板), 纵向合并.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_Dividend (table_id=324) + LC_STIBDividend (科创板, 2019 起) |
| 导出脚本 | gild_export.py (key=dividend) + gild_starboard_backfill.py (STIB 补拉) + gild_starboard_merge.py (合并) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股 (含科创板 SH-688/689), SecuCategory=1 |
| 时间 | 1990-12-31 至今, 科创板段 2019-08-16 起 |
| 频率 | 事件型 (snapshot 全量覆盖, 非 append-only) |

## 3. 数据组织形式

OTV (Object x 除权日 x Value) — 事件流. Object=secucode, Time=enddate (会计期截止日), 实际事件触发日为 exdividate (除权除息日). Snapshot 类型, 历史方案可能因更正公告被回填修改.

## 4. 目录结构

    cn_eq_stock_dividinfo/
    ├── all.parquet         # 全量快照 (156,054 行 x 50 列)
    ├── incr.parquet        # 增量缓存
    └── README.md

## 5. 主键与唯一性

业务主键: `(secucode, enddate, eventprocedure)`

存在 552 个主键组重复 (max 4 行/key), 通常是 STIB 方案变更或修正方案共存所致. 唯一索引需加入 STIB 的 schemeno 或 latestinfopubldate.

## 6. 注意事项

1. 主表/STIB 列名差异保留独立列: tranaddshareraio (主表, 拼写错误沿用) vs tranaddratio (STIB); totalcashdivicomrmb vs totalcashdivi; bonussharearrivaldate vs bonusarrivaldate
2. IfDividend 枚举主表/STIB 不一致: 主表 0=否/1=是, STIB 2=否/1=是; 主表有 26=面值拆分, STIB 无
3. PIT 使用必须用对应进程的公告日 (advancedate / smdecipubldate / dividendimplementdate / infopubldate), 不能用 enddate 截断
4. 快照式更新, 非 append-only; PIT 需用 latestinfopubldate (主表) 或 infopubldate (STIB) 截断
5. 未导出 B 股相关字段和 9 个废弃字段
6. changetype 本地全空; finaltradingday / bonusarrivaldate (STIB) 本地全空
7. 科创板段 11,081 行, SH-688/689

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 156,054 |
| 列数 | 50 |
| 文件大小 | ~3.5 MB |
| 交易所分布 | SH 73,108 行 / SZ 82,946 行 |
| 科创板行数 | 11,081 (SH-688/689) |
| eventprocedure=3131 (实施) | 53,620 |
| ifdividend=1 (主表是) | 61,702 |

## 5. 字段映射 (全量, 完整对齐聚源数据字典)

### 5.1 LC_Dividend (主表, 75 字段 / 含 7 个章节标题)

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | N | ID | 内部主键 | ❌ |
| InnerCode | — | number(10) | N | 证券内部编码 | [注1] 与 SecuMain.InnerCode 关联 | ❌ (用于 JOIN, 不保留) |
| ProposalSN | — | number(10) | Y | 议案编号 | — | ❌ |
| EndDate | enddate | date | N | 截止日期 | 分红方案对应的会计期 (年报/中报截止日) | ✅ |
| **— (章节)** | — | — | — | **日期进程** | section header | — |
| EventProcedure | eventprocedure | number(10) | Y | 事件进程 | [注2] CT_SystemConst LB=1059: 1000-意向, 1001-预案, 1004-决案, 3120-董事会否决, 3125-股东大会否决, 3131-方案实施, 3305-放弃 | ✅ |
| EventProcedureDesc | — | varchar2(50) | Y | 事件进程描述 | EventProcedure 文字描述, 冗余 | ❌ |
| IfDividend | ifdividend | number(10) | Y | 是否分红 | [注3] 0-否, 1-是, 2-否(STIB), 8-对价, 24-重整计划, 25-特殊分红, 26-面值拆分, 99-其他分红 (主表无 2, STIB 无 26) | ✅ |
| SchemeType | schemetype | number(10) | Y | 方案类型 | [注4] CT_SystemConst LB=1739: 10-公司提出方案, 20-股东提出方案, 99-其它 | ✅ |
| LatestInfoPublDate | latestinfopubldate | date | Y | 最新信息发布日期 | 该行最近一次更新的公告日 | ✅ |
| DiviIntentPublDate | diviintentpubldate | date | Y | 分红意向公布日 | 仅 1.43% 行有值, 大部分公司无意向阶段 | ✅ |
| AdvanceDate | advancedate | date | Y | 预案公布日 | 99.93% 覆盖 | ✅ |
| SMDeciPublDate | smdecipubldate | date | Y | 决案公布日 (股东大会决议公告日) | 52.28% 覆盖 | ✅ |
| DividendImplementDate | dividendimplementdate | date | Y | 分红实施公告日 | 36.36% 覆盖 (仅实施阶段有) | ✅ |
| **— (章节)** | — | — | — | **计算权益分派用分红方案** | section header | — |
| BonusShareRatio | bonusshareratio | number(18,8) | Y | 送股比例 (10 送 X 股) | 实施时的送股比例 | ✅ |
| TranAddShareRaio | tranaddshareraio | number(18,8) | Y | 转增股比例 (10 转增 X 股) | **聚源原始拼写少一个 t** — 保留官方写法不纠正 | ✅ |
| PriceUnit | — | number(10) | Y | 派现外币单位 | [注5] CT_SystemConst LB=1068: 1000-美元, 1100-港元; A 股 NULL (B 股专用) | ❌ |
| CashDiviRMB | cashdivirmb | number(18,8) | Y | 派现 (含税 10 派 X 元, 人民币) | 含税派现 | ✅ |
| ActualCashDiviRMB | actualcashdivirmb | number(18,8) | Y | 实派 (税后 10 派 X 元, 人民币) | 税后到手派现 | ✅ |
| CashDiviFC | — | number(18,8) | Y | 派现 (含税 10 派 X 外币) | B 股专用 | ❌ |
| ActualCashDiviFC | — | number(18,8) | Y | 实派 (税后 10 派 X 外币) | B 股专用 | ❌ |
| RightRegDate | rightregdate | date | Y | 股权登记日 | 享受分红的股东登记截止日 | ✅ |
| ExDiviDate | exdividate | date | Y | 除权除息日 | **除权口径关键日** | ✅ |
| ExDiviRefPrice | exdivirefprice | number(19,8) | Y | 除权除息参考价 (元) | 除权后理论开盘参考价 | ✅ |
| BonusShareArrivalDate | bonussharearrivaldate | date | Y | 送转股到账日 | 送转股到账日 | ✅ |
| BonusShareListDate | bonussharelistdate | date | Y | 送转股上市日 | 送转股可流通日 | ✅ |
| ToAccountDate | toaccountdate | date | Y | 股息到帐日期 / 红利发放日 | 现金到帐日 | ✅ |
| FinalTradingDay | finaltradingday | date | Y | 最后交易日 | 注: 本地 dtype=object, 历史全空 — 字段保留待将来填充 | ✅ |
| **— (章节)** | — | — | — | **送转派实施数据** | section header | — |
| DiviBase | divibase | number(16,0) | Y | 分红股本基数 (股) | 实施时分红用股本基数 | ✅ |
| DividendBaseDate | dividendbasedate | date | Y | 分红派息股本基准日 | 股本基数的截止日 | ✅ |
| SharesAfterDivi | sharesafterdivi | number(16,0) | Y | 送转后总股本 (股) | 分红后总股本 | ✅ |
| DiviObject | diviobject | number(10) | Y | 分红对象 | [注6] CT_SystemConst LB=1197 IN(1,2,3): 1-全体股东, 2-发行前股东, 3-部分股东 | ✅ |
| DiviObjectNew | diviobjectnew | number(10) | Y | 分红对象 (新) | [注7] LB=1197 IN(1,6,7,8,9,11,12,13,14,15): 1-全体股东, 6-有限售股东, 7-无限售股东, 8-社会公众股东, 9-其他类型股东, 11-全体股东 (扣除特定对象), 12-部分股东 (含流通股股东), 13-部分股东 (特定分红对象), 14-重整投资人, 15-重整投资人及部分股东 | ✅ |
| TotalCashDiviComRMB | totalcashdivicomrmb | number(19,4) | Y | 公司合计派现金额 (人民币元) | 公司层面合计派现 | ✅ |
| TotalCashDiviComFC | — | number(19,4) | Y | 公司合计派现金额 (外币元) | B 股专用 | ❌ |
| CashDiviAShare | cashdiviashare | number(19,4) | Y | 其中: A 股派现金额 (元) | A 股部分派现 | ✅ |
| CashDiviBShareRMB | — | number(19,4) | Y | B 股派现金额 (人民币元) | B 股 | ❌ |
| CashDiviBShareFC | — | number(19,4) | Y | B 股派现金额 (外币元) | B 股 | ❌ |
| **— (章节)** | — | — | — | **计算除权价用分红方案** | section header (按除权调整口径的数值) | — |
| BonusSHRatioAdjusted | bonusshratioadjusted | number(18,8) | Y | 送股比例 (10 送 X) (计算除权价用) | 算除权价用的口径 | ✅ |
| TranAddRatioAdjusted | tranaddratioadjusted | number(18,8) | Y | 转增比例 (10 转增 X) (计算除权价用) | 算除权价用的口径 | ✅ |
| CashDiviRMBAdjusted | cashdivirmbadjusted | number(18,8) | Y | 派现 (含税 10 派 X 元) (计算除权价用) | 算除权价用的口径 | ✅ |
| **— (章节)** | — | — | — | **方案变更 / 备注** | section header | — |
| IFSchemeChange | ifschemechange | number(10) | Y | 方案是否变更 | [注8] 1-是, 0-否 | ✅ |
| ChangeStatement | — | varchar2(255) | Y | 方案变更说明 | 变更详情文本 | ❌ (未导出, 仅 STIB 用 SchemeModification 列) |
| ChangeType | changetype | number(10) | Y | 方案变更类型 | [注9] CT_SystemConst LB=1013: 1-总量变更, 2-总量不变, 3-基数变更, 4-基数不变, 5-其他 (本地全为空) | ✅ |
| Notes | notes | varchar2(255) | Y | 备注 | 自由文本备注 | ✅ |
| SchemeStatement | schemestatement | varchar2(500) | Y | 方案补充说明 | 自由文本说明 | ✅ |
| UndistributeStatement | — | varchar2(255) | Y | 利润不分配说明 | 不分红场景的说明 | ❌ |
| XGRQ | — | date | N | 更新日期 | 增量取数游标 (`since_col`), 不保留到 parquet | ❌ |
| JSID | — | number(19) | N | JSID | 系统编号 | ❌ |
| **— (章节)** | — | — | — | **废弃字段** | section header (聚源标记 9 个废弃字段) | — |
| EPS | — | number(9,4) | Y | 每股收益 (元) | 废弃 | ❌ |
| DiviStartDate | — | date | Y | 红利发放起始日 | 废弃 | ❌ |
| DiviEndDate | — | date | Y | 红利发放截止日 | 废弃 | ❌ |
| IfDiviBeforeChange | — | number(10) | Y | 变更前是否分红 | [注10] 1-是, 0-否; 废弃 | ❌ |
| BonusShareRatioBeforeChange | — | number(9,4) | Y | 变更前送股比例 (10 送 X) | 废弃 | ❌ |
| TranAddShareRatioBeforeChange | — | number(9,4) | Y | 变更前转增股比例 (10 转增 X) | 废弃 | ❌ |
| CashDiviBeforeChangeRMB | — | number(19,4) | Y | 变更前派现 (含税 10 派 X 元) (人民币) | 废弃 | ❌ |
| CashDiviBeforeChangeFC | — | number(19,4) | Y | 变更前派现 (含税 10 派 X 外币) | 废弃 | ❌ |
| DiviBaseBeforeChange | — | number(16,0) | Y | 变更前分红股本基数 (股) | 废弃 | ❌ |
| **— (章节)** | — | — | — | **下一年度利润分配政策** | section header (后续 12 个字段已废弃) | — |
| DistributeTimes | — | varchar2(10) | Y | 利润分配次数 | 废弃 | ❌ |
| CeilingNext / FloorNext | — | number(9,6) | Y | 下一年度上下限 | 废弃1 | ❌ |
| Ceiling / Floor | — | number(9,6) | Y | 本年度未分配上下限 | 废弃2 | ❌ |
| MainForm | — | number(10) | Y | 主要分配形式 | 废弃 | ❌ |
| CashDiviCeiling / CashDiviFloor | — | number(9,6) | Y | 现金股息上下限 | 废弃3 | ❌ |

**LC_Dividend 字段统计**: 官方 75 字段 (含 7 个章节标题占位); 本地导出 27 列 (来源主表), 缺漏 13 个 B 股 / 废弃 / 文本字段 (`PriceUnit, CashDiviFC, ActualCashDiviFC, TotalCashDiviComFC, CashDiviBShareRMB, CashDiviBShareFC, ChangeStatement, UndistributeStatement, EPS, DiviStartDate, DiviEndDate, EventProcedureDesc, ProposalSN, IfDiviBeforeChange, BonusShareRatioBeforeChange, TranAddShareRatioBeforeChange, CashDiviBeforeChangeRMB, CashDiviBeforeChangeFC, DiviBaseBeforeChange, DistributeTimes, CeilingNext, FloorNext, Ceiling, Floor, MainForm, CashDiviCeiling, CashDiviFloor`).

### 5.2 LC_STIBDividend (科创板专表, 38 字段 / 含 3 个章节标题)

科创板专表 由 `_sql_stib_dividend` 取 `SELECT sm.SecuCode, sm.SecuAbbr, 'SH' AS exchange, d.*`, 因此 STIB 段列以官方字段为准 (注意大小写在落盘时统一为小写):

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | id | number(19) | N | ID | STIB 主键 | ✅ |
| InnerCode | innercode | number(10) | N | 内部编码 | [注1] | ✅ |
| InfoPublDate | infopubldate | date | N | 信息发布日期 | STIB 用 InfoPublDate 替代主表的多个进程公告日 | ✅ |
| InfoPubType | infopubtype | number(10) | Y | 信息发布日期类型 | [注2-STIB] CT_SystemConst LB=1740: 10-预披露公告日, 20-预案公告日, 30-决案公告日, 40-分红实施公告日, 50-方案变更公告日, 60-更正公告日, 70-延期审议公告日, 80-延缓实施公告日, 99-其他公告日 | ✅ |
| SchemeType | schemetype | number(10) | Y | 方案类型 | [注3-STIB] 同主表 LB=1739 | ✅ (与主表合并到同一列) |
| EndDate | enddate | date | N | 截止日期 | 分红方案对应会计期 | ✅ |
| SchemeNo | schemeno | number(10) | Y | 方案序号 | 同一 EndDate 多次方案的序号 | ✅ |
| DiviObject | diviobject | number(10) | Y | 分红对象 | [注4-STIB] 同主表 LB=1197 IN(1,2,3) | ✅ |
| DiviObjectNew | diviobjectnew | number(10) | Y | 分红对象 (新) | [注5-STIB] 同主表 LB=1197 IN(1,6,7,8,9,11,12,13,14,15) | ✅ |
| EventProcedure | eventprocedure | number(10) | Y | 事件进程 | [注6-STIB] 同主表 LB=1059 | ✅ |
| IfDividend | ifdividend | number(10) | Y | 是否分红 | [注7-STIB] CT_SystemConst LB=999 IN(1,2,8,24,25,99): **1-是, 2-否** (注意与主表不同, 主表 0-否 1-是), 8-对价, 24-重整计划, 25-特殊分红, 99-其他分红 — STIB 无 26-面值拆分 | ✅ |
| **— (章节)** | — | — | — | **计算权益分派用分红方案** | section header | — |
| BonusShareRatio | bonusshareratio | number(19,8) | Y | 送股比例 (10 股送 X) | 同主表 | ✅ |
| TranAddRatio | tranaddratio | number(19,8) | Y | 转增比例 (10 股转增 X) | **拼写与主表 `TranAddShareRaio` 不同** — STIB 用规范 `TranAddRatio`, 本地保留独立列 `tranaddratio` (与主表 `tranaddshareraio` 并存) | ✅ |
| CashDiviRMB | cashdivirmb | number(19,8) | Y | 派现 (含税 10 股派 X 元) | 同主表 | ✅ (与主表合并) |
| ActualCashDiviRMB | actualcashdivirmb | number(19,8) | Y | 实派 (税后 10 股派 X 元) | 同主表 | ✅ |
| DiviBase | divibase | number(19,2) | Y | 分红基数 (股) | 同主表 | ✅ |
| DividendBaseDate | dividendbasedate | date | Y | 分红派息股本基准日 | 同主表 | ✅ |
| SharesAfterDivi | sharesafterdivi | number(19,2) | Y | 送转后总股本 (股) | 同主表 | ✅ |
| TotalCashDivi | totalcashdivi | number(19,4) | Y | 合计派现金额 (元) | **字段名与主表 `TotalCashDiviComRMB` 不同**, 独立列 | ✅ |
| CashDiviAShare | cashdiviashare | number(19,4) | Y | 其中: A 股派现金额 (元) | 同主表 | ✅ |
| RightRegDate | rightregdate | date | Y | 股权登记日 | 同主表 | ✅ |
| ExDiviDate | exdividate | date | Y | 除权除息日 | 同主表 | ✅ |
| ExDiviRefPrice | exdivirefprice | number(19,8) | Y | 除权除息参考价 (元) | 同主表 | ✅ |
| BonusArrivalDate | bonusarrivaldate | date | Y | 送转到账日 | **字段名与主表 `BonusShareArrivalDate` 不同**, 独立列 (本地 dtype=object, 历史全空) | ✅ |
| BonusListDate | bonuslistdate | date | Y | 送转上市日 | **字段名与主表 `BonusShareListDate` 不同**, 独立列 | ✅ |
| ToAccountDate | toaccountdate | date | Y | 红利发放日 | 同主表 | ✅ |
| **— (章节)** | — | — | — | **计算除权价用分红方案** | section header | — |
| BonusSHRatioAdjusted | bonusshratioadjusted | number(18,8) | Y | 送股比例 (10 股送 X) (计算除权价用) | 同主表 | ✅ |
| TranAddRatioAdjusted | tranaddratioadjusted | number(18,8) | Y | 转增比例 (10 股转增 X) (计算除权价用) | 同主表 | ✅ |
| CashDiviRMBAdjusted | cashdivirmbadjusted | number(18,8) | Y | 派现 (含税 10 股派 X 元) (计算除权价用) | 同主表 | ✅ |
| **— (章节)** | — | — | — | **方案变更** | section header | — |
| ChangeType | changetype | number(10) | Y | 方案变更类型 | [注8-STIB] 同主表 LB=1013 | ✅ |
| SchemeModification | schememodification | varchar2(255) | Y | 方案变更说明 | **字段名与主表 `ChangeStatement` 不同**, 独立列 | ✅ |
| SchemeStatement | schemestatement | varchar2(500) | Y | 方案补充说明 | 同主表 | ✅ |
| InsertTime | inserttime | date | N | 发布时间 | STIB 行写入时间 | ✅ |
| UpdateTime | updatetime | date | N | 更新时间 | STIB 行更新时间 | ✅ |
| JSID | jsid | number(19) | N | JSID | 系统编号 | ✅ (STIB 保留, 主表丢弃) |

**LC_STIBDividend 字段统计**: 官方 38 字段 (含 3 章节标题); STIB SQL 用 `SELECT d.*` 全量取出 35 个实数据列, 落盘时全部小写化; 与主表 lowercase 同名列 (如 `enddate / eventprocedure / ifdividend / schemetype / bonusshareratio / cashdivirmb / actualcashdivirmb / divibase / dividendbasedate / sharesafterdivi / diviobject / diviobjectnew / cashdiviashare / rightregdate / exdividate / exdivirefprice / toaccountdate / bonusshratioadjusted / tranaddratioadjusted / cashdivirmbadjusted / changetype / schemestatement`) **合并到同一列**, STIB 独有列 (`id / innercode / infopubldate / infopubtype / schemeno / tranaddratio / totalcashdivi / bonusarrivaldate / bonuslistdate / schememodification / inserttime / updatetime / jsid`) 作为新列追加; 因此 all.parquet 实际为 50 列 = 27 (主表) + 23 (STIB 独有 + 已合并列同名计入主表).

## 6. 备注 (聚源原注)

[注1] **InnerCode**: 与 SecuMain.InnerCode 关联, 得到证券的交易代码 / 简称等. (主表 & STIB 通用)

[注2] **EventProcedure** (LC_Dividend & LC_STIBDividend): 与 CT_SystemConst.DM 关联 (LB=1059): 1000-意向, 1001-预案, 1004-决案, 3120-董事会否决, 3125-股东大会否决, 3131-方案实施, 3305-放弃.

[注3] **IfDividend** (LC_Dividend): 固定常量: 0-否, 1-是, 8-对价, 24-重整计划, 25-特殊分红, 26-面值拆分, 99-其他分红.

[注3-STIB] **IfDividend** (LC_STIBDividend): CT_SystemConst LB=999 IN(1,2,8,24,25,99): **1-是, 2-否, 8-对价, 24-重整计划, 25-特殊分红, 99-其他分红** — 与主表枚举不一致, 注意 STIB 没有 0-否 (用 2 替代) 也没有 26-面值拆分.

[注4] **SchemeType**: CT_SystemConst LB=1739: 10-公司提出方案, 20-股东提出方案, 99-其它. (主表 & STIB 通用)

[注5] **PriceUnit** (LC_Dividend 主表专): CT_SystemConst LB=1068: 1000-美元, 1100-港元. A 股 NULL (B 股专用).

[注5-STIB] **DiviObjectNew** (LC_STIBDividend): 同主表 [注7].

[注6] **DiviObject** (LC_Dividend & LC_STIBDividend): CT_SystemConst LB=1197 IN(1,2,3): 1-全体股东, 2-发行前股东, 3-部分股东.

[注7] **DiviObjectNew** (LC_Dividend & LC_STIBDividend): CT_SystemConst LB=1197 IN(1,6,7,8,9,11,12,13,14,15): 1-全体股东, 6-有限售股东, 7-无限售股东, 8-社会公众股东, 9-其他类型股东, 11-全体股东 (扣除特定对象), 12-部分股东 (含流通股股东), 13-部分股东 (特定分红对象), 14-重整投资人, 15-重整投资人及部分股东.

[注8] **IFSchemeChange / ChangeType** (LC_Dividend & LC_STIBDividend): IFSchemeChange 0/1; ChangeType CT_SystemConst LB=1013: 1-总量变更, 2-总量不变, 3-基数变更, 4-基数不变, 5-其他.

[注9] **ChangeType**: 见 [注8].

[注10] **IfDiviBeforeChange** (LC_Dividend 废弃字段): 1-是, 0-否.

[注-STIB-InfoPubType] **InfoPubType** (LC_STIBDividend 独有): CT_SystemConst LB=1740: 10-预披露公告日, 20-预案公告日, 30-决案公告日, 40-分红实施公告日, 50-方案变更公告日, 60-更正公告日, 70-延期审议公告日, 80-延缓实施公告日, 99-其他公告日.

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
