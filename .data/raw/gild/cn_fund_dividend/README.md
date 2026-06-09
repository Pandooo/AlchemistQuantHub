---
matrix_schema:
  ann_date_col: dividendimplementdate
  biz_date_col: exdivdate
  symbol_col: fundcode
  form: OTV
  field_roles:
    ann_date: dividendimplementdate
    biz_date: exdivdate
    symbol: fundcode
    indicator: eventprocedurecode
    value: actualratioaftertax
  indicator_col: eventprocedurecode
  value_col: actualratioaftertax
  state_semantics: dividend_event
---

# cn_fund_dividend — 公募基金分红事件明细

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

已实施的基金分红事件 (IfDistributed=1): 权益登记日、除息日、每份派现金额、累计分红次数等, 一行 = 一只基金的一次分红.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | MF_Dividend (table_id=450) |
| 导出脚本 | gild_export.py (key=fund_dividend) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股公募基金 (SecuCategory=8, 含各份额类别独立成行) |
| 时间 | exdivdate 2002-04 ~ 2026-05 |
| 频率 | 事件型 (分红事件驱动, 非定频) |

## 3. 数据组织形式

**OTV (Object x Time x Value)** — 事件流. Object=fundcode, Time=exdivdate (除息日). snapshot 全量覆盖, 历史方案可能被回填修改.

## 4. 主键与唯一性

业务主键: `(fundcode, exdivdate)` — 53,606 行内零重复.

## 5. 注意事项

1. PIT 消费必须用 dividendimplementdate (分红实施公告日) 截断, 非 exdivdate
2. 含未来除息日 (~2,176 行 2026 年记录), PIT 截断不当会引入未来信息
3. 税前=税后 (公募基金分红免个税), dividendratiobeforetax = actualratioaftertax
4. unitprofit / unitretainedprofit 本地全空, 不可消费
5. dividendratiobeforetax max=1127.9 (清盘基金大额派现), 建议设阈值
6. 同一主基金 A/B/C/E/I 等各份额独立成行, 基金层面口径需自行合并

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 53,606 |
| 列数 | 26 |
| 唯一基金数 | 8,549 |
| 单基金最高分红次数 | 199 次 |

## 5. 字段映射 (全量, 完整对齐聚源数据字典)

MF_Dividend 官方共 40 字段 (含 2 个章节标题占位); 本地导出 26 列 (来源 25 字段 + 1 个 `fundabbr` 自 SecuMain 派生). 未导出 14 个字段 (内部主键 + 已废弃 + 未在 SQL 中 SELECT 的衍生列).

### 5.1 章节: 基础键 + 日期进程

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | N | ID | 内部主键 | ❌ |
| TransCode | — | number(10) | Y | 基金转型统一编码 | 跨转型基金的统一编码 | ❌ |
| InnerCode | — | number(10) | N | 基金内部编码 | [注1] 与 SecuMain.InnerCode 关联取 SecuCode / SecuAbbr, 落盘时丢弃 | ❌ (用于 JOIN, 不保留) |
| SecuMain.SecuCode | fundcode | varchar2 | N | 基金交易代码 | 6 位基金代码 | ✅ |
| SecuMain.SecuAbbr | fundabbr | varchar2 | Y | 基金简称 | 含份额类别后缀 (A/B/C/E/H/I/Y/D/LOF 等) | ✅ |
| InfoPublDate | infopubldate | date | Y | 信息发布日期 | 100% 覆盖 (本地观测) | ✅ |
| InfoSource | — | varchar2(100) | Y | 信息来源 | 公告来源描述, 未导出 | ❌ |
| DividendImplementDate | dividendimplementdate | date | Y | 分红实施公告日 | **PIT 截断推荐字段**, 100% 覆盖 (本地观测) | ✅ |
| EndDate | — | date | Y | 截止日期 | 同 `ProfitDistDate`, 冗余字段未导出 (远端 100% 覆盖) | ❌ |
| ProfitDistDate | profitdistdate | date | Y | 收益分配基准日 | 本次分红依据的可分配利润截止日 | ✅ |

