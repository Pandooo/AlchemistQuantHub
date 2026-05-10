"""cn_eq_stock_toplist_attach Recognizer — 境内股票交易公开营业部信息 (从表/附表)。

数据源:
  - CS_StockFluctuAttach (table_id=**待定**，用户确认存在但 gild 字典 API 枚举未命中)

状态: **PENDING — 需在聚源授权环境执行 ALL_TAB_COMMENTS 查询确认 tid 和实际字段**

背景:
  - LC_7PercentChange (主表，tid=337) 的字典备注明确提到"获取完整异动类型需关联从表使用"
  - 从表按聚源命名惯例推断为 CS_StockFluctuAttach (境内股票交易公开营业部信息)
  - 科创板对应表 LC_STIBOpTradInfoAtta (tid=2469) 结构类似
  - 主要功能: 记录同一股票同一天触发的多种异动类型 (主表 AbnormalType 仅含其一)
  - gild 在线字典 (dd.gildata.com) 搜索 + 分类树枚举均未找到该表，可能是:
    (a) 产品 103/522 下的非公开展示表，需 Oracle ALL_TAB_COMMENTS 直接查询
    (b) 仅在特定版本授权下可见的定制表

定位步骤 (在聚源授权环境执行):
  SELECT table_name, comments
  FROM all_tab_comments
  WHERE table_name LIKE 'CS_STOCK%FLUCT%'
     OR table_name LIKE 'CS_%FLUCTU%ATTACH%'
     OR comments LIKE '%境内股票交易公开营业部%'
  ORDER BY table_name;

  -- 若无结果，扩展搜索
  SELECT table_name, comments
  FROM all_tab_comments
  WHERE table_name LIKE 'LC_7PERCENT%ATTACH%'
     OR table_name LIKE 'LC_%7PERCENT%'
  AND table_name != 'LC_7PercentChange'
  ORDER BY table_name;

预期字段 (基于科创板对应表 LC_STIBOpTradInfoAtta 推断):
  - InnerCode (→ SecuCode via SecuMain)
  - TradingDay
  - TypeCode (完整异动类型, 多条)
  - AbnormalType (父记录异动类型)
  可能有:
  - TurnoverVolume / TurnoverValue (对应异动类型的成交数据)

SQL 模板 (待实际字段确认后填充):
  SELECT sm.SecuCode, sm.SecuAbbr, t.*
  FROM {actual_table_name} t
  JOIN SecuMain sm ON t.InnerCode = sm.InnerCode
  WHERE sm.SecuCategory = 1 AND sm.SecuMarket IN (83, 90, 81)
    AND EXTRACT(YEAR FROM t.TradingDay) = :year
  ORDER BY t.TradingDay, sm.SecuCode

主键: (secu_code, trading_day, type_code) — 待确认
分区: 按年 {year}.parquet
路径: .cache/gild/cn_eq_stock_toplist_attach/{year}.parquet
"""
from __future__ import annotations

# 真实表名待确认
ACTUAL_TABLE_NAME: str | None = None  # 填入后解锁 SQL

# SQL 模板 (字段待确认后更新)
SQL_TOPLIST_ATTACH: str | None = None

# 当 ACTUAL_TABLE_NAME 和字段确认后，SQL 模板示例:
SQL_TOPLIST_ATTACH_TEMPLATE = """
-- 待填入实际表名和字段 (执行 Oracle ALL_TAB_COMMENTS 查询后确认)
-- SELECT sm.SecuCode AS secu_code, sm.SecuAbbr AS secu_abbr,
--        CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' WHEN 81 THEN 'BJ' END AS exchange,
--        t.TradingDay AS trading_day,
--        t.TypeCode AS type_code,
--        t.AbnormalType AS abnormal_type,
--        -- 其余实际字段
-- FROM {ACTUAL_TABLE_NAME} t
-- JOIN SecuMain sm ON t.InnerCode = sm.InnerCode
-- WHERE sm.SecuCategory = 1 AND sm.SecuMarket IN (83, 90, 81)
--   AND EXTRACT(YEAR FROM t.TradingDay) = :year
-- ORDER BY t.TradingDay, sm.SecuCode
"""

# 数据集配置
DATASET_CONFIG = {
    "name": "cn_eq_stock_toplist_attach",
    "desc": "境内股票交易公开营业部信息-从表 (CS_StockFluctuAttach, tid 待定, 完整异动类型)",
    "type": "by_year",
    "year_start": 1997,
    "cache_path": "cn_eq_stock_toplist_attach/{year}",
    "primary_keys": ["secu_code", "trading_day", "type_code"],  # 待确认
    "partition_col": "trading_day",
    "status": "PENDING",  # 特殊标记，gild_export.py 注册时跳过
}
