# 指数数据表

Wind 数据库中指数相关表。基本信息和成分为快照型（snapshot），行情和估值按年分区（by_year）。

---

## AIndexDescription — 指数基本信息

- **业务主键**: `S_INFO_WINDCODE`
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AIndexDescription ORDER BY S_INFO_WINDCODE
```

**存储路径**: `.data/raw/wind/cn_eq_index_basicinfo/all.parquet`

---

## AIndexEODPrices — 指数日行情

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **分区方式**: by_year（按 TRADE_DT 年份）

```sql
SELECT * FROM AIndexEODPrices
WHERE TRADE_DT >= '{year}0101' AND TRADE_DT <= '{year}1231'
ORDER BY S_INFO_WINDCODE, TRADE_DT
```

**存储路径**: `.data/raw/wind/cn_eq_index_mktinfo_1d/{year}.parquet`

---

## AIndexMembers — 指数成分

- **业务主键**: `S_INFO_WINDCODE (index), S_CON_WINDCODE (stock), S_CON_INDATE`
- **关键字段**: S_CON_OUTDATE, CUR_SIGN (1=当前成分, 0=历史成分)
- **说明**: 双 WindCode 模式 — S_INFO_WINDCODE 为指数代码，S_CON_WINDCODE 为成分股代码
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AIndexMembers ORDER BY S_INFO_WINDCODE, S_CON_WINDCODE, S_CON_INDATE
```

**存储路径**: `.data/raw/wind/cn_eq_index_members/all.parquet`

---

## AIndexValuation — 指数估值

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **说明**: PE/PB/股息率等指数估值指标
- **分区方式**: by_year（按 TRADE_DT 年份）

```sql
SELECT * FROM AIndexValuation
WHERE TRADE_DT >= '{year}0101' AND TRADE_DT <= '{year}1231'
ORDER BY S_INFO_WINDCODE, TRADE_DT
```

**存储路径**: `.data/raw/wind/cn_eq_index_valinfo/{year}.parquet`

---

## AIndexFinancialderivative — 指数衍生指标

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **分区方式**: by_year（按 TRADE_DT 年份）

---

## AIndexWindIndustriesEOD — Wind行业指数日数据

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **分区方式**: by_year（按 TRADE_DT 年份）
- **说明**: 全量导出 Wind 行业/自编指数日行情原表；总市值等估值字段从 `AIndexValuation` 单独导出，由消费层按需 JOIN

```sql
SELECT * FROM AIndexWindIndustriesEOD
WHERE TRADE_DT BETWEEN '{year}0101' AND '{year}1231'
ORDER BY S_INFO_WINDCODE, TRADE_DT
```

**存储路径**: `.data/raw/wind/cn_eq_index_wind_industries_mktinfo_1d/{year}.parquet`

---

## AIndexHS300FreeWeight — 指数月度自由流通权重

- **业务主键**: `S_INFO_WINDCODE, S_CON_WINDCODE, TRADE_DT`
- **关键字段**: I_WEIGHT
- **说明**: 记录沪深300、北证50、上证50等中证指数月度权重，适合做历史权重回溯
- **分区方式**: by_month_like（按 TRADE_DT 使用月度数据）

```sql
SELECT * FROM AIndexHS300FreeWeight
WHERE TRADE_DT BETWEEN '{start_dt}' AND '{end_dt}'
ORDER BY S_INFO_WINDCODE, TRADE_DT, S_CON_WINDCODE
```

---

## AIndexMembersWIND — 万得指数成分

- **业务主键**: `F_INFO_WINDCODE, S_CON_WINDCODE, S_CON_INDATE`
- **关键字段**: S_CON_OUTDATE, CUR_SIGN
- **说明**: 与 `AIndexMembers` 类似，但覆盖的是万得自编指数体系；字段名里指数代码使用 `F_INFO_WINDCODE`
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM AIndexMembersWIND
ORDER BY F_INFO_WINDCODE, S_CON_WINDCODE, S_CON_INDATE
```

**存储路径**: `.data/raw/wind/cn_eq_index_wind_members/all.parquet`

---

## IndexContrastSector — 指数板块映射

- **业务主键**: `S_INFO_INDEXCODE, S_INFO_INDUSTRYCODE`
- **关键字段**: S_INFO_INDUSTRYNAME, S_INFO_INDUSTRYCODE2, S_INFO_INDUSTRYNAME2
- **说明**: 辅助代码表，用于把指数映射到板块/行业树结构，适合做板块归属和展示层映射
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM IndexContrastSector
WHERE S_INFO_INDEXCODE = '{index_code}'
ORDER BY S_INFO_INDUSTRYCODE
```