### 5.2 章节: 本次分红情况

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| UnitProfit | unitprofit | number(19,4) | Y | 单位基金收益 (元) | 本地实测 100% 空 (远端 value_rate=0.59%); 字段保留待将来填充 | ✅ |
| UnitRetainedProfit | unitretainedprofit | number(19,4) | Y | 单位基金未分配收益 (元) | 本地实测 100% 空 (远端 value_rate=0.04%) | ✅ |
| IfDistributed | ifdistributed | number(3) | Y | 是否分红 | [注2] 1-是 / 0-否; **SQL 已过滤 = 1**, 本地全部 = 1 | ✅ |
| DividendRatioBeforeTax | dividendratiobeforetax | number(18,6) | Y | 派现比例 (含税 10 派 X 元) | 含税派现 (单位: 元/10 份); 本地 100% 覆盖, max=1127.9 (极端基金清盘大额分红) | ✅ |
| ActualRatioAfterTax | actualratioaftertax | number(18,6) | Y | 实派比例 (税后 10 派 X 元) | 税后派现; **本地实测与 `dividendratiobeforetax` 完全相等** (公募基金分红免征个税, 故含税 = 税后) | ✅ |
| Dividendsum | dividendsum | number(18,2) | Y | 派现金额合计 (元) | 本次分红派现总额 (基金层面汇总); 本地稀疏 ~99.98% 空, 远端 value_rate=1.52% | ✅ |
| ReDate | exregisterdate | date | Y | 权益登记日 | SQL 内别名为 `ExRegisterDate` | ✅ |
| ExRightDate | exdivdate | date | Y | 除息日 | SQL 内别名为 `ExDivDate`; **OTV 的 Time 维度**, ~99.14% 覆盖 (本地 100% — 因 IfDistributed=1 过滤) | ✅ |
| ExRightDateEX | exdivdateonmarket | date | Y | 场内除息日 | SQL 别名 `ExDivDateOnMarket`; 仅场内交易基金 (ETF/LOF) 有值, 本地稀疏 ~4.86% 覆盖 (远端 6.01%) | ✅ |
| ExRightDateCurbEX | exdivdateoffmarket | date | Y | 场外除息日 | SQL 别名 `ExDivDateOffMarket`; 远端 value_rate=3.69%, 本地稀疏 ~3.54% 覆盖 | ✅ |
| ExecuteDate | paydate | date | Y | 发放日 | SQL 别名 `PayDate`; 红利现金到账日 | ✅ |
| ExecuteDateEX | paydateonmarket | date | Y | 场内发放日 | SQL 别名 `PayDateOnMarket`; 仅场内基金, 本地稀疏 ~4.85% 覆盖 | ✅ |
| ExecuteDateCurbEX | paydateoffmarket | date | Y | 场外发放日 | SQL 别名 `PayDateOffMarket`; 本地稀疏 ~2.01% 覆盖 | ✅ |
| ReinvestDay | — | date | Y | 红利再投资日 | 远端 value_rate=91.63%, 未在 SQL 中 SELECT | ❌ |
| AccountDay | — | date | Y | 红利再投资份额到帐日 | 远端 value_rate=84.67%, 未导出 | ❌ |
| RedemptionDay | — | date | Y | 红利再投资份额可赎回日 | 远端 value_rate=73.65%, 未导出 | ❌ |
| DistributableProfits | — | number(18,6) | Y | 基准日基金可供分配利润 (元) | 远端 value_rate=96.98%, 未导出 | ❌ |
| AllocationValue | — | number(18,6) | Y | 基准日应分配金额 (元) | 远端 value_rate=35.59%, 未导出 | ❌ |
| SchemeModification | schememodification | varchar2(250) | Y | 方案变更说明 | 自由文本, ~0.9% 行非空 | ✅ |
| EventProcedureCode | eventprocedurecode | number(10) | Y | 事件进程代码 | [注3] CT_SystemConst LB=1059: 1001-预案, 1004-决案, 3131-方案实施; **本地全部 = 3131** (SQL 未显式过滤但 `IfDistributed=1` 隐式收敛) | ✅ |
| EventProcedure | eventprocedure | varchar2(20) | Y | 事件进程 | 文字描述, 本地全部为 `方案实施` (冗余于 `eventprocedurecode`) | ✅ |
| DistributedRange | — | varchar2(500) | Y | 发放范围 | 自由文本说明, 未导出 | ❌ |

