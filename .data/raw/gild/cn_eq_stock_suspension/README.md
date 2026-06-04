---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: suspenddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: suspenddate
    symbol: secucode
---

# cn_eq_stock_suspension — A 股停牌复牌事件

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股上市公司历史停牌/复牌事件记录, 含盘中临时停牌. 每条记录代表一次停牌事件, 承载停牌起点、复牌终点、原因/事项/期限分类、复牌说明等. 来源聚源 LC_SuspendResumption.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_SuspendResumption (table_id=358, 停牌复牌表) |
| 导出脚本 | gild_export.py (key=suspension, type=snapshot) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股 (SecuCategory=1, SecuMarket IN 83/90), 不含科创板 (688/689) 和北交所 |
| 时间 | 2005-04-21 至今 (本地实际, 官方声明 2006-02-23 起) |
| 频率 | 事件触发 (无固定频率) |

## 3. 数据组织形式

OTV (Object x Time x Variable) — 事件型, Time 维度是稀疏的"停牌日"而非连续自然日. Object=secucode, Time=suspenddate, Variable=时间锚/原因/事项分类/期限/复牌说明.

## 4. 目录结构

    cn_eq_stock_suspension/
    ├── all.parquet        # 全量快照 (78,849 行 x 15 列, ~826 KB)
    └── README.md

## 5. 主键与唯一性

业务主键: `(secucode, suspenddate, suspendtime)`

0 重复. 注意 (secucode, suspenddate) 存在 242 条重复 (同日多次盘中临停), 必须包含 suspendtime 才唯一.

## 6. 注意事项

1. 不含科创板 (688/689) 停牌数据 — 科创板停牌落在聚源独立表 LC_STIBSuspendResume, 当前 gild_export.py 尚未集成 STIB
2. 不含北交所 (SecuMarket=18)
3. 复牌日 1900-01-01 是源端"尚未复牌/未指定"哨兵值, 消费侧需识别
4. resumptionstatement 缺失率 99.6%, 不能作为常规分析字段
5. SuspendTime / ResumptionTime 是 string (如 9:30:00), 非 time 类型
6. secuabbr 是 SecuMain 当前简称快照, 历史改名不回溯
7. 无 incr.parquet, 全量重灌模式 (每次重跑 gild_import.py --keys suspension 整表覆盖)
8. SuspendStatement 30+ 取值 (101 临时停牌 / 103 重大事项 / 105 异常波动 / 108 盘中临停 / 999 其他等), 已 JOIN 解码到 suspend_statement_name

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 78,849 |
| 列数 | 15 |
| 文件大小 | ~826 KB |
| 覆盖股票 | 4,203 只 (SZ 40,526 / SH 38,323) |
| 期限类型分布 | 停牌 1 天 38,335 / 停牌 1 小时 19,278 / 今起连续停牌 18,891 |
| 时间跨度 | suspenddate 2005-04-21 ~ 2026-05-13 |

## 字段定义

