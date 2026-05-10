"""cn_eq_stock_blocktrade_1d Recognizer — 大宗交易成交明细。

数据源:
  - LC_BlockTrading (table_id=3655, 分类 136): 大宗交易成交明细

覆盖:
  - A股全市场 (沪深京)，大宗交易逐笔明细
  - 数据范围: 2002-03-19 至今
  - 更新频率: 日更新

字段说明:
  - TradingType: 大宗交易方式 (LB=2258): 1=协议交易 2=盘后定价交易
  - PreCloseDiscountRate: 相对昨收折价率 = [1 - (成交价/前收盘)] * 100
  - CloseDiscountRate: 相对收盘折价率 = [1 - (成交价/当日收盘)] * 100
  - IfExclusiveTrading: 是否为专场 (1=是 2=否)
  - BuyBOCode / SalesBOCode: 买/卖方营业部编号 (关联 LC_InstiArchive.CompanyCode)

主键: (secu_code, trading_day, serial_number)
分区: 按年 {year}.parquet
路径: .cache/gild/cn_eq_stock_blocktrade_1d/{year}.parquet

SQL设计:
  JOIN SecuMain by InnerCode (SecuCategory=1, SecuMarket IN 83,90,81)
  LEFT JOIN CT_SystemConst for trading_type_name + if_exclusive_name
  按 TradingDay 年份分区
"""
from __future__ import annotations

SQL_BLOCKTRADE_1D = """
SELECT
    sm.SecuCode                 AS secu_code,
    sm.SecuAbbr                 AS secu_abbr,
    CASE sm.SecuMarket
        WHEN 83 THEN 'SH'
        WHEN 90 THEN 'SZ'
        WHEN 81 THEN 'BJ'
        ELSE 'OTHER'
    END                         AS exchange,
    t.TradingDay                AS trading_day,
    t.SerialNumber              AS serial_number,
    t.TradingType               AS trading_type,
    cst_type.MS                 AS trading_type_name,
    t.TurnoverPrice             AS turnover_price,
    t.TurnoverValue             AS turnover_value,
    t.TurnoverVolume            AS turnover_volume,
    t.PreCloseDiscountRate      AS pre_close_discount_rate,
    t.CloseDiscountRate         AS close_discount_rate,
    t.TurnoverValueRatio        AS turnover_value_ratio,
    t.BuySalesDepartment        AS buy_sales_dept,
    t.BuyBOCode                 AS buy_bo_code,
    t.SellSalesDepartment       AS sell_sales_dept,
    t.SalesBOCode               AS sell_bo_code,
    t.IfExclusiveTrading        AS if_exclusive_trading
FROM LC_BlockTrading t
JOIN SecuMain sm ON t.InnerCode = sm.InnerCode
LEFT JOIN CT_SystemConst cst_type
    ON cst_type.DM = t.TradingType AND cst_type.LB = 2258
WHERE sm.SecuCategory = 1
  AND sm.SecuMarket IN (83, 90, 81)
  AND EXTRACT(YEAR FROM t.TradingDay) = :year
ORDER BY t.TradingDay, sm.SecuCode, t.SerialNumber
"""

# 字段映射
FIELD_MAPPING = {
    "secu_code": "证券代码 (纯数字, 如 600519)",
    "secu_abbr": "证券简称",
    "exchange": "交易所 (SH/SZ/BJ)",
    "trading_day": "交易日期",
    "serial_number": "序号 (同一天同一股票多笔大宗交易的编号)",
    "trading_type": "大宗交易方式代码 (1=协议 2=盘后定价)",
    "trading_type_name": "大宗交易方式名称",
    "turnover_price": "成交价格(元)",
    "turnover_value": "成交金额(元)",
    "turnover_volume": "成交量(股)",
    "pre_close_discount_rate": "相对昨收折价率(%) = [1-(成交价/前收盘)]*100",
    "close_discount_rate": "相对收盘折价率(%) = [1-(成交价/当日收盘)]*100",
    "turnover_value_ratio": "成交额占比(%) = 当笔/当日大宗总额",
    "buy_sales_dept": "买入营业部名称",
    "buy_bo_code": "买入营业部编号 (关联 LC_InstiArchive.CompanyCode)",
    "sell_sales_dept": "卖出营业部名称",
    "sell_bo_code": "卖出营业部编号",
    "if_exclusive_trading": "是否为专场 (1=是 2=否)",
}

# 数据集配置
DATASET_CONFIG = {
    "name": "cn_eq_stock_blocktrade_1d",
    "desc": "大宗交易成交明细 (LC_BlockTrading, A股, 日频, 2002至今)",
    "type": "by_year",
    "year_start": 2002,
    "cache_path": "cn_eq_stock_blocktrade_1d/{year}",
    "primary_keys": ["secu_code", "trading_day", "serial_number"],
    "partition_col": "trading_day",
}
