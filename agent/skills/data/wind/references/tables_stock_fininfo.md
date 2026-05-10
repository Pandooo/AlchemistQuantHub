# A股财务数据表

Wind 数据库中 A 股财务报表及衍生指标表。按 REPORT_PERIOD 年份分区（by_year）。

## 数据语义说明

| 报表 | 表名 | 语义 | 说明 |
|------|------|------|------|
| BS | AShareBalanceSheet | MRQ (最近报告期) | 资产负债表为时点余额 |
| IS | AShareIncome | MRQ (最近报告期) | 利润表为期间累计值 |
| CF | AShareCashFlow | MRQ (最近报告期) | 现金流量表为期间累计值 |

## STATEMENT_TYPE 枚举

| 值 | 含义 |
|----|------|
| 408001000 | 合并本期 |
| 408004000 | 合并调整后 |
| 408005000 | 合并调整前 |

---

## AShareBalanceSheet — 资产负债表

- **业务主键**: `S_INFO_WINDCODE, REPORT_PERIOD, STATEMENT_TYPE`
- **分区方式**: by_year（按 REPORT_PERIOD 年份）

```sql
SELECT * FROM AShareBalanceSheet
WHERE SUBSTR(REPORT_PERIOD, 1, 4) = '{year}'
ORDER BY S_INFO_WINDCODE, REPORT_PERIOD, STATEMENT_TYPE
```

**存储路径**: `.data/raw/wind/cn_eq_stock_fininfo/bs/MRQ/{year}.parquet`

---

## AShareIncome — 利润表

- **业务主键**: `S_INFO_WINDCODE, REPORT_PERIOD, STATEMENT_TYPE`
- **分区方式**: by_year（按 REPORT_PERIOD 年份）

```sql
SELECT * FROM AShareIncome
WHERE SUBSTR(REPORT_PERIOD, 1, 4) = '{year}'
ORDER BY S_INFO_WINDCODE, REPORT_PERIOD, STATEMENT_TYPE
```

**存储路径**: `.data/raw/wind/cn_eq_stock_fininfo/is/MRQ/{year}.parquet`

---

## AShareCashFlow — 现金流量表

- **业务主键**: `S_INFO_WINDCODE, REPORT_PERIOD, STATEMENT_TYPE`
- **分区方式**: by_year（按 REPORT_PERIOD 年份）

```sql
SELECT * FROM AShareCashFlow
WHERE SUBSTR(REPORT_PERIOD, 1, 4) = '{year}'
ORDER BY S_INFO_WINDCODE, REPORT_PERIOD, STATEMENT_TYPE
```

**存储路径**: `.data/raw/wind/cn_eq_stock_fininfo/cf/MRQ/{year}.parquet`

---

## AShareFinancialIndicator — 财务指标

- **业务主键**: `S_INFO_COMPCODE, REPORT_PERIOD, STATEMENT_TYPE`
- **说明**: 60+ 个衍生财务指标。注意主键使用 COMPCODE 而非 WINDCODE
- **分区方式**: by_year（按 REPORT_PERIOD 年份）

```sql
SELECT * FROM AShareFinancialIndicator
WHERE SUBSTR(REPORT_PERIOD, 1, 4) = '{year}'
ORDER BY S_INFO_COMPCODE, REPORT_PERIOD, STATEMENT_TYPE
```

**存储路径**: `.data/raw/wind/cn_eq_stock_finind/{year}.parquet`

---

## AShareTTMAndMRQ — TTM和MRQ指标

- **业务主键**: `S_INFO_WINDCODE, REPORT_PERIOD`
- **分区方式**: by_year（按 REPORT_PERIOD 年份）

---

## AShareTTMHis — TTM历史数据

- **业务主键**: `S_INFO_WINDCODE, REPORT_PERIOD`
- **分区方式**: by_year（按 REPORT_PERIOD 年份）

---

## AShareProfitExpress — 业绩快报

- **业务主键**: `S_INFO_WINDCODE, REPORT_PERIOD`
- **关键字段**: OPER_REV, NET_PROFIT_EXCL_MIN_INT_INC, EPS_DILUTED, ROE_DILUTED
- **规模参考**: 35列, 季频
- **分区方式**: by_year（按 REPORT_PERIOD 年份）

```sql
SELECT * FROM AShareProfitExpress
WHERE SUBSTR(REPORT_PERIOD, 1, 4) = '{year}'
ORDER BY S_INFO_WINDCODE, REPORT_PERIOD
```

**存储路径**: `.data/raw/wind/cn_eq_stock_profitexpress/{year}.parquet`

---

## AShareProfitNotice — 业绩预告

- **业务主键**: `S_INFO_WINDCODE, S_PROFITNOTICE_DATE, S_PROFITNOTICE_PERIOD`
- **关键字段**: S_PROFITNOTICE_STYLE（枚举 454001000-454011000）
- **规模参考**: 35列, 日频
- **分区方式**: by_year（按 S_PROFITNOTICE_PERIOD 年份）

```sql
SELECT * FROM AShareProfitNotice
WHERE SUBSTR(S_PROFITNOTICE_PERIOD, 1, 4) = '{year}'
ORDER BY S_INFO_WINDCODE, S_PROFITNOTICE_DATE, S_PROFITNOTICE_PERIOD
```

**存储路径**: `.data/raw/wind/cn_eq_stock_profitnotice/{year}.parquet`

---

## AShareANNFinancialIndicator — 年度财务指标

- **业务主键**: `S_INFO_WINDCODE, REPORT_PERIOD`
- **分区方式**: by_year（按 REPORT_PERIOD 年份）

---

## AShareBankIndicator — 银行业指标

- **业务主键**: `S_INFO_WINDCODE, REPORT_PERIOD`
- **分区方式**: by_year（按 REPORT_PERIOD 年份）

---

## AShareFinancialExpense — 财务费用明细

- **业务主键**: `S_INFO_WINDCODE, REPORT_PERIOD`
- **分区方式**: by_year（按 REPORT_PERIOD 年份）

---

## AShareMonthlyReportsofBrokers — 券商月报

- **业务主键**: `S_INFO_WINDCODE, REPORT_PERIOD, STATEMENT_TYPECODE`
- **规模参考**: 13列
- **分区方式**: by_year（按 REPORT_PERIOD 年份）
