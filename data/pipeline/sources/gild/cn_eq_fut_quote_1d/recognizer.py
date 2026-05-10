"""cn_eq_fut_quote_1d Recognizer — 股指期货日行情。

数据源:
  - Fut_TradingQuote (table_id=957): 金融期货每日行情
  - Fut_ContractMain (table_id=?) : 合约基本信息 (到期日/品种)

覆盖:
  - CFFEX (ExchangeCode=20):
    - IF (沪深300期货): 2010-04-16 起
    - IH (上证50期货): 2015-04-16 起
    - IC (中证500期货): 2015-04-16 起
    - IM (中证1000期货): 2022-07-22 起
  - 过滤: 仅股指期货 (OptionCode IN (46, 3145, 4978, 39144))
    - 46=上证50, 3145=沪深300, 4978=中证500, 39144=中证1000

字段说明:
  - SeriesFlag: 1=当月, 2=下月, 3=隔季, 4=下季 (股指期货特有)
  - MainContractMark: 1=主力合约 (当日持仓量最大)
  - BasisValue: 基差 = 期货收盘价 - 现货收盘价
  - BasisAnnualYield: 年化贴水率 = 基差/现货收盘价 年化后

主键: (contract_code, trade_date)
分区: 按年 {year}.parquet
路径: .cache/gild/cn_eq_fut_quote_1d/{year}.parquet

SQL设计:
  JOIN Fut_TradingQuote → Fut_ContractMain by ContractInnerCode
  JOIN SecuMain by OptionCode 获取标的指数代码
  过滤 ExchangeCode=20 (CFFEX) + OptionCode IN (46, 3145, 4978, 39144)
  remaining_term 在 Python 层由 (last_trading_date - trade_date).days 计算
"""
from __future__ import annotations

# SQL 定义
SQL_FUT_QUOTE_1D = """
SELECT
    q.TradingDay                    AS trade_date,
    q.ContractCode                  AS contract_code,
    q.ExchangeCode                  AS exchange_code,
    cst_exc.MS                      AS exchange_name,
    q.OptionCode                    AS underlying_inner_code,
    sm_ul.SecuCode                  AS underlying_code,
    sm_ul.SecuAbbr                  AS underlying_name,
    q.SeriesFlag                    AS series_flag,
    q.MainContractMark              AS main_contract_mark,
    cm.EffectiveDate                AS listing_date,
    cm.LastTradingDate              AS last_trading_date,
    cm.DeliveryDate                 AS delivery_date,
    q.PrevSettlePrice               AS prev_settle,
    q.PrevClosePrice                AS prev_close,
    q.OpenPrice                     AS open,
    q.HighPrice                     AS high,
    q.LowPrice                      AS low,
    q.ClosePrice                    AS close,
    q.SettlePrice                   AS settle,
    q.TurnoverVolume                AS volume,
    q.OpenInterest                  AS open_interest,
    q.ChangeOfOpenInterest          AS oi_change,
    q.TurnoverValue                 AS turnover,
    q.ChangeOfCTPS                  AS change_from_prev_settle,
    q.ChangePCTCTPS                 AS change_pct_from_prev_settle,
    q.BasisValue                    AS basis,
    q.BasisAnnualYield              AS basis_annual_yield
FROM Fut_TradingQuote q
LEFT JOIN Fut_ContractMain cm ON q.ContractInnerCode = cm.ContractInnerCode
LEFT JOIN CT_SystemConst cst_exc ON cst_exc.DM = q.ExchangeCode AND cst_exc.LB = 1324
LEFT JOIN SecuMain sm_ul ON sm_ul.InnerCode = q.OptionCode
WHERE q.ExchangeCode = 20
  AND q.OptionCode IN (46, 3145, 4978, 39144)
  AND EXTRACT(YEAR FROM q.TradingDay) = :year
ORDER BY q.TradingDay, q.ContractCode
"""

# 字段映射
FIELD_MAPPING = {
    "trade_date": "交易日期",
    "contract_code": "合约代码 (如 IF2410)",
    "exchange_code": "交易所代码 (20=中金所)",
    "exchange_name": "交易所名称",
    "underlying_inner_code": "标的内部编码 (46/3145/4978/39144)",
    "underlying_code": "标的指数代码 (如 000016/000300/000905/000852)",
    "underlying_name": "标的指数名称",
    "series_flag": "合约序列 (1=当月 2=下月 3=隔季 4=下季)",
    "main_contract_mark": "主力合约标志 (1=主力)",
    "listing_date": "合约上市日期",
    "last_trading_date": "最后交易日",
    "delivery_date": "交割日期",
    "prev_settle": "前结算价",
    "prev_close": "前收盘价",
    "open": "开盘价",
    "high": "最高价",
    "low": "最低价",
    "close": "收盘价",
    "settle": "结算价",
    "volume": "成交量(手)",
    "open_interest": "持仓量(手)",
    "oi_change": "持仓量变化(手)",
    "turnover": "成交金额(元)",
    "change_from_prev_settle": "收盘较前结算涨跌",
    "change_pct_from_prev_settle": "收盘较前结算涨跌幅(%)",
    "basis": "基差 (期货收盘-现货收盘)",
    "basis_annual_yield": "年化贴水率(%)",
    # 衍生字段 (Python 层计算)
    "contract_root": "合约品种代码 (IF/IH/IC/IM, 从 contract_code 提取)",
    "remaining_term": "剩余期限(日) = last_trading_date - trade_date",
}

# 标的映射 (用于 contract_root 提取后补充)
UNDERLYING_MAP = {
    "IF": {"inner_code": 3145, "index": "000300.SH", "name": "沪深300"},
    "IH": {"inner_code": 46,   "index": "000016.SH", "name": "上证50"},
    "IC": {"inner_code": 4978, "index": "000905.SH", "name": "中证500"},
    "IM": {"inner_code": 39144,"index": "000852.SH", "name": "中证1000"},
}

# 数据集配置
DATASET_CONFIG = {
    "name": "cn_eq_fut_quote_1d",
    "desc": "股指期货日行情 (Fut_TradingQuote JOIN Fut_ContractMain, CFFEX, 2010至今)",
    "type": "by_year",
    "year_start": 2010,
    "cache_path": "cn_eq_fut_quote_1d/{year}",
    "primary_keys": ["contract_code", "trade_date"],
    "partition_col": "trade_date",
    "chunksize": 200000,
}
