# 基金数据表

Wind 数据库中基金相关表。基本信息为快照型（snapshot），净值和持仓按年分区（by_year）。

---

## ChinaMutualFundDescription — 基金基本信息

- **业务主键**: `F_INFO_WINDCODE`
- **规模参考**: 80+ 列
- **分区方式**: snapshot（全量）

```sql
SELECT * FROM ChinaMutualFundDescription ORDER BY F_INFO_WINDCODE
```

**存储路径**: `.data/raw/wind/cn_fund_basicinfo/all.parquet`

---

## ChinaMutualFundNAV — 基金净值

- **业务主键**: `F_INFO_WINDCODE, PRICE_DATE`
- **关键字段**: F_NAV_UNIT, F_NAV_ACCUMULATED, F_NAV_ADJFACTOR
- **分区方式**: by_year（按 PRICE_DATE 年份）

```sql
SELECT * FROM ChinaMutualFundNAV
WHERE PRICE_DATE >= '{year}0101' AND PRICE_DATE <= '{year}1231'
ORDER BY F_INFO_WINDCODE, PRICE_DATE
```

**存储路径**: `.data/raw/wind/cn_fund_nav/{year}.parquet`

---

## ChinaMutualFundStockPortfolio — 基金股票持仓

- **业务主键**: `S_INFO_WINDCODE (fund), F_PRT_ENDDATE, S_INFO_STOCKWINDCODE (stock)`
- **说明**: 双 WindCode 模式 — S_INFO_WINDCODE 为基金代码，S_INFO_STOCKWINDCODE 为持仓股票代码，两者均可直接读取
- **分区方式**: by_year（按 F_PRT_ENDDATE 年份）

```sql
SELECT * FROM ChinaMutualFundStockPortfolio
WHERE SUBSTR(F_PRT_ENDDATE, 1, 4) = '{year}'
ORDER BY S_INFO_WINDCODE, F_PRT_ENDDATE, S_INFO_STOCKWINDCODE
```

**存储路径**: `.data/raw/wind/cn_fund_stock_portfolio/{year}.parquet`

---

## ChinaMutualFundAssetPortfolio — 基金资产配置

- **业务主键**: `S_INFO_WINDCODE, F_PRT_ENDDATE`
- **分区方式**: by_year（按 F_PRT_ENDDATE 年份）

```sql
SELECT * FROM ChinaMutualFundAssetPortfolio
WHERE SUBSTR(F_PRT_ENDDATE, 1, 4) = '{year}'
ORDER BY S_INFO_WINDCODE, F_PRT_ENDDATE
```

**存储路径**: `.data/raw/wind/cn_fund_asset_portfolio/{year}.parquet`

---

## ChinaMutualFundManager — 基金经理

- **业务主键**: `F_INFO_WINDCODE, ANN_DATE`
- **分区方式**: snapshot（全量）

---

## ChinaMutualFundShare — 基金份额

- **业务主键**: `F_INFO_WINDCODE, CHANGE_DATE`
- **分区方式**: by_year

---

## ChinaMutualFundBenchMark — 基金基准

- **业务主键**: `F_INFO_WINDCODE`
- **分区方式**: snapshot（全量）

---

## ChinaMutualFundSector — 基金行业配置

- **业务主键**: `S_INFO_WINDCODE, F_PRT_ENDDATE`
- **分区方式**: by_year（按 F_PRT_ENDDATE 年份）

---

## ChinaMutualFundSectorZL — 基金行业配置（增量口径）

- **业务主键**: `S_INFO_WINDCODE, F_PRT_ENDDATE`
- **说明**: 与 `ChinaMutualFundSector` 同主题的增量/直连口径版本，使用前先确认具体更新逻辑
- **分区方式**: by_year

---

## ChinaETFPchRedmList — ETF申赎清单

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **分区方式**: by_year

---

## LOFDescription — LOF基金信息

- **业务主键**: `F_INFO_WINDCODE`
- **分区方式**: snapshot（全量）

---

## ChinaFeederFund — 联接基金

- **业务主键**: `F_INFO_WINDCODE`
- **分区方式**: snapshot（全量）

---

## ChinaFeederFundZL — 联接基金（增量口径）

- **业务主键**: `F_INFO_WINDCODE`
- **分区方式**: snapshot（全量）

---

## CFundPchRedm — 基金申赎数据

- **业务主键**: `F_INFO_WINDCODE, TRADE_DT`
- **分区方式**: by_year

---

## ChinaMFPerformance — 基金业绩

- **业务主键**: `F_INFO_WINDCODE, TRADE_DT`
- **分区方式**: by_year

---

## ChinaMFMPerformanceEvaluation — 基金业绩评价

- **业务主键**: `F_INFO_WINDCODE, TRADE_DT`
- **说明**: 更偏基金评价/评级口径，常与 `ChinaMFPerformance` 配合使用
- **分区方式**: by_year

---

## ChinaMutualFundBenchmarkEOD — 基金基准日行情

- **业务主键**: `F_INFO_WINDCODE, TRADE_DT`
- **分区方式**: by_year

---

## ChinaMutualFundIssue — 基金发行信息

- **业务主键**: `F_INFO_WINDCODE`
- **分区方式**: snapshot（全量）

---

## ChinaMutualFundTrackingIndex — 基金跟踪指数

- **业务主键**: `F_INFO_WINDCODE`
- **分区方式**: snapshot（全量）

---

## ChinaMutualFundTrackingIndexZL — 基金跟踪指数（增量口径）

- **业务主键**: `F_INFO_WINDCODE`
- **分区方式**: snapshot（全量）

---

## ChinaMutualFundTransformation — 基金转型信息

- **业务主键**: `F_INFO_WINDCODE, CHANGE_DATE`
- **分区方式**: snapshot（全量）

---

## ChinaClosedFundEODPrice — 封闭式基金日行情

- **业务主键**: `F_INFO_WINDCODE, TRADE_DT`
- **分区方式**: by_year
