---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OOTV
  object1_col: secucode
  object2_col: sequencenumber
  snapshot_date_col: enddate
  value_col: shareamount
  state_semantics: person_disclosure_snapshot
  missing_semantics: absence_unknown_not_zero
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
    object1: secucode
    object2: sequencenumber
    value: shareamount
    snapshot_date: enddate
---

# cn_eq_stock_exec_holdings — A 股管理层持股及报酬 (季频)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股上市公司董事/监事/高管在定期报告中披露的逐人持股数量、年度报酬及变动信息。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_ExecutivesHoldings (table_id=216) |
| 导出脚本 | gild_export.py (key=exec_holdings) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (SH/SZ, 科创板通过 LC_STIBExeHoldReward 合并补齐) |
| 时间 | 1991 ~ 至今 |
| 频率 | 季频 (随定期报告披露) |

## 3. 数据组织形式

OOTV (股票 x 管理人员 x 报告期 x 指标) — 一行 = 一只股票一位管理人员在一个报告期的快照, 不是变动事件流。PIT 锚点: `infopubldate`。

## 4. 主键与唯一性

业务主键: `(secucode, exchange, enddate, sequencenumber)` — 抽样验证唯一。

## 5. 注意事项

1. 快照型数据 — 持股变动需自行 groupby(secucode, leadername).diff()
2. Position/position_name 近年全部 NULL (主表已停止填充), 实际职位从 positiondescription 文本提取
3. 科创板通过 LC_STIBExeHoldReward 纵向合并补齐, 字段略有差异
4. annualreward 单位为元, 注意 currencyunit (H 股/境外可能为其他币种)
5. PIT 必须用 infopubldate 切片, 不能用 enddate

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~1,982,296 (全部年文件合计) |
| 列数 | 26 |

## 3. 字段表 (本地 vs 官方)

