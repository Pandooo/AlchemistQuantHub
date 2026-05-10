"""cn_eq_stock_margin_stat_1d Recognizer — 融资融券全市场日度汇总数据。

数据源:
  - MT_TradingStat (table_id=946, 分类217 融资融券数据库): 融资融券交易统计

覆盖:
  - 全市场日度汇总 (SSE=83 + SZSE=90 + BSE=18, 按 TradingDay 求和)
  - 数据范围: 2010-03-31 至今 (融资融券开通日)
  - 频率: 日更新
  - ReportPeriod=5 (日频)

字段说明:
  - trading_day: 交易日期
  - finance_value: 融资余额(元) — 期末未偿还融资总额
  - finance_buy_value: 融资买入额(元) — 当日融资购买股票金额 ← SPEC 目标字段
  - finance_refund_value: 融资偿还额(元)
  - security_volume: 融券余量(股)
  - security_value: 融券余额(元)
  - security_sell_volume: 融券卖出量(股)
  - trading_value: 融资融券余额(元) = finance_value + security_value
  - negotiable_mv: A股流通市值(万元) — 按日取三所最大值近似
  - turnover_value: A股成交金额(万元) — 按日取三所最大值近似

主键: trading_day
分区: 按年 {year}.parquet
路径: .cache/gild/cn_eq_stock_margin_stat_1d/{year}.parquet

注意:
  - 数据来源为聚源 JYDB 落地 Oracle，半自动搬运模式
  - 本地不直连 Oracle，需在聚源内网执行 gild_export.py 后邮件搬运
  - SPEC 用途: multidim_timing §2.3.2.2 S_MARGIN_PURCHWITHBORROWMONEY (dim2 融资买入额)
  - 替代数据说明: iFinD EDB 有等价指标但 BFF session 需人工登录获取 M-code;
    Wind AShareMarginTrade 字段 S_MARGIN_PURCHWITHBORROWMONEY 与本数据语义完全一致

SQL设计:
  SELECT MT_TradingStat GROUP BY TradingDay
  WHERE SecuMarket IN (18, 83, 90) — 含北交所/沪深两所
  SUM 各金额字段，MAX 流通市值/成交额
"""
from __future__ import annotations

# SQL 模板 — 按年分区 (:year 参数)
SQL_MARGIN_STAT = """
SELECT
    s.TradingDay                   AS trading_day,
    SUM(s.FinanceValue)            AS finance_value,
    SUM(s.FinanceBuyValue)         AS finance_buy_value,
    SUM(s.FinanceRefundValue)      AS finance_refund_value,
    SUM(s.SecurityVolume)          AS security_volume,
    SUM(s.SecurityValue)           AS security_value,
    SUM(s.SecuritySellVolume)      AS security_sell_volume,
    SUM(s.TradingValue)            AS trading_value,
    MAX(s.NegotiableMV)            AS negotiable_mv,
    MAX(s.TurnoverValue)           AS turnover_value
FROM MT_TradingStat s
WHERE s.SecuMarket IN (18, 83, 90)
  AND EXTRACT(YEAR FROM s.TradingDay) = :year
GROUP BY s.TradingDay
ORDER BY s.TradingDay
"""

# 字段映射 (snake_case → 中文说明)
FIELD_MAPPING = {
    "trading_day": "交易日期",
    "finance_value": "融资余额(元) — 期末未偿还融资总额",
    "finance_buy_value": "融资买入额(元) — 当日融资购买股票金额 [SPEC目标字段]",
    "finance_refund_value": "融资偿还额(元)",
    "security_volume": "融券余量(股)",
    "security_value": "融券余额(元)",
    "security_sell_volume": "融券卖出量(股)",
    "trading_value": "融资融券余额(元) = finance_value + security_value",
    "negotiable_mv": "A股流通市值(万元) — 三所最大值近似",
    "turnover_value": "A股成交金额(万元) — 三所最大值近似",
}

# 数据集配置
DATASET_CONFIG = {
    "name": "cn_eq_stock_margin_stat_1d",
    "desc": "融资融券全市场日度汇总 (MT_TradingStat, 沪深北三所合并, 2010-03-31至今)",
    "type": "by_year",
    "year_start": 2010,
    "cache_path": "cn_eq_stock_margin_stat_1d/{year}",
    "primary_keys": ["trading_day"],
    "partition_col": "trading_day",
}
