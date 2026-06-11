# A股基础信息表

Wind 数据库中 A 股基础信息相关表。均为快照型数据（snapshot），一次性全量拉取。

---

## AShareDescription — A股基本资料

- **业务主键**: `S_INFO_WINDCODE`
- **关键字段**: S_INFO_WINDCODE, S_INFO_CODE, S_INFO_NAME, S_INFO_COMPNAME, S_INFO_EXCHMARKET, S_INFO_LISTBOARD, IS_SHSC, S_INFO_LISTDATE, S_INFO_DELISTDATE, IS_PROFITLISTING, S_INFO_PINYIN, CRNCY_CODE, S_INFO_COMPCODE
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AShareDescription ORDER BY S_INFO_WINDCODE
```

**存储路径**: `.data/raw/wind/cn_eq_stock_basicinfo/all.parquet`

---

## AShareCalendar — A股交易日历

- **业务主键**: `TRADE_DAYS, S_INFO_EXCHMARKET`
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AShareCalendar ORDER BY TRADE_DAYS
```

---

## AShareIndustriesClass — A股行业分类

- **业务主键**: `S_INFO_WINDCODE, WIND_IND_CODE, ENTRY_DT`
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AShareIndustriesClass ORDER BY S_INFO_WINDCODE, ENTRY_DT
```

**存储路径**: `.data/raw/wind/cn_eq_stock_industries/all.parquet`

---

## AShareCapitalization — A股股本

- **业务主键**: `S_INFO_WINDCODE, CHANGE_DT`
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AShareCapitalization ORDER BY S_INFO_WINDCODE, CHANGE_DT
```

**存储路径**: `.data/raw/wind/cn_eq_stock_capitalization/all.parquet`

---

## AShareFreeFloat — A股自由流通股本

- **业务主键**: `S_INFO_WINDCODE, CHANGE_DT`
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AShareFreeFloat ORDER BY S_INFO_WINDCODE, CHANGE_DT
```

**存储路径**: `.data/raw/wind/cn_eq_stock_freefloat/all.parquet`

---

## AShareDividend — A股分红

- **业务主键**: `S_INFO_WINDCODE, ANN_DT, REPORT_PERIOD`
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AShareDividend ORDER BY S_INFO_WINDCODE, REPORT_PERIOD
```

**存储路径**: `.data/raw/wind/cn_eq_stock_dividinfo/all.parquet`

---

## ASharePreviousName — A股历史名称

- **业务主键**: `S_INFO_WINDCODE, BEGINDATE`
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM ASharePreviousName ORDER BY S_INFO_WINDCODE, BEGINDATE
```

---

## AShareTypeCode — A股证券类型

- **业务主键**: `S_INFO_WINDCODE`
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AShareTypeCode ORDER BY S_INFO_WINDCODE
```

---

## AShareST — A股特别处理与退市整理

- **业务主键**: `S_INFO_WINDCODE, ENTRY_DT`
- **关键字段**: S_TYPE_ST, REMOVE_DT, ANN_DT, REASON
- **说明**: 记录 ST、*ST、暂停上市、恢复上市、退市整理等状态变动
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AShareST
WHERE S_INFO_WINDCODE = '{wind_code}'
ORDER BY ENTRY_DT
```

---

## AShareRegInv — A股监管立案调查

- **业务主键**: `COMP_ID, STR_DATE`
- **关键字段**: S_INFO_WINDCODE, SUR_INSTITUTE, SUR_REASONS, STR_ANNDATE, END_ANNDATE
- **说明**: 重大事件表，适合与公司基本信息或事件筛选一起使用
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AShareRegInv
WHERE S_INFO_WINDCODE = '{wind_code}'
ORDER BY STR_DATE
```

## 股份回购 (2026-06-11 接入, 用户已购, DDL 由用户提供 — 本地 md-csv 字典无此表)

| 表 | 用途 | 关键字段 |
|---|---|---|
| ASHARESTOCKREPO | A股回购事件 (事件级) | EVENT_ID (事件关联键) / ANN_DT (公告日, 8位字符串) / STATUS (进度类型代码→ASHARETYPECODE 解码) / **STOCK_REPO_OBJECTIVE_CODE (结构化回购目的码)** / QTY/AMT (实际数量/金额) / TOTAL_SHARE_RATIO (占总股本比) / **REPURCHASE_FUNDS_RATIO / REPURCHASE_SHARES_RATIO (占预计比例=完成率)** / EXP_QTY (预计总数) / OPDATE (落库时间) |
| ASHARETYPECODE | 全库类型码字典 | S_TYPCODE / S_TYPNAME — 解码 STATUS / OBJECTIVE_CODE / S_SHARE_LSTTYPECODE 枚举 |

- export keys: `stock_repo` / `type_code` (snapshot)
- **vs 米筐/聚源**: Wind 有 EVENT_ID 事件链 + 完成率比例直接给出; 与聚源 LC_Buyback (计划级 ID + 注销公告/登记双时点) 互补 — Wind 无注销日期字段, 注销判定需靠 OBJECTIVE_CODE 枚举或与聚源 WriteOffPublDate 交叉
