"""cn_eq_opt_greeks_1d Recognizer — ETF/股指期权每日希腊字母。

数据源:
  - Opt_DailyGreeks (table_id=893): 交易所发布 Delta/Gamma/Vega/Theta/Rho
  - Opt_OptionContract (table_id=887): 合约基本信息 (行权价/到期日/标的/执行方式)

覆盖:
  - SSE ETF 期权 (ULAType=2, Exchange=83): 50ETF/300ETF/500ETF/科创板 ETF, 全 5 希腊字母
  - SZSE ETF 期权 (ULAType=2, Exchange=90): 300ETF/500ETF/创业板 ETF/深证 100ETF, 全 5 希腊字母
  - CFFEX 股指期权 (ULAType=4, Exchange=51): IO/HO/MO, 全 5 希腊字母

主键: (contract_code, trade_date)
分区: 按年 {year}.parquet
路径: .cache/gild/cn_eq_opt_greeks_1d/{year}.parquet

设计要点:
  - 独立于 cn_eq_opt_quote_1d 存储, 避免行情宽表继续膨胀 (5 列 Greeks + 元信息, ~15 列)
  - 与 cn_eq_opt_quote_1d 通过 (contract_code, trade_date) JOIN 使用
  - 源表无 ImpliedVolatility, IV 仍需 BSM 反算 (dim4_bsm.compute_iv_batch)
  - 商品期权 (ULAType=3) 源表只有 Delta 无其他希腊字母, 本数据集不覆盖
"""
from __future__ import annotations

# SQL 定义 (供 gild_export.py 调用)
SQL_OPT_GREEKS_1D = """
SELECT
    g.TradingDate                   AS trade_date,
    g.InfoPubDate                   AS info_pub_date,
    g.ContractCode                  AS contract_code,
    g.TradingCode                   AS trading_code,
    g.ContractAbbr                  AS contract_abbr,
    c.ULAType                       AS ula_type,
    cst_ula.MS                      AS ula_type_name,
    c.ContractType                  AS contract_type,
    cst_ct.MS                       AS contract_type_name,
    c.ULAInnerCode                  AS ula_inner_code,
    c.ULAName                       AS ula_name,
    CASE
        WHEN c.ULAType IN (1, 2) THEN
            CASE sm.SecuMarket WHEN 83 THEN sm.SecuCode || '.SH'
                               WHEN 90 THEN sm.SecuCode || '.SZ'
                               ELSE sm.SecuCode END
        ELSE NULL
    END                             AS ula_code,
    c.StrikePrice                   AS strike_price,
    c.ExpirationDate                AS expiration_date,
    g.Delta                         AS delta,
    g.Gamma                         AS gamma,
    g.Vega                          AS vega,
    g.Theta                         AS theta,
    g.Rho                           AS rho
FROM Opt_DailyGreeks g
JOIN Opt_OptionContract c ON g.InnerCode = c.InnerCode
LEFT JOIN CT_SystemConst cst_ula ON cst_ula.DM = c.ULAType AND cst_ula.LB = 1809
LEFT JOIN CT_SystemConst cst_ct  ON cst_ct.DM  = c.ContractType AND cst_ct.LB = 1808
LEFT JOIN SecuMain sm ON sm.InnerCode = c.ULAInnerCode
    AND c.ULAType IN (1, 2, 4)
WHERE c.ULAType IN (2, 4)
  AND c.IfReal = 1
  AND EXTRACT(YEAR FROM g.TradingDate) = :year
ORDER BY g.TradingDate, g.ContractCode
"""

# 字段映射
FIELD_MAPPING = {
    "trade_date": "交易日期",
    "info_pub_date": "信息发布日 (一般=交易日)",
    "contract_code": "合约编码 (主键, 数字内部码)",
    "trading_code": "合约交易代码 (如 10003245)",
    "contract_abbr": "合约简称 (如 50ETF购2月2700)",
    "ula_type": "标的类型 (2=ETF期权, 4=股指期权)",
    "ula_type_name": "标的类型名称",
    "contract_type": "合约种类 (2=认购, 3=认沽)",
    "contract_type_name": "合约种类名称",
    "ula_inner_code": "标的内部编码",
    "ula_name": "标的名称 (如 上证50ETF)",
    "ula_code": "标的证券代码 (含 .SH/.SZ 后缀)",
    "strike_price": "行权价格",
    "expiration_date": "到期日",
    "delta": "Delta (交易所发布, 认购正/认沽负, 范围 ~[-1, 1])",
    "gamma": "Gamma (价格敏感度, 正值)",
    "vega": "Vega (波动率敏感度, 正值)",
    "theta": "Theta (时间衰减, 一般为负)",
    "rho": "Rho (利率敏感度, 认购正认沽负)",
}

# 数据集配置
DATASET_CONFIG = {
    "name": "cn_eq_opt_greeks_1d",
    "desc": "ETF/股指期权每日希腊字母 (Opt_DailyGreeks JOIN Opt_OptionContract, Delta/Gamma/Vega/Theta/Rho, 2015至今)",
    "type": "by_year",
    "year_start": 2015,
    "cache_path": "cn_eq_opt_greeks_1d/{year}",
    "primary_keys": ["contract_code", "trade_date"],
    "partition_col": "trade_date",
    "chunksize": 500000,
}
