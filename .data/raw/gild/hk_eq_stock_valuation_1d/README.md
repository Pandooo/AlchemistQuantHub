---
matrix_schema:
  ann_date_col: tradingday
  biz_date_col: tradingday
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: tradingday
    biz_date: tradingday
    symbol: secucode
---

# hk_eq_stock_valuation_1d — 港股日度估值/市值/换手/波动指标

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

港股日度估值行情: PE/PB/PS/PCF/股息率 + 市值/流通市值/股本 + 年化波动率 + 换手率。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `QT_HKDailyQuoteIndex` (table_id=1079) + `HK_SecuMain` |
| 导出脚本 | gild_export.py (key=hk_valuation_1d, SQL `_sql_hk_valuation_1d`) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港交所 (港币 HKD) |
| 时间 | 2000 至今, 按年分区 (1990-1999 为空占位) |
| 频率 | 日频 (交易日) |

## 3. 数据组织形式

**OTV** — 港股 (secucode) × 交易日 × 17 项指标宽表 (PE/PB/PS/PCF + TTM 版 + 股息率 + 市值/换手/波动)。

## 4. 主键与唯一性

业务主键: `(secucode, tradingday)` — 实测无重复。

## 5. 注意事项

1. PE/PB/PS 存在极值 (新股/低流通), 使用前建议 winsorize
2. `pettm`/`peratio` 负值 = 亏损股, 部分因子需排除
3. `dividendratiofy`/`dividendratiorw` 覆盖率仅 ~44% (无分红股为 NULL)
4. `fpe` 覆盖率 63.58%
5. 多地上市标的的 `hkstkshares` 是各市场合计值
6. 币种为 HKD, 与 A 股跨市场对比需外汇折算

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 2024 年行数 | 977,071 |
| 列数 | 19 |
| 2024 年证券数 | 2,900 |

## 5. 字段定义

**官方共 29 列, 本地导出 19 列 (其中 2 列来自 JOIN HK_SecuMain), 未导出 12 列**.

| 列名(官方)        | 列名(本地)         | 类型 (官方)     | 可空 | 中文名                         | 备注                                            | 是否导出 |
|------------------|-------------------|----------------|------|-------------------------------|-----------------------------------------------|---------|
| —                | secucode          | varchar (JOIN) | N    | 证券代码                       | 来自 HK_SecuMain.SecuCode                      | ✅      |
| —                | secuabbr          | varchar (JOIN) | N    | 证券简称                       | 来自 HK_SecuMain.SecuAbbr                      | ✅      |
| ID               | —                 | number(19)     | N    | ID                            | 物理 ID, 无业务含义                            | ❌      |
| InnerCode        | —                 | number(10)     | N    | 证券内码                       | [注1] 与 HK_SecuMain.InnerCode 关联; JOIN 后丢弃 | ❌      |
| TradingDay       | tradingday        | date           | N    | 交易日                         | 本地 datetime64[us]                            | ✅      |
| ClosePrice       | closeprice        | number(19,4)   | N    | 收盘价                         | 港币                                            | ✅      |
| MinPriceChg      | —                 | number(19,4)   | Y    | 最小变动价格                   |                                                | ❌      |
| TurnoverVolume   | —                 | number(16,0)   | Y    | 成交股数(股)                  | 与 hk_eq_stock_quote_1d 重叠, 此处略           | ❌      |
| TurnoverValue    | —                 | number(19,4)   | Y    | 成交额(元)                    | 同上                                            | ❌      |
| Yvolatility      | yvolatility       | number(19,4)   | Y    | 波动率(一年)(%)              | 年化波动率                                      | ✅      |
| HKStkShares      | hkstkshares       | number(16,0)   | Y    | 港股股数(股)                  | [注2] 多地上市时为合计值; 本地 int64           | ✅      |
| LimitedShares    | —                 | number(16,0)   | Y    | 港股限售股股数(股)            | 覆盖率 1.13%, 未导出                           | ❌      |
| HKStkMV          | hkstkmv           | number(19,4)   | Y    | 港股市值(元)                  | 港币                                            | ✅      |
| NegotiableMV     | negotiablemv      | number(19,4)   | Y    | 港股流通市值(元)              | 港币                                            | ✅      |
| NotHKStkShares   | —                 | number(16,0)   | Y    | 非港股股数(股)                | 覆盖率 11.3%                                   | ❌      |
| Ashares          | —                 | number(16,0)   | Y    | A股股数(股)                   | A+H 标的; 覆盖率 4.46%                         | ❌      |
| Bshares          | —                 | number(16,0)   | Y    | B股股数(股)                   | 覆盖率 0.06%                                   | ❌      |
| TurnoverRate     | turnoverrate      | number(18,4)   | Y    | 换手率                         |                                                | ✅      |
| PERatio          | peratio           | number(18,4)   | Y    | 市盈率 (静态)                 | [注3] = 当日总市值 / 上一年度净利润            | ✅      |
| FPE              | fpe               | number(18,4)   | Y    | 动态市盈率                     | [注4] = PE/(1+EPS 增长率)                      | ✅      |
| PETTM            | pettm             | number(18,4)   | Y    | 滚动市盈率                     | [注5] = 当日总市值 / 截止当日前推一年净利润    | ✅      |
| PS               | ps                | number(18,4)   | Y    | 市销率 (静态)                 | [注6] = 当日总市值 / 上一年度主营业务收入      | ✅      |
| PSTTM            | psttm             | number(18,4)   | Y    | 滚动市销率                     |                                                | ✅      |
| PB               | pb                | number(18,4)   | Y    | 市净率                         | [注7] = 当日总市值 / 最近一份财报净资产        | ✅      |
| PCF              | pcf               | number(18,4)   | Y    | 市现率 (经营现金流, 静态)     | [注8] = 当日总市值 / 上一年度现金流量净额      | ✅      |
| PCFTTM           | pcfttm            | number(18,4)   | Y    | 滚动市现率                     | TTM 经营现金流                                  | ✅      |
| DividendRatioFY  | dividendratiofy   | number(19,4)   | Y    | 股息率 (报告期, %)            | [注9] = 上一财年股息总额 / 当日总市值 × 100    | ✅      |
| DividendRatioRW  | dividendratiorw   | number(19,4)   | Y    | 股息率 (近 12 个月, %)        | [注10] = 近 12 个月股息总额 / 当日总市值 × 100 | ✅      |
| InsertTime       | —                 | date           | Y    | 发布时间                       | 元数据, 未导出                                  | ❌      |
| UpdateTime       | —                 | date           | N    | 更新时间                       | 元数据, 未导出                                  | ❌      |
| JSID             | —                 | number(19)     | N    | JSID                          | 聚源内部 ID, 未导出                            | ❌      |
