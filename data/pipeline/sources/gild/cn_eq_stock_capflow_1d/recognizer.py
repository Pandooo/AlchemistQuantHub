"""cn_eq_stock_capflow_1d Recognizer — 个股交易资金流向日频数据。

数据源:
  - QT_TradingCapitalFlow (table_id=21, 分类 136): 股票交易资金流向

覆盖:
  - A 股全市场（沪深主板/创业板/科创板/北交所）
  - 数据范围: 2008-09-25 至今
  - 频率: 日更新

字段说明 (展宽后):
  原表按 ValueRange (1/2/3/4) 行式存储，导出时用 Oracle PIVOT 展为宽表：
    ValueRange 1 → [0, 5万) 小单
    ValueRange 2 → [5万, 30万) 中单
    ValueRange 3 → [30万, 100万) 大单
    ValueRange 4 → [100万, +∞) 超大单

  展宽后字段:
    buy_value_s / sell_value_s    小单流入/流出金额 (元)
    buy_value_m / sell_value_m    中单流入/流出金额 (元)
    buy_value_l / sell_value_l    大单流入/流出金额 (元)
    buy_value_xl / sell_value_xl  超大单流入/流出金额 (元)
    buy_volume_s / sell_volume_s  小单流入/流出量 (股)
    buy_volume_m / sell_volume_m  中单流入/流出量 (股)
    buy_volume_l / sell_volume_l  大单流入/流出量 (股)
    buy_volume_xl / sell_volume_xl 超大单流入/流出量 (股)

主键: (secu_code, trading_day)
分区: 按年 {year}.parquet
路径: .cache/gild/cn_eq_stock_capflow_1d/{year}.parquet

设计用途:
  - 个股资金流 × 指数成分权重聚合 → 指数级资金流信号 (multidim_timing dim2)
  - 超大单/大单净流入比率因子构建

注意:
  - InnerCode → SecuCode 需 JOIN SecuMain (SecuCategory=1, SecuMarket IN(83,90,81))
  - QuoteType 固定=1 (Level1 行情)，WHERE 过滤
  - 不含大宗交易资金流向
  - 北交所 (SecuMarket=81) 股票从 2021-11-15 起有数据
  - 科创板 (688xxx) 包含在 SecuMain.SecuCategory=1 中，
    QT_TradingCapitalFlow 本身不区分科创板，直接覆盖
"""
from __future__ import annotations

