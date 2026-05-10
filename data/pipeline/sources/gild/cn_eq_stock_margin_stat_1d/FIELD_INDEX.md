# FIELD_INDEX — cn_eq_stock_margin_stat_1d

数据集: 融资融券全市场日度汇总 (MT_TradingStat → 全市场 SUM/MAX 聚合)

| 字段名 | 原始列名 | 类型 | 说明 |
|--------|---------|------|------|
| trading_day | TradingDay | date | 交易日期，主键 |
| finance_value | FinanceValue | float | 融资余额(元) |
| finance_buy_value | FinanceBuyValue | float | **融资买入额(元)** [SPEC目标字段] |
| finance_refund_value | FinanceRefundValue | float | 融资偿还额(元) |
| security_volume | SecurityVolume | float | 融券余量(股) |
| security_value | SecurityValue | float | 融券余额(元) |
| security_sell_volume | SecuritySellVolume | float | 融券卖出量(股) |
| trading_value | TradingValue | float | 融资融券余额(元) |
| negotiable_mv | NegotiableMV | float | A股流通市值(万元, MAX近似) |
| turnover_value | TurnoverValue | float | A股成交金额(万元, MAX近似) |

聚合逻辑:
- SUM: finance_value, finance_buy_value, finance_refund_value, security_volume, security_value, security_sell_volume, trading_value
- MAX: negotiable_mv, turnover_value (三所数据各自独立，取最大近似全市场)
- GROUP BY: TradingDay
- WHERE: SecuMarket IN (18=北交所, 83=上交所, 90=深交所)