### 5.3 章节: 截止收益分配基准日的累计分红情况

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| UnitProfitYTD | unitprofitytd | number(19,4) | Y | 本年单位累计分红 (元) | [注4] = ∑ Di, 年初至今每次分红的单位分红金额累计 | ✅ |
| DividendSumYTD | dividendsumytd | number(19,4) | Y | 本年累计分红总额 (元) | 基金层面年内累计派现总金额; 远端 value_rate=1.52%, 本地稀疏 ~0.02% 覆盖 | ✅ |
| DividendTimesYTD | dividendtimesytd | number(10) | Y | 本年累计分红次数 (次) | 本地 100% 覆盖, 单调累加 | ✅ |
| DiviSumSinceInception | divisumsinceinception | number(19,4) | Y | 历史累计分红总额 (元) | 自基金成立以来累计派现金额; 本地稀疏 ~0.05% 覆盖 | ✅ |
| DiviTimesSinceIncepion | divitimessinceincepion | number(10) | Y | 历史累计分红次数 (次) | **官方拼写少一个 t** (官方字段名为 `DiviTimesSinceIncepion`), 本地沿用 `divitimessinceincepion` 不纠正; 本地 100% 覆盖 | ✅ |

### 5.4 章节: 系统字段 (未导出)

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| XGRQ | — | date | N | 更新日期 | 增量取数游标 (`since_col=div.XGRQ`), 不落地 parquet | ❌ |
| JSID | — | number(19) | N | JSID | 系统编号 | ❌ |
| ReDateEX | — | date | Y | 场内权益登记日 | 远端 value_rate=6.17%, 未在 SQL 中 SELECT (与 `ReDate` 主登记日重复, 仅场内基金独立) | ❌ |

**MF_Dividend 字段统计**: 官方 40 字段 (含 2 个章节标题占位, 实数据 38 列); 本地导出 26 列 (25 列源自 MF_Dividend + 1 列 `fundabbr` 来自 SecuMain JOIN). 未导出 14 列 (主键 ID / TransCode / InnerCode / EndDate 冗余 / InfoSource / ReinvestDay / AccountDay / RedemptionDay / DistributableProfits / AllocationValue / DistributedRange / XGRQ / JSID / ReDateEX).

## 6. 备注 (聚源原注)

[注1] **InnerCode**: 基金内部编码, 与 `SecuMain.InnerCode` 关联, 得到基金的交易代码、简称等. 本地导出时已展开为 `fundcode / fundabbr`, 不保留原 `InnerCode`.

[注2] **IfDistributed**: 固定常量 1-是, 0-否. 本地导出 SQL 已加 `WHERE IfDistributed=1` 过滤, 全部 = 1.

[注3] **EventProcedureCode**: 与 `CT_SystemConst.DM` 关联 (`LB=1059 AND DM IN (1001, 1004, 3131)`): 1001-预案, 1004-决案, 3131-方案实施. 本地因 `IfDistributed=1` 隐式过滤后全部 = 3131 (已实施).

[注4] **UnitProfitYTD**: 计算公式 `UnitProfitYTD = ∑ Di`, 其中 Di 为年初至今的第 i 次分红的单位分红金额. 同一基金跨年第一次分红时该字段重置.

[注5] **更新频率**: 不定时更新 (基金分红事件触发). 多数基金每年分红 0-3 次, 部分债券基金每月分红 (如 `070009 嘉实超短债债券C` 历史 199 次分红).

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
