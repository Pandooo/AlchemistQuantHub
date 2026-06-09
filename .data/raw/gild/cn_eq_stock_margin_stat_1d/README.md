---
matrix_schema:
  form: PENDING
  raw_structure: tv_no_symbol_axis
  matrix_conversion: blocked_until_contract_ready
  conversion_note: 全市场时间序列宽表, 只有 trading_day 时间轴, 没有资产/对象轴; 需要 TV handler 或显式伪对象口径后才能进入
    matrix。
---
# cn_eq_stock_margin_stat_1d — 融资融券全市场日度汇总 (日频)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

全市场 (沪深京三所聚合) 融资融券余额、买入额、偿还额、融券余量及流通市值等日度汇总指标。

## Matrix 转换状态

- raw 结构标签: `tv_no_symbol_axis`
- 转换状态: `blocked_until_contract_ready`
- 说明: 全市场时间序列宽表, 只有 trading_day 时间轴, 没有资产/对象轴; 需要 TV handler 或显式伪对象口径后才能进入 matrix。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | MT_TradingStat (table_id=946) |
| 导出脚本 | gild_export.py (key=margin_stat_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深京全市场聚合 (无 secu 维度) |
| 时间 | 2010-03-31 ~ 至今 (融资融券业务开通日) |
| 频率 | 日频 (每交易日 1 行) |

## 3. 数据组织形式

TV (Time x Value) — 单维时间聚合宽表, SQL 层已将三所 GROUP BY TradingDay 聚合为全市场一行。金额类用 SUM, 流通市值/成交金额用 MAX (近似)。

## 4. 主键与唯一性

业务主键: `(trading_day)` — 单列唯一。

## 5. 注意事项

1. 金额单位混合: finance_*/security_*/trading_value 为元 (int64), negotiable_mv/turnover_value 为万元 (float64)
2. negotiable_mv/turnover_value 用 MAX 跨市场近似聚合, 非 SUM, 精细分析需回原表
3. 北交所 2021-11-15 开市后才有数据, 早期仅沪深两所聚合
4. SecuritySellVolume 口径不统一: 深/北交所走公布值, 上交所走明细 SUM

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~3,901 |
| 列数 | 10 |

## 6. 字段表 (聚源 23 个有效列 → 本地 9 列 + 1 派生)

聚源 `MT_TradingStat` 字典共含 25 行, 其中 `order_id=6 (交易概况(公布值))` 与 `order_id=14 (聚源计算)` 为分组占位 (无字段名), 不计入. 有效字段 23 个; 本地导出 9 个原表字段 + 1 个 SQL 衍生 `trading_value` (实为原表已有, 走 SUM).

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | — | number(19) | 否 | ID | — | 否 (主键/系统列) |
| `InfoSource` | — | varchar2(50) | 是 | 信息来源 | — | 否 |
| `TradingDay` | `trading_day` | date | 否 | 信用交易日期 | — | ✅ 主键 |
| `SecuMarket` | — | number(10) | 否 | 证券市场 | [注1] 与 CT_SystemConst 关联, LB=201 AND DM IN (83,90,18): 18-北京证券交易所, 83-上海证券交易所, 90-深圳证券交易所 | 否 (SQL 层 SUM 后丢弃) |
| `ReportPeriod` | — | number(10) | 否 | 统计期间 | [注2] 与 CT_SystemConst 关联, LB=1074 AND DM=5: 5-日 | 否 (本表恒为日) |
| `FinanceValue` | `finance_value` | number(19,4) → int64 | 是 | 融资余额(元) | 沪深京三所 SUM 后的全市场期末未偿还融资总额 | ✅ |
| `FinanceBuyValue` | `finance_buy_value` | number(19,4) → int64 | 是 | 融资买入额(元) | **SPEC 目标字段**, 等价 Wind `S_MARGIN_PURCHWITHBORROWMONEY`; 沪深京 SUM | ✅ |
| `FinanceRefundValue` | `finance_refund_value` | number(19,4) → int64 | 是 | 融资偿还额(元) | [注3] 有公布取公布值; 未公布则等于融资融券交易明细加总后的 (前日融资余额 + 本日融资买入额 - 本日融资余额) | ✅ |
| `SecurityVolume` | `security_volume` | number(18,2) → int64 | 是 | 融券余量(股) | [注4] 有公布取公布值; 未公布则等于本日交易明细融券余量求和 | ✅ |
| `SecurityValue` | `security_value` | number(19,4) → int64 | 是 | 融券余量金额(元) | 即融券余额, 沪深京 SUM | ✅ |
| `SecuritySellVolume` | `security_sell_volume` | number(18,2) → int64 | 是 | 融券卖出量(股) | [注5] 深/北交所=公布数据; 上交所=本日交易明细融券卖出量求和 | ✅ |
| `TradingValue` | `trading_value` | number(19,4) → int64 | 是 | 融资融券余额(元) | = `finance_value` + `security_value`; 沪深京 SUM | ✅ |
| `FinaInTVRatio` | — | number(9,6) | 是 | 融资占融资融券总额比(%) | [注6] FinaInTVRatio = (融资余额 / 融资融券交易总金额) × 100 | 否 |
| `TVChangeRatio` | — | number(9,4) | 是 | 融资融券总额变动(%) | [注7] TVChangeRatio = (本日的融资融券交易总金额 / 上一日的融资融券交易总金额 − 1) × 100 | 否 |
| `TVChangeRatioHS` | — | number(9,4) | 是 | 沪深京融资融券总额变动(%) | [注8] TVChangeRatioHS = (沪深京市场本日的融资融券交易总金额 / 沪深京市场上一日的融资融券交易总金额 − 1) × 100 | 否 |
| `FinancingMargin` | — | number(18,2) | 是 | 融资余量股(股) | [注9] 同一市场下, sum(同一券的融资余额 / 当日收盘价) | 否 |
| `SecuritiesSales` | — | number(18,2) | 是 | 融券卖出额(元) | — | 否 |
| `SecuritiesRepay` | — | number(18,2) | 是 | 融券偿还额(元) | — | 否 |
| `FloatShares` | — | number(16,0) | 是 | A股流通股本(万股) | [注10] FloatShares = SUM(每只A股的最新无限售流通A股股数) | 否 |
| `NegotiableMV` | `negotiable_mv` | number(19,4) → float64 | 是 | A股流通市值(万元) | [注11] NegotiableMV = SUM(当日每只A股的行情收盘价 × 最新无限售流通A股); **本地用 MAX 跨市场近似聚合, 非 SUM** | ✅ (近似) |
| `TurnoverValue` | `turnover_value` | number(19,4) → float64 | 是 | A股成交金额(万元) | [注12] 单位: 万元; **本地用 MAX 跨市场近似聚合, 非 SUM** | ✅ (近似) |
| `UpdateTime` | — | date | 否 | 更新时间 | — | 否 |
| `JSID` | — | number(19) | 否 | JSID | — | 否 (聚源系统列) |

> 字段统计: 官方有效字段 23, 本地导出 10 (1 主键 + 9 指标), 未导出 13.
> 备注捕获: 共 12 条 [注1]~[注12] 已全部落入备注列.
