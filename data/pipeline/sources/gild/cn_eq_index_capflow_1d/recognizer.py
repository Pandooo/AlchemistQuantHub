"""cn_eq_index_capflow_1d Recognizer — 指数资金流动日频数据。

数据源:
  - Index_CapitalFlow (table_id=4219, 分类 238): 指数资金流动表

覆盖:
  - 中证全指(000985) / 沪深300(000300) / 中证500(000905) / 中证1000(000852)
  - 数据范围: 2010-04-01 至今
  - 频率: 日更新

字段说明:
  - BuyValue_XL/L/M/S: 超大/大/中/小单买入金额 (分档定义: [0,5w)小单 [5w,30w)中单 [30w,100w)大单 [100w,+∞)超大单)
  - SellValue_XL/L/M/S: 对应各档卖出金额
  - NetBuyValue: 净流入金额 = BuyValue - SellValue
  - FinanceValue/FinanceBuyValue: 融资余额/融资买入额
  - SecurityValue: 融券余额
  - HK_Holdratio: 沪深港通持股比例 (%)
  - HK_StockChangeRD: 沪深港通持股日变动股数
  - HK_MVChangeRD: 沪深港通持股日变动市值

主键: (index_code, trading_day)
分区: 按年 {year}.parquet
路径: .cache/gild/cn_eq_index_capflow_1d/{year}.parquet

注意:
  - IndexCode 为聚源内码，须 JOIN SecuMain 获取可读代码 (SecuCategory=4)
  - 资金流向仅含沪深二级市场，不含北交所和大宗交易
  - HK_* 字段为沪深港通数据，2014-11-17 前为空

SQL设计:
  SELECT Index_CapitalFlow + JOIN SecuMain by IndexCode=InnerCode
  WHERE SecuCode IN (000985, 000300, 000905, 000852) + 年度分区
"""
from __future__ import annotations

# 目标指数 SecuCode 列表 (可配置)
TARGET_INDEX_CODES = ("000985", "000300", "000905", "000852")

# SQL 模板 — 按年分区 (:year 参数)
SQL_IDX_CAPFLOW = """
SELECT
    sm.SecuCode         AS index_code,
    sm.SecuAbbr         AS index_name,
    cf.TradingDay       AS trading_day,
    cf.BuyValue_XL      AS buy_value_xl,
    cf.SellValue_XL     AS sell_value_xl,
    cf.BuyValue_L       AS buy_value_l,
    cf.SellValue_L      AS sell_value_l,
    cf.BuyValue_M       AS buy_value_m,
    cf.SellValue_M      AS sell_value_m,
    cf.BuyValue_S       AS buy_value_s,
    cf.SellValue_S      AS sell_value_s,
    cf.BuyValue         AS buy_value_total,
    cf.SellValue        AS sell_value_total,
    cf.NetBuyValue      AS net_buy_value,
    cf.NetBuyVolume     AS net_buy_volume,
    cf.FinanceValue     AS finance_value,
    cf.FinanceBuyValue  AS finance_buy_value,
    cf.FinanceRefundValue AS finance_refund_value,
    cf.SecurityValue    AS security_value,
    cf.HK_Holdratio     AS hk_holdratio,
    cf.HK_StockChangeRD AS hk_stock_change_rd,
    cf.HK_MVChangeRD    AS hk_mv_change_rd
FROM Index_CapitalFlow cf
JOIN SecuMain sm ON cf.IndexCode = sm.InnerCode
WHERE sm.SecuCategory = 4
  AND sm.SecuCode IN ('000985', '000300', '000905', '000852')
  AND EXTRACT(YEAR FROM cf.TradingDay) = :year
ORDER BY cf.TradingDay, sm.SecuCode
"""

# 字段映射 (snake_case → 中文说明)
FIELD_MAPPING = {
    "index_code": "指数代码 (如 000985)",
    "index_name": "指数简称",
    "trading_day": "交易日期",
    "buy_value_xl": "超大单买入金额(元) [单笔>=100万]",
    "sell_value_xl": "超大单卖出金额(元)",
    "buy_value_l": "大单买入金额(元) [单笔30~100万]",
    "sell_value_l": "大单卖出金额(元)",
    "buy_value_m": "中单买入金额(元) [单笔5~30万]",
    "sell_value_m": "中单卖出金额(元)",
    "buy_value_s": "小单买入金额(元) [单笔<5万]",
    "sell_value_s": "小单卖出金额(元)",
    "buy_value_total": "总流入金额(元)",
    "sell_value_total": "总流出金额(元)",
    "net_buy_value": "净流入金额(元) = 总流入 - 总流出",
    "net_buy_volume": "净流入量(股)",
    "finance_value": "融资余额(元)",
    "finance_buy_value": "融资买入额(元)",
    "finance_refund_value": "融资偿还额(元)",
    "security_value": "融券余额(元)",
    "hk_holdratio": "沪深港通持股比例(%) — 2014-11-17 前为空",
    "hk_stock_change_rd": "沪深港通持股日变动股数 — 2014-11-17 前为空",
    "hk_mv_change_rd": "沪深港通持股日变动市值(元) — 2014-11-17 前为空",
}

# 数据集配置
DATASET_CONFIG = {
    "name": "cn_eq_index_capflow_1d",
    "desc": "指数资金流动 (Index_CapitalFlow, 沪深300/500/1000/全指, 日频, 2010至今)",
    "type": "by_year",
    "year_start": 2010,
    "cache_path": "cn_eq_index_capflow_1d/{year}",
    "primary_keys": ["index_code", "trading_day"],
    "partition_col": "trading_day",
}
