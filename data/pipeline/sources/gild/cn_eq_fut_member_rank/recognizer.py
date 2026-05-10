"""cn_eq_fut_member_rank Recognizer — 股指期货席位持仓排名。

数据源:
  - Fut_MemberRankByContract (table_id=959): 期货会员交易排名_按交易合约

覆盖:
  - CFFEX (ExchangeCode=20): IF/IC/IH/IM 股指期货全合约
  - IndicatorCode=3 (持买仓量) / 4 (持卖仓量)
  - ReportPeriod=5 (日频)
  - 数据范围: 2010至今

关键常量 (CT_SystemConst LB=1580):
  - 1 = 成交量统计
  - 3 = 持买仓量统计
  - 4 = 持卖仓量统计

字段说明:
  - MemberAbbr: 会员简称 (如 中信证券)
  - IndicatorVolume: 指标数量(手) — 持买/持卖仓量
  - ChangeVolume: 较上期增减量(手)
  - RankNumber: 名次 (1-20, SPEC 要求前20席)

Python 层聚合 (SPEC 对齐):
  - long_top20_sum = IndicatorCode=3 前20名 IndicatorVolume 之和
  - short_top20_sum = IndicatorCode=4 前20名 IndicatorVolume 之和
  - long_short_ratio = long_top20_sum / short_top20_sum

主键: (contract_code, trade_date, member_abbr, indicator_code)
分区: 按年 {year}.parquet
路径: .cache/gild/cn_eq_fut_member_rank/{year}.parquet

SQL设计:
  JOIN Fut_MemberRankByContract → Fut_ContractMain by ContractInnerCode
  过滤 ExchangeCode=20 + IndicatorCode IN (3, 4) + RankNumber <= 20
  JOIN SecuMain by OptionCode (Fut_TradingQuote 里的标的) 获取指数代码
"""
from __future__ import annotations

# SQL 定义
SQL_FUT_MEMBER_RANK = """
SELECT
    r.EndDate                       AS trade_date,
    r.ContractCode                  AS contract_code,
    r.ExchangeCode                  AS exchange_code,
    cst_exc.MS                      AS exchange_name,
    r.IndicatorCode                 AS indicator_code,
    r.IndicatorName                 AS indicator_name,
    r.RankNumber                    AS rank,
    r.MemberAbbr                    AS member_name,
    r.MemberCode                    AS member_code,
    r.IndicatorVolume               AS volume,
    r.ChangeVolume                  AS volume_change
FROM Fut_MemberRankByContract r
LEFT JOIN CT_SystemConst cst_exc ON cst_exc.DM = r.ExchangeCode AND cst_exc.LB = 1324
WHERE r.ExchangeCode = 20
  AND r.IndicatorCode IN (3, 4)
  AND r.ReportPeriod = 5
  AND r.RankNumber <= 20
  AND EXTRACT(YEAR FROM r.EndDate) = :year
ORDER BY r.EndDate, r.ContractCode, r.IndicatorCode, r.RankNumber
"""

# 字段映射
FIELD_MAPPING = {
    "trade_date": "交易日期",
    "contract_code": "合约代码 (如 IF2410)",
    "exchange_code": "交易所代码 (20=中金所)",
    "exchange_name": "交易所名称",
    "indicator_code": "指标代码 (3=持买仓量 4=持卖仓量)",
    "indicator_name": "指标名称",
    "rank": "名次 (1-20)",
    "member_name": "会员简称 (期货公司名称)",
    "member_code": "会员号",
    "volume": "指标数量(手) — 持买/持卖仓量",
    "volume_change": "较上期增减量(手)",
    # 衍生聚合字段 (Python 层计算)
    "contract_root": "合约品种 (IF/IH/IC/IM)",
    "long_top20_sum": "多头前20席持仓总量 (IndicatorCode=3 聚合)",
    "short_top20_sum": "空头前20席持仓总量 (IndicatorCode=4 聚合)",
    "long_short_ratio": "多空持仓比 = long_top20_sum / short_top20_sum",
}

# 数据集配置
DATASET_CONFIG = {
    "name": "cn_eq_fut_member_rank",
    "desc": "股指期货席位持仓排名 (Fut_MemberRankByContract, CFFEX, 2010至今)",
    "type": "by_year",
    "year_start": 2010,
    "cache_path": "cn_eq_fut_member_rank/{year}",
    "primary_keys": ["contract_code", "trade_date", "member_name", "indicator_code"],
    "partition_col": "trade_date",
    "chunksize": 200000,
}