> 列顺序按本地 parquet, 备注引用 §10 [注 N]. "导出" 列指出本地是否落盘. 官方 39 列中 4 个为分组占位行 (任职情况 / 持股情况 / 报酬 / 被授予的股权激励情况), 不参与字段对齐.

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuMain.SecuCode` | `secucode` | str (varchar2(10)) | TRUE | 证券代码 | JOIN SecuMain, 仅留 SecuCategory=1 (A股) + SecuMarket∈(83,90) | YES |
| `SecuMain.SecuMarket` (decoded) | `exchange` | str | TRUE | 交易所 | 83→SH / 90→SZ, 本地 CASE 翻译 (主表不含科创板/北交所, 科创板由 LC_STIBExeHoldReward 补) | YES |
| `InfoPublDate` | `infopubldate` | datetime64[us] | TRUE | 信息发布时间 | 披露日, PIT 切片必用 | YES |
| `EndDate` | `enddate` | datetime64[us] | FALSE | 截止日期 | 报告期截止日 (业务时间), 分区键 | YES |
| `SequenceNumber` | `sequencenumber` | int64 (number(10)) | TRUE | 序号 | 同一报告期内人员排序, PK 组成; 抽样 2024 NULL 率 0% | YES |
| `LeaderName` | `leadername` | str (varchar2(50)) | TRUE | 领导姓名 | 抽样 2024 NULL 率 0% | YES |
| `PositionDescription` | `positiondescription` | str (varchar2(100)) | TRUE | 职位描述 | 原始文本 (如 "董事长" / "董事、行长"), 官方 value_rate=91.02%, 本地抽样 2024 NULL 率 0% | YES |
| `Position` | `position` | int (number(10)) | TRUE | 职位代码 | [注 8] LB=1182 — 2024 全部 NULL (主表已停止填充, 仅 PositionDescription 文本可用) | YES |
| `CT_SystemConst.MS` (LB=1182) | `position_name` | str | TRUE | 职位代码名称 | LEFT JOIN 派生, 跟随 position; 2024 全部 NULL | YES |
| `IfIn` | `ifin` | int64 (number(10)) | TRUE | 在任与否 | [注 3] LB=999, 1=是 / 2=否; 抽样 2024 NULL 率 0% | YES |
| `ShareAmountBeginning` | `shareamountbeginning` | float64 (number(19,0)) | TRUE | 期初持股数 (股) | 官方 value_rate=61.02%, 2024 NULL 率 27.46% | YES |
| `ShareAmount` | `shareamount` | float64 (number(19,0)) | TRUE | 期末持股数 (股) | 官方 value_rate=90.07%, 2024 NULL 率 26.52% | YES |
| `IndirectShares` | `indirectshares` | float64 (number(19,0)) | TRUE | 间接持股数 (股) | 官方 value_rate=2.49% (绝大部分 NULL), 2024 NULL 率 98.60% | YES |
| `HoldAShareSum` | `holdasharesum` | float64 (number(19,0)) | TRUE | 持有A股数量 (股) | 官方 value_rate=89.5%, 2024 NULL 率 26.56% | YES |
| `HoldBShareSum` | `holdbsharesum` | float64 (number(19,0)) | TRUE | 持有B股数量 (股) | 官方 value_rate=0.56%, 2024 全部 NULL | YES |
| `HoldHShareSum` | `holdhsharesum` | float64 (number(19,0)) | TRUE | 持有H股数量 (股) | 官方 value_rate=0.01%, 2024 NULL 率 99.92% | YES |
| `ChangeReason` | `changereason` | str (varchar2(200)) | TRUE | 变动原因说明 | 官方 value_rate=5.38%, 2024 NULL 率 90.92% (大部分无变动) | YES |
| `ChangeType` | `changetype` | float64 (number(10)) | TRUE | 变动原因类别 | [注 4] LB=1500 DM∈(31,41,53,99,100\~106); 31=股权激励, 41=新股申购, 53=可转债转股, 99=其他, 100=股权分置改革, 101=配售, 102=增发, 103=配股, 104=送转股, 105=个人原因, 106=股份回购 | YES |
| `ChangeMethod` | `changemethod` | float64 (number(10)) | TRUE | 变动方式 | [注 5] LB=1500 DM∈(11,12,23,51,52,99,200,201); 11=竞价交易, 12=二级市场买卖, 23=大宗交易, 51=协议转让, 52=盘后定价, 99=其他, 200=质押平仓, 201=司法转让 | YES |
| `AnnualReward` | `annualreward` | float64 (number(19,4)) | TRUE | 年度报酬/报酬总额 (元) | 官方 value_rate=60.31%, 2024 NULL 率 17.65% (部分高管不在上市公司领薪) | YES |
| `Subsidy` | `subsidy` | float64 (number(19,4)) | TRUE | 其中:补贴津贴 (元) | 官方 value_rate=1.16%, 2024 NULL 率 96% | YES |
| `CurrencyUnit` | `currencyunit` | float64 (number(10)) | TRUE | 货币单位 | [注 6] LB=1068, 1420=人民币元 (绝大多数), 详见字典完整列表 | YES |
| `IfOtherPay` | `ifotherpay` | float64 (number(10)) | TRUE | 是否在股东或关联单位领取报酬、津贴 | [注 7] LB=999, 1=是 / 2=否; 2024 NULL 率 16.51% | YES |
| `SharesExercisable` | `sharesexercisable` | object (number(19,0)) | TRUE | 可行权股数 (股) | 官方 value_rate=0.16% (仅股权激励高管), 2024 全部 NULL; object dtype 因 NULL 占绝大多数 | YES |
| `SharesExercised` | `sharesexercised` | object (number(19,0)) | TRUE | 已行权数量 (股) | 同上, 2024 全部 NULL | YES |
| `ExercisePrice` | `exerciseprice` | object (number(19,4)) | TRUE | 行权价 (元) | 同上, 2024 全部 NULL | YES |
| `ID` | — | number(19) | FALSE | ID | 主键 ID, 业务无用 | NO |
| `CompanyCode` | — | number(10) | FALSE | 公司代码 | [注 1] JOIN SecuMain, 转 SecuCode 后丢弃 | NO |
| `InfoSource` | — | varchar2(60) | TRUE | 信息来源 | 不导出 | NO |
| `InfoSourceCode` | — | number(10) | TRUE | 信息来源编码 | [注 2] LB=2181, 标识公告类型 (年报/半年报/季报/招股书等); 不导出 | NO |
| `HoldSShareSum` | — | number(19,0) | TRUE | 持有S股数量 (股) | 官方 value_rate=0.0% (无样本), 不导出 | NO |
| `HoldDShareSum` | — | number(19,0) | TRUE | 持有D股数量 (股) | 官方 value_rate=0.0%, 不导出 | NO |
| `HoldNShareSum` | — | number(19,0) | TRUE | 持有N股数量 (股) | 官方 value_rate=0.0%, 不导出 | NO |
| `HoldOthterShareSum` | — | number(19,0) | TRUE | 持有其他股数量 (股) | 官方 value_rate=0.0% (拼写 Othter 是聚源原列名), 不导出 | NO |
| `OffStatement` | — | varchar2(1000) | TRUE | 任职离职说明 | 官方 value_rate=82.22%, 不导出 (重在文本, 因子可用性低) | NO |
| `EndingMarketPrice` | — | number(19,4) | TRUE | 期末市价 (元) | 官方 value_rate=0.13% (仅股权激励), 不导出 | NO |
| `XGRQ` | — | date | FALSE | 更新时间 | 落地时间元数据, 不导出 |  NO |
| `JSID` | — | number(19) | FALSE | JSID | 聚源内部 ID, 不导出 | NO |

字段统计:
- 官方 `LC_ExecutivesHoldings` 列 (排除 4 个分组占位): **35**
- 本地落盘列: **26** (23 来自 LC_ExecutivesHoldings + 1 来自 SecuMain (SecuCode) + 1 来自 SecuMarket CASE + 1 来自 CT_SystemConst.MS LB=1182)
- 缺列 (官方有, 本地未导出): **12** (`ID, CompanyCode, InfoSource, InfoSourceCode, HoldSShareSum, HoldDShareSum, HoldNShareSum, HoldOthterShareSum, OffStatement, EndingMarketPrice, XGRQ, JSID`)
- 派生列 (本地有, 官方无, 来自 JOIN): **3** (`secucode, exchange, position_name`)


## 10. 备注 (官方 [注 1] ~ [注 7] + 本地补充 [注 8])

| 编号 | 字段 | 说明 |
|---|---|---|
| 注 1 | `CompanyCode` | 公司代码, 关联 `SecuMain.CompanyCode` 取上市公司交易代码 / 简称 / 交易所; 本地 JOIN 后丢弃, 仅留 SecuCode + 派生 exchange |
| 注 2 | `InfoSourceCode` | 信息来源编码, 关联 `CT_SystemConst.DM` (LB=2181) 取 MS 中文; 枚举: 110101-年度报告 / 110102-半年度报告 / 110103-第一季报 / 110104-第三季报 / 120102\~120106-临时公告(更正后) / 120201-跟踪评级报告 / 120202-同业存单发行计划 / 120205-临时公告:其他 / 130102-招股说明书(申报稿) / 130103-招股意向书 / 130104-上市公告书 / 130106-招股说明书 / 130107-公开转让说明书 / 130112-招股说明书(上会稿) / 130113-招股说明书(注册稿) / 140105-募集说明书 / 140106-跟踪评级报告; 本地未导出, 若需区分披露口径需补 |
| 注 3 | `IfIn` | 在任与否, 关联 `CT_SystemConst.DM` (LB=999): 1=是, 2=否 |
| 注 4 | `ChangeType` | 变动原因类别, 关联 `CT_SystemConst.DM` (LB=1500) DM∈(31,41,53,99,100\~106); 枚举: 31=股权激励, 41=新股申购, 53=可转债转股, 99=其他, 100=股权分置改革, 101=配售, 102=增发, 103=配股, 104=送转股, 105=个人原因, 106=股份回购 |
| 注 5 | `ChangeMethod` | 变动方式, 关联 `CT_SystemConst.DM` (LB=1500) DM∈(11,12,23,51,52,99,200,201); 枚举: 11=竞价交易, 12=二级市场买卖, 23=大宗交易, 51=协议转让, 52=盘后定价, 99=其他, 200=质押平仓, 201=司法转让 |
| 注 6 | `CurrencyUnit` | 货币单位, 关联 `CT_SystemConst.DM` (LB=1068); 常见值: 1420=人民币元 (A 股绝大多数), 1100=港元, 1000=美元, 1810=人民币(离岸), 3000=欧元 ... 完整列表见聚源字典 (含 200+ 货币编码) |
| 注 7 | `IfOtherPay` | 是否在股东或关联单位领取报酬、津贴, 关联 `CT_SystemConst.DM` (LB=999): 1=是, 2=否 |
| 注 8 | `Position` (本地补充) | 职位代码, 关联 `CT_SystemConst.DM` (LB=1182) 取 MS 中文; **本地导出但 2024 全部 NULL** — 聚源主表近年已停止填充该字段, 实际职位语义需从 `positiondescription` 文本提取 (官方字典 remark_no 为空, 此项补充自本地 SQL JOIN 行为) |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是股票 x 管理人员 x 报告期快照。转 matrix 时必须保留人员维度或先聚合；它不是管理人员持股状态事件流。
