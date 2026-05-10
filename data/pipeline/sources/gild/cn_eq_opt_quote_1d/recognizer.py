"""cn_eq_opt_quote_1d Recognizer — ETF/股指期权日行情 + 合约信息。

数据源:
  - Opt_DailyQuote (table_id=891): 日行情 + ImpliedVolatility
  - Opt_OptionContract (table_id=887): 合约基本信息 (行权价/到期日/标的/执行方式)

覆盖:
  - SSE ETF 期权: Exchange=83 (上交所), ULAType=2 (ETF期权)
    - 上证50ETF: 2015-02-09 起
    - 沪深300ETF / 中证500ETF / 科创50ETF × 2 (上交所)
  - SZSE ETF 期权: Exchange=90 (深交所), ULAType=2
    - 沪深300ETF / 中证500ETF / 创业板ETF / 深证100ETF
  - CFFEX 股指期权: Exchange=51, ULAType=4
    - 上证50 / 沪深300 (2019-12-23 起, IO) / 中证1000 (2022-07-22 起)

主键: (trading_code, trade_date)
分区: 按年 {year}.parquet
路径: .cache/gild/cn_eq_opt_quote_1d/{year}.parquet

SQL设计:
  JOIN Opt_DailyQuote → Opt_OptionContract by InnerCode
  JOIN SecuMain by ULAInnerCode 获取标的可读代码 (ETF/股指期权)
  过滤 ULAType IN (2, 4): ETF期权 + 股指期权 (排除商品期货期权)
"""
from __future__ import annotations

# SQL 定义 (供 gild_export.py 调用)
SQL_OPT_QUOTE_1D = """
SELECT
    q.TradingDate                   AS trade_date,
    c.TradingCode                   AS trading_code,
    c.ContractCode                  AS contract_code,
    c.ContractAbbr                  AS contract_abbr,
    c.Exchange                      AS exchange_code,
    cst_exc.MS                      AS exchange_name,
    c.ULAType                       AS ula_type,
    cst_ula.MS                      AS ula_type_name,
    c.ContractType                  AS contract_type,
    cst_ct.MS                       AS contract_type_name,
    c.ExerciseStyle                 AS exercise_style,
    cst_es.MS                       AS exercise_style_name,
    c.StrikePrice                   AS strike_price,
    c.ListingDate                   AS listing_date,
    c.ExpirationDate                AS expiration_date,
    c.LastTradingDate               AS last_trading_date,
    c.DelistingDate                 AS delist_date,
    c.ContractState                 AS contract_state,
    c.ULAInnerCode                  AS ula_inner_code,
    c.ULAName                       AS ula_name,
    CASE
        WHEN c.ULAType IN (1, 2) THEN
            CASE sm.SecuMarket WHEN 83 THEN sm.SecuCode || '.SH'
                               WHEN 90 THEN sm.SecuCode || '.SZ'
                               ELSE sm.SecuCode END
        ELSE NULL
    END                             AS ula_code,
    q.PrevSettlePrice               AS prev_settle,
    q.OpenPrice                     AS open,
    q.HighPrice                     AS high,
    q.LowPrice                      AS low,
    q.ClosePrice                    AS close,
    q.SettlePrice                   AS settle,
    q.Volume                        AS volume,
    q.Turnover                      AS turnover,
    q.OpenInterest                  AS open_interest,
    q.OpenInterestChange            AS oi_change,
    q.ExerciseQuantity              AS exercise_quantity,
    q.ImpliedVolatility             AS implied_volatility
FROM Opt_DailyQuote q
JOIN Opt_OptionContract c ON q.InnerCode = c.InnerCode
LEFT JOIN CT_SystemConst cst_exc ON cst_exc.DM = c.Exchange AND cst_exc.LB = 201
LEFT JOIN CT_SystemConst cst_ula ON cst_ula.DM = c.ULAType AND cst_ula.LB = 1809
LEFT JOIN CT_SystemConst cst_ct  ON cst_ct.DM  = c.ContractType AND cst_ct.LB = 1808
LEFT JOIN CT_SystemConst cst_es  ON cst_es.DM  = c.ExerciseStyle AND cst_es.LB = 1320
LEFT JOIN SecuMain sm ON sm.InnerCode = c.ULAInnerCode
    AND c.ULAType IN (1, 2, 4)
WHERE c.ULAType IN (2, 4)
  AND c.IfReal = 1
  AND EXTRACT(YEAR FROM q.TradingDate) = :year
ORDER BY q.TradingDate, c.Exchange, c.TradingCode
"""

# 字段映射: Oracle列名 → snake_case (自动to_snake_case已处理大多数)
# 此处仅记录需要人工确认的别名关系
FIELD_MAPPING = {
    "trade_date": "交易日期",
    "trading_code": "合约交易代码 (如 10003245)",
    "contract_code": "合约编码 (数字内部码)",
    "contract_abbr": "合约简称 (如 50ETF购2月2700)",
    "exchange_code": "交易所代码 (83=上交所 90=深交所 51=中金所)",
    "exchange_name": "交易所名称",
    "ula_type": "标的类型 (2=ETF期权 4=股指期权)",
    "ula_type_name": "标的类型名称",
    "contract_type": "合约种类 (2=认购 3=认沽)",
    "contract_type_name": "合约种类名称 (认购/认沽)",
    "exercise_style": "执行方式 (10=欧式 20=美式)",
    "exercise_style_name": "执行方式名称",
    "strike_price": "行权价格",
    "listing_date": "合约挂牌日期",
    "expiration_date": "到期日",
    "last_trading_date": "最后交易日",
    "delist_date": "合约摘牌日期",
    "contract_state": "合约状态 (10=交易 11=停牌 12=摘牌)",
    "ula_inner_code": "标的内部编码",
    "ula_name": "标的名称",
    "ula_code": "标的证券代码 (含.SH/.SZ 后缀, ETF期权/股指期权有值)",
    "prev_settle": "前结算价",
    "open": "开盘价",
    "high": "最高价",
    "low": "最低价",
    "close": "收盘价",
    "settle": "结算价",
    "volume": "成交量(手)",
    "turnover": "成交额(元)",
    "open_interest": "持仓量",
    "oi_change": "持仓量变化",
    "exercise_quantity": "行权量",
    "implied_volatility": "隐含波动率",
}

# 数据集配置
DATASET_CONFIG = {
    "name": "cn_eq_opt_quote_1d",
    "desc": "ETF/股指期权日行情+合约信息 (Opt_DailyQuote JOIN Opt_OptionContract, 2015至今)",
    "type": "by_year",
    "year_start": 2015,
    "cache_path": "cn_eq_opt_quote_1d/{year}",
    "primary_keys": ["trading_code", "trade_date"],
    "partition_col": "trade_date",
    "chunksize": 500000,
}
