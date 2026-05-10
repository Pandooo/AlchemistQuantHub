# 债券数据表

Wind 数据库中债券相关表。当前底层字典覆盖债券日行情、交易日历、行业分类、中债估值分析和可转债衍生估值。

---

## CBondPricesNet — 债券净价行情

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **关键字段**: B_DQ_OPEN, B_DQ_HIGH, B_DQ_LOW, B_DQ_ORIGINCLOSE, B_DQ_VOLUME, B_DQ_AMOUNT
- **说明**: 覆盖银行间、交易所、柜台等多市场债券净价行情
- **分区方式**: by_year（按 TRADE_DT 年份）

```sql
SELECT * FROM CBondPricesNet
WHERE TRADE_DT BETWEEN '{year}0101' AND '{year}1231'
ORDER BY S_INFO_WINDCODE, TRADE_DT
```

---

## CBondCalendar — 债券交易日历

- **业务主键**: `TRADE_DAYS, S_INFO_EXCHMARKET`
- **说明**: 用于判断债券市场在不同交易场所的开休市日期
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM CBondCalendar
ORDER BY S_INFO_EXCHMARKET, TRADE_DAYS
```

---

## CBondIndustryWind — 债券Wind分类

- **业务主键**: `S_INFO_WINDCODE, S_INFO_INDUSTRYCODE`
- **关键字段**: S_INFO_INDUSTRYNAME, S_INFO_INDUSTRYCODE2, S_INFO_INDUSTRYNAME2
- **说明**: 债券基础分类表，适合补充债券一级/二级行业属性
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM CBondIndustryWind
WHERE S_INFO_WINDCODE = '{wind_code}'
ORDER BY S_INFO_INDUSTRYCODE
```

---

## CBondAnalysisCNBD1 — 中债登债券分析估值

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **关键字段**: B_ANAL_NET_CNBD, B_ANAL_YIELD_CNBD, B_ANAL_MODIDURA_CNBD, B_ANAL_CNVXTY_CNBD
- **说明**: 中债金融估值中心口径，适合做债券估值、久期、凸性和基点价值分析
- **分区方式**: by_year（按 TRADE_DT 年份）

```sql
SELECT * FROM CBondAnalysisCNBD1
WHERE TRADE_DT BETWEEN '{start_dt}' AND '{end_dt}'
ORDER BY S_INFO_WINDCODE, TRADE_DT
```

---

## CCBondValuation — 可转债衍生估值

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **关键字段**: CB_ANAL_YTM, CB_ANAL_STRBVALUE, CB_ANAL_CONVVALUE, CB_ANAL_CONVPREMIUMRATIO
- **说明**: 适用于可转债纯债价值、转股价值、溢价率、隐含波动率分析
- **分区方式**: by_year（按 TRADE_DT 年份）

```sql
SELECT * FROM CCBondValuation
WHERE TRADE_DT BETWEEN '{start_dt}' AND '{end_dt}'
ORDER BY S_INFO_WINDCODE, TRADE_DT
```