官方共 16 列, 本地导出 13 列 (跳过 `ID / InnerCode / InsertTime / UpdateTime / JSID`, 其中 `InnerCode` JOIN 后落 `secucode`), 派生新增 2 列 (`secuabbr` 来自 `SecuMain`, `exchange` 来自 `SecuMarket` 编码), 加上两个常量解码列 `suspend_statement_name / suspend_type_name`, 合计 **15 列**。

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | — | number(19) | N | ID | 主键 (内部 ID) | ✗ |
| `InnerCode` | — (JOIN) | number(10) | N | 内部编码 | [注 2] 关联 `SecuMain.InnerCode` 取 `SecuCode / SecuAbbr`; 本地不直接落, 已落 `secucode` | ✗ |
| `InfoPublDate` | `infopubldate` | date | Y | 信息发布日期 | 公告披露日 | ✓ |
| `InfoSource` | — | number(10) | Y | 信息来源 | [注 1] 关联 `CT_SystemConst (LB=201, DM ∈ {18,83,90})`: 18 北交 / 83 上交 / 90 深交; 本地未导出, 改用派生列 `exchange` (SH/SZ) | ✗ |
| `SuspendDate` | `suspenddate` | date | N | 停牌日期 | 停牌起始自然日 | ✓ |
| `SuspendTime` | `suspendtime` | varchar2(30) | N | 停牌时间 | `HH:MM:SS` 字符串 (例 `9:30:00`); 同日多次盘中临停时区分用 | ✓ |
| `SuspendReason` | `suspendreason` | varchar2(110) | Y | 停牌原因 | 公告中的自然语言描述 (最长 110 字) | ✓ |
| `SuspendStatement` | `suspendstatement` | number(10) | Y | 停牌事项说明 | [注 2] 关联 `CT_SystemConst (LB=1654)`, 30+ 取值: 101 临时停牌 / 102 股东大会 / 103 重大事项 / 104 其它公告 / 105 异常波动 / 106 澄清 / 107 撤销其他特别处理 / 108 盘中临停 / 109 撤销退市风险警示 / 110 股东大会决议未刊登 / 111 增发提示 / 112 续发招投标 / 113 股价异动 / 114 份额暂停 / 115 风险提示 / 116 收益分配 / 117 实行退市风险警示 / 118 实行其他特别处理 / 119 定期报告未披露 / 120 破产 / 121 拟终止挂牌 / 122 做市商不足 / 123 转板上市 / 603 重要公告 / 604 重大资产重组 / 605 重要事项未公告 / 606 股东大会决议未公告 / 607 股价异动公告 / 608 媒体报道需澄清 / 610 基金公司申请 / 611 定价增发 / 612 正股停牌 / 999 其他特别原因 | ✓ |
| — | `suspend_statement_name` | str (派生) | Y | 停牌事项名称 | 由 `SuspendStatement` JOIN 解码 | ✓ |
| `SuspendTerm` | `suspendterm` | varchar2(60) | Y | 停牌期限 | 自然语言期限 (例 `1天 / 1小时 / 临时停牌`); 缺失 350 行 (~0.44%, 官方 value_rate=99.63%) | ✓ |
| `SuspendType` | `suspendtype` | number(10) | Y | 停牌期限类型 | [注 3] 关联 `CT_SystemConst (LB=2546)`: 10 上午停牌 / 20 下午停牌 / 30 今起连续停牌 / 40 盘中停牌 / 50 停牌 1 天 / 60 停牌 1 小时 | ✓ |
| — | `suspend_type_name` | str (派生) | Y | 停牌期限类型名称 | 由 `SuspendType` JOIN 解码; 本地分布 (停牌 1 天 38,335 / 停牌 1 小时 19,278 / 今起连续停牌 18,891 / 盘中停牌 1,967 / 下午停牌 208 / 上午停牌 170) | ✓ |
| `ResumptionDate` | `resumptiondate` | date | Y | 复牌日期 | `1900-01-01` 为源端"未复牌/未指定"哨兵, 消费需识别 | ✓ |
| `ResumptionTime` | `resumptiontime` | varchar2(30) | Y | 复牌时间 | `HH:MM:SS` 字符串 (例 `9:30:00`) | ✓ |
| `ResumptionStatement` | `resumptionstatement` | varchar2(110) | Y | 复牌事项说明 | 缺失 78,566 行 (~99.6%, 官方 value_rate=2.5%); 仅极少数事件有 | ✓ |
| `InsertTime` | — | date | Y | 发布时间 | 源端插入时间 | ✗ |
| `UpdateTime` | — | date | N | 更新时间 | 源端行更新时间 | ✗ |
| `JSID` | — | number(19) | N | JSID | 内部序列 | ✗ |
| — | `secucode` | str (派生) | N | 证券代码 | 来自 `SecuMain.SecuCode` (JOIN InnerCode), 6 位数字 | ✓ |
| — | `secuabbr` | str (派生) | Y | 证券简称 | 来自 `SecuMain.SecuAbbr`; 因导出快照, 历史改名不还原 | ✓ |
| — | `exchange` | str (派生) | N | 交易所 | 由 `SecuMain.SecuMarket` 派生: `83→SH / 90→SZ` | ✓ |

## 备注汇总

| 编号 | 字段 | 内容 |
|---|---|---|
| 注 1 | `InfoSource` | 信息来源 (InfoSource) 与 (CT_SystemConst) 表中的 DM 字段关联, 令 `LB=201 AND DM IN (18,83,90)`, 得到信息来源描述: 18 北交所 / 83 上交所 / 90 深交所。本地未直接导出 `InfoSource`, 通过派生列 `exchange` (SH/SZ) 表征。 |
| 注 2 | `SuspendStatement` | 停牌事项说明 (SuspendStatement) 与 (CT_SystemConst) 表中的 DM 字段关联, 令 `LB=1654`, 得到停牌事项说明的具体描述 (30+ 取值: 101 临时停牌 ~ 999 其他特别原因)。本地已 JOIN 解码到 `suspend_statement_name`。 |
| 注 3 | `SuspendType` | 停牌期限类型 (SuspendType) 与 (CT_SystemConst) 表中的 DM 字段关联, 令 `LB=2546`, 得到停牌期限类型描述: 10 上午停牌 / 20 下午停牌 / 30 今起连续停牌 / 40 盘中停牌 / 50 停牌 1 天 / 60 停牌 1 小时。本地已 JOIN 解码到 `suspend_type_name`。 |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