# SQL 模板 — 按年分区 (:year 参数)
# Oracle PIVOT 语法将 ValueRange 1/2/3/4 行展宽为列
# QuoteType=1 固定过滤 (Level1 行情)
# SecuMarket IN (83, 90, 81): 沪市(83)、深市(90)、北交所(81)
SQL_STOCK_CAPFLOW = """
SELECT
    sm.SecuCode        AS secu_code,
    sm.SecuAbbr        AS secu_abbr,
    CASE sm.SecuMarket
        WHEN 83 THEN 'SH'
        WHEN 90 THEN 'SZ'
        WHEN 81 THEN 'BJ'
        ELSE TO_CHAR(sm.SecuMarket)
    END                AS exchange,
    p.TradingDate      AS trading_day,
    p.BuyValue_1       AS buy_value_s,
    p.SellValue_1      AS sell_value_s,
    p.BuyVolume_1      AS buy_volume_s,
    p.SellVolume_1     AS sell_volume_s,
    p.BuyValue_2       AS buy_value_m,
    p.SellValue_2      AS sell_value_m,
    p.BuyVolume_2      AS buy_volume_m,
    p.SellVolume_2     AS sell_volume_m,
    p.BuyValue_3       AS buy_value_l,
    p.SellValue_3      AS sell_value_l,
    p.BuyVolume_3      AS buy_volume_l,
    p.SellVolume_3     AS sell_volume_l,
    p.BuyValue_4       AS buy_value_xl,
    p.SellValue_4      AS sell_value_xl,
    p.BuyVolume_4      AS buy_volume_xl,
    p.SellVolume_4     AS sell_volume_xl
FROM (
    SELECT
        cf.InnerCode,
        cf.TradingDate,
        SUM(CASE WHEN cf.ValueRange = 1 THEN cf.BuyValue  END) AS BuyValue_1,
        SUM(CASE WHEN cf.ValueRange = 1 THEN cf.SellValue END) AS SellValue_1,
        SUM(CASE WHEN cf.ValueRange = 1 THEN cf.BuyVolume END) AS BuyVolume_1,
        SUM(CASE WHEN cf.ValueRange = 1 THEN cf.SellVolume END) AS SellVolume_1,
        SUM(CASE WHEN cf.ValueRange = 2 THEN cf.BuyValue  END) AS BuyValue_2,
        SUM(CASE WHEN cf.ValueRange = 2 THEN cf.SellValue END) AS SellValue_2,
        SUM(CASE WHEN cf.ValueRange = 2 THEN cf.BuyVolume END) AS BuyVolume_2,
        SUM(CASE WHEN cf.ValueRange = 2 THEN cf.SellVolume END) AS SellVolume_2,
        SUM(CASE WHEN cf.ValueRange = 3 THEN cf.BuyValue  END) AS BuyValue_3,
        SUM(CASE WHEN cf.ValueRange = 3 THEN cf.SellValue END) AS SellValue_3,
        SUM(CASE WHEN cf.ValueRange = 3 THEN cf.BuyVolume END) AS BuyVolume_3,
        SUM(CASE WHEN cf.ValueRange = 3 THEN cf.SellVolume END) AS SellVolume_3,
        SUM(CASE WHEN cf.ValueRange = 4 THEN cf.BuyValue  END) AS BuyValue_4,
        SUM(CASE WHEN cf.ValueRange = 4 THEN cf.SellValue END) AS SellValue_4,
        SUM(CASE WHEN cf.ValueRange = 4 THEN cf.BuyVolume END) AS BuyVolume_4,
        SUM(CASE WHEN cf.ValueRange = 4 THEN cf.SellVolume END) AS SellVolume_4
    FROM QT_TradingCapitalFlow cf
    WHERE cf.QuoteType = 1
      AND EXTRACT(YEAR FROM cf.TradingDate) = :year
    GROUP BY cf.InnerCode, cf.TradingDate
) p
JOIN SecuMain sm ON p.InnerCode = sm.InnerCode
WHERE sm.SecuCategory = 1
  AND sm.SecuMarket IN (83, 90, 81)
ORDER BY p.TradingDate, sm.SecuCode
"""

# 字段映射 (导出名 → 中文说明)
FIELD_MAPPING = {
    "secu_code":      "证券代码 (6 位, 如 600519)",
    "secu_abbr":      "证券简称",
    "exchange":       "交易所 (SH/SZ/BJ)",
    "trading_day":    "交易日期 (主键之一)",
    "buy_value_s":    "小单流入金额(元) [单笔<5万]",
    "sell_value_s":   "小单流出金额(元)",
    "buy_volume_s":   "小单流入量(股)",
    "sell_volume_s":  "小单流出量(股)",
    "buy_value_m":    "中单流入金额(元) [单笔5~30万]",
    "sell_value_m":   "中单流出金额(元)",
    "buy_volume_m":   "中单流入量(股)",
    "sell_volume_m":  "中单流出量(股)",
    "buy_value_l":    "大单流入金额(元) [单笔30~100万]",
    "sell_value_l":   "大单流出金额(元)",
    "buy_volume_l":   "大单流入量(股)",
    "sell_volume_l":  "大单流出量(股)",
    "buy_value_xl":   "超大单流入金额(元) [单笔>=100万]",
    "sell_value_xl":  "超大单流出金额(元)",
    "buy_volume_xl":  "超大单流入量(股)",
    "sell_volume_xl": "超大单流出量(股)",
}

# 数据集配置
DATASET_CONFIG = {
    "name": "cn_eq_stock_capflow_1d",
    "desc": (
        "个股交易资金流向 (QT_TradingCapitalFlow, "
        "A股全市场沪深京, 四档分单展宽, 日频, 2008-09-25至今)"
    ),
    "type": "by_year",
    "year_start": 2008,
    "cache_path": "cn_eq_stock_capflow_1d/{year}",
    "primary_keys": ["secu_code", "trading_day"],
    "partition_col": "trading_day",
}
