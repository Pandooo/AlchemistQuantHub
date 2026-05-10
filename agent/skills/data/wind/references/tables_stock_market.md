# A股行情数据表

Wind 数据库中 A 股行情相关表。日频表按年分区（by_year），以 TRADE_DT 字段切分。

---

## AShareEODPrices — A股日行情

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **关键字段**: S_DQ_PRECLOSE, S_DQ_OPEN, S_DQ_HIGH, S_DQ_LOW, S_DQ_CLOSE, S_DQ_CHANGE, S_DQ_PCTCHANGE, S_DQ_VOLUME, S_DQ_AMOUNT, S_DQ_ADJFACTOR, S_DQ_AVGPRICE, S_DQ_TRADESTATUS
- **规模参考**: 25列, ~131万行/年, ~233MB/年
- **分区方式**: by_year（按 TRADE_DT 年份）

```sql
SELECT * FROM AShareEODPrices
WHERE TRADE_DT >= '{year}0101' AND TRADE_DT <= '{year}1231'
ORDER BY S_INFO_WINDCODE, TRADE_DT
```

**存储路径**: `.data/raw/wind/cn_eq_stock_mktinfo_1d/{year}.parquet`

---

## AShareEODDerivativeIndicator — A股估值指标

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **说明**: PE/PB/市值等估值衍生指标
- **分区方式**: by_year（按 TRADE_DT 年份）

```sql
SELECT * FROM AShareEODDerivativeIndicator
WHERE TRADE_DT >= '{year}0101' AND TRADE_DT <= '{year}1231'
ORDER BY S_INFO_WINDCODE, TRADE_DT
```

**存储路径**: `.data/raw/wind/cn_eq_stock_valinfo/{year}.parquet`

---

## AShareMoneyFlow — A股资金流向

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **分区方式**: by_year（按 TRADE_DT 年份, year_range 方案）
- **数据集**: `cn_eq_stock_moneyflow_1d` (export key: `stock_moneyflow_1d`)
- **字段总数**: 约 90 列 (全字段去掉 OBJECT_ID/OPDATE/OPMODE/SEC_ID/TOT_VOLUME_BID/TOT_VOLUME_ASK)
- **数据量**: ~120万行/年 (Wind 标注 124.82万/年)
- **历史覆盖**: 15+年 (Wind 字典标注)

### 关键字段分组

| 组 | 代表字段 | 单位 | 有值率 |
|----|---------|------|--------|
| 基础买卖金额 | BUY/SELL_VALUE_{EXLARGE,LARGE,MED,SMALL}_ORDER | 万元 | 100% |
| 基础成交量 | BUY/SELL_VOLUME_{EXLARGE,LARGE,MED,SMALL}_ORDER | **手** | 99-100% |
| **主动买卖金额** (口径C) | BUY/SELL_VALUE_{EXLARGE,LARGE,MED,SMALL}_ORDER_ACT | 万元 | **~95%** |
| **主动成交量** (口径C) | BUY/SELL_VOLUME_{EXLARGE,LARGE,MED,SMALL}_ORDER_ACT | **万股** | ~95% |
| 净流入汇总 | S_MFD_INFLOW, S_MFD_INFLOWVOLUME | 万元/手 | 100% |
| 大单净流入 | S_MFD_INFLOW_LARGE_ORDER, S_MFD_INFLOWVOLUME_LARGE_ORDER | 万元/手 | 99% |
| 委托量 | TOT_VOLUME_BID, TOT_VOLUME_ASK | 手 | **0% (全空)** |

**单位陷阱**: 主动买卖量字段 (`*_ORDER_ACT`) 单位为**万股**, 基础买卖量字段单位为**手** (1万股=100手)

### 超大单 / 大单阈值定义

- 超大单 (机构): 单笔挂单 **>100万元**
- 大单 (大户): 单笔挂单 **20-100万元**
- 中单 (中户): 单笔挂单 4-20万元
- 小单 (散户): 单笔挂单 **<4万元**

### 主动 vs 被动 区分

Wind 利用 Level-2 高频行情数据计算主动/被动:
- **主动买入 (ACT_BUY)**: 以卖方报价成交的买单 (price-taking)
- **被动买入**: 以买方挂单被成交 (price-making)
- `BUY_VALUE_*_ORDER` = 主动买入 + 被动买入
- `BUY_VALUE_*_ORDER_ACT` = 仅主动买入

---

## AShareL2Indicators — A股Level-2指标

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **分区方式**: by_year（按 TRADE_DT 年份）

---

## AShareTradingSuspension — A股停牌记录

- **业务主键**: `S_INFO_WINDCODE, S_DQ_SUSPENDDATE`
- **分区方式**: snapshot（全量）

---

## AShareEXRightDividendRecord — A股除权除息记录

- **业务主键**: `S_INFO_WINDCODE, EX_DATE`
- **分区方式**: snapshot（全量）

---

## CDREODPrices — 中国CDR日行情

- **业务主键**: `S_INFO_WINDCODE, TRADE_DT`
- **关键字段**: S_DQ_OPEN, S_DQ_HIGH, S_DQ_LOW, S_DQ_CLOSE, S_DQ_VOLUME, S_DQ_AMOUNT, S_DQ_ADJFACTOR
- **说明**: 交易结构与 A 股日行情接近，但资产类别是 CDR，查询时不要直接并入 `AShareEODPrices`
- **分区方式**: by_year（按 TRADE_DT 年份）

```sql
SELECT * FROM CDREODPrices
WHERE TRADE_DT >= '{year}0101' AND TRADE_DT <= '{year}1231'
ORDER BY S_INFO_WINDCODE, TRADE_DT
```
