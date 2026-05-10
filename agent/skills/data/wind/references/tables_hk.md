# 港股数据表

Wind 数据库中港股相关表。当前底层字典覆盖港股基础资料、港交所交易日历、Wind 行业成员，以及港股 GSD 标准财务报表。

---

## HKShareDescription — 港股基础信息

- **业务主键**: `S_INFO_WINDCODE`
- **关键字段**: S_INFO_CODE, S_INFO_NAME, S_INFO_NAME_ENG, S_INFO_LISTBOARD, S_INFO_COMPCODE, IS_HKSC, IS_H, S_INFO_LISTDATE
- **说明**: 港股基础资料主表，适合做证券主档、港股通筛选和基础属性查询
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM HKShareDescription
WHERE S_INFO_WINDCODE = '{wind_code}'
```

---

## HKEXCalendar — 港交所交易日历

- **业务主键**: `TRADE_DAYS, S_INFO_EXCHMARKET`
- **关键字段**: SUSPENSION_REASON, USPENSION_TRADING
- **说明**: 用于判断港交所开休市日期及特殊暂停交易时段
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM HKEXCalendar
ORDER BY TRADE_DAYS
```

---

## HKStockWindIndustriesMembers — 港股Wind行业成员

- **业务主键**: `S_INFO_WINDCODE, WIND_IND_CODE, ENTRY_DT`
- **关键字段**: REMOVE_DT, CUR_SIGN
- **说明**: 记录港股 2017 版 Wind 行业分类及历史纳入/剔除信息
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM HKStockWindIndustriesMembers
WHERE S_INFO_WINDCODE = '{wind_code}'
ORDER BY ENTRY_DT
```

---

## HKGSDBalanceSheet — 港股 GSD 资产负债表

- **业务主键**: `S_INFO_COMPCODE, REPORT_PERIOD, REPORT_TYPE, STATEMENT_TYPE`
- **关键字段**: ANN_DT, CRNCY_CODE, TOT_ASSETS, TOTAL_LIABILITIES, TOT_SHRHLDR_EQY
- **说明**: 港股公司资产负债表，采用 GSD 标准口径；主键使用 `S_INFO_COMPCODE` 而不是 `S_INFO_WINDCODE`
- **分区方式**: by_period（按 REPORT_PERIOD）

```sql
SELECT * FROM HKGSDBalanceSheet
WHERE S_INFO_COMPCODE = '{comp_code}'
  AND REPORT_PERIOD BETWEEN '{start_period}' AND '{end_period}'
ORDER BY REPORT_PERIOD, REPORT_TYPE, STATEMENT_TYPE
```

---

## HKGSDCashFlow — 港股 GSD 现金流量表

- **业务主键**: `S_INFO_COMPCODE, END_DT, REPORT_TYPE, STATEMENT_TYPE`
- **关键字段**: ANN_DT, BEGIN_DT, END_DT, NET_CASH_FLOWS_OPER_ACT, NET_CASH_FLOWS_INV_ACT, NET_CASH_FLOWS_FUND_ACT
- **说明**: 港股公司现金流量表，适合查看经营/投资/筹资活动现金流；同样使用 `S_INFO_COMPCODE` 作为公司主键
- **分区方式**: by_period（按 END_DT）

```sql
SELECT * FROM HKGSDCashFlow
WHERE S_INFO_COMPCODE = '{comp_code}'
  AND END_DT BETWEEN '{start_dt}' AND '{end_dt}'
ORDER BY END_DT, REPORT_TYPE, STATEMENT_TYPE
```

---

## HKGSDIncome — 港股 GSD 损益表

- **业务主键**: `S_INFO_COMPCODE, END_DT, REPORT_TYPE, STATEMENT_TYPE`
- **关键字段**: ANN_DT, BEGIN_DT, END_DT, TOT_OPER_REV, TOT_OPER_COST, OPPROFIT, INC_PRETAX, NET_PROFIT_CS
- **说明**: 港股公司损益表（利润表），适合查询营业收入、营业利润、税前利润和净利润等指标
- **分区方式**: by_period（按 END_DT）

```sql
SELECT * FROM HKGSDIncome
WHERE S_INFO_COMPCODE = '{comp_code}'
  AND END_DT BETWEEN '{start_dt}' AND '{end_dt}'
ORDER BY END_DT, REPORT_TYPE, STATEMENT_TYPE
```
