# 内部自建数据库 (MKT) 字段索引

> 导航: [[raw/mkt/README|← MKT]]

> MKT 为内部自建 Oracle 落地库，汇集多源数据，由人工搬运并转存为 parquet。

## cn_eq_barra_cne5/rsk — Barra CNE5 风险因子暴露+风险项

缓存: `.cache/mkt/cn_eq_barra_cne5/rsk/{year}.parquet`
来源: MKT.T_BARRA_CNE5S_LOCALID_RSK (Oracle)
主键: `(trade_code, trade_date, estu)`
搬运: `scripts/mkt_barra_cne5_export.py --only rsk`

| 列名 | 原始字段 | 类型 | 说明 |
|------|---------|------|------|
| trade_date | V_DATE | datetime | 交易日 |
| barrid | BARRID | string | Barra 内部 ID |
| sed_cus | SED_CUS | string | SEDOL / CUSIP 备用 ID |
| locid | LOCID | string | 本地交易所 ID |
| name | NAME | string | 证券简称 |
| hbeta | HBETA | float64 | 历史 Beta |
| pbeta | PBETA | float64 | 预测 Beta |
| srisk | SRISK | float64 | 特质风险 (Specific Risk) |
| trisk | TRISK | float64 | 总风险 (Total Risk) |
| country | COUNTRY | float64 | 国家因子暴露 |
| beta | BETA | float64 | 风格因子: Beta |
| momentum | MOMENTUM | float64 | 风格因子: Momentum |
| size | SIZE_ | float64 | 风格因子: Size (SIZE_ 为 Oracle 保留字规避) |
| earnyild | EARNYILD | float64 | 风格因子: Earnings Yield |
| resvol | RESVOL | float64 | 风格因子: Residual Volatility |
| growth | GROWTH | float64 | 风格因子: Growth |
| btop | BTOP | float64 | 风格因子: Book-to-Price |
| leverage | LEVERAGE | float64 | 风格因子: Leverage |
| liquidty | LIQUIDTY | float64 | 风格因子: Liquidity |
| sizenl | SIZENL | float64 | 风格因子: Non-Linear Size |
| indname | INDNAME | string | 行业名称 |
| ind | IND | float64 | 行业因子编号 |
| price | PRICE | float64 | 当日价格 |
| capitalization | CAPITALIZATION | float64 | 总市值 (本币单位) |
| yld | YLD | float64 | 股息率 |
| estu | ESTU | float64 | Estimation Universe 标识 (主键组成) |
| isocurr | ISOCURR | string | 本位币 ISO 代码 |
| intra_month_addition | INTRA_MONTH_ADDITION | float64 | 月内新增标识 |
| trade_code | V_ZQDM | string | A 股代码 (如 000001.SZ) |

---

## [[raw/mkt/cn_eq_stock_forecast/README|cn_eq_stock_forecast]] — 朝阳永续 TTM 滚动一致预期

缓存: `.data/raw/mkt/cn_eq_stock_forecast/{year}.parquet`
来源: MKT.CN_EQ_STOCK_FORECAST (Oracle)
主键: `(trade_code, trade_date)`
搬运: `agent/skills/data/mkt/scripts/mkt_import.py` 导入远端增量包

| 列名 | 原始字段 | 类型 | 说明 |
|------|---------|------|------|
| trade_code | TRADE_CODE | string | A 股代码 (如 000001.SZ) |
| sec_name | SEC_NAME | string | 证券简称 |
| trade_date | DT | datetime | 一致预期统计日期 |
| con_or_roll | CON_OR_ROLL | float64 | TTM 滚动一致预期营业收入 |
| con_np_roll | CON_NP_ROLL | float64 | TTM 滚动一致预期净利润 |
| con_eps_roll | CON_EPS_ROLL | float64 | TTM 滚动一致预期 EPS |
| con_na_roll | CON_NA_ROLL | float64 | TTM 滚动一致预期净资产 |
| con_pb_roll | CON_PB_ROLL | float64 | TTM 滚动一致预期 PB |
| con_ps_roll | CON_PS_ROLL | float64 | TTM 滚动一致预期 PS |
| con_pe_roll | CON_PE_ROLL | float64 | TTM 滚动一致预期 PE |
| con_peg_roll | CON_PEG_ROLL | float64 | TTM 滚动一致预期 PEG |
| con_roe_roll | CON_ROE_ROLL | float64 | TTM 滚动一致预期 ROE |
| con_npcgrate_2y_roll | CON_NPCGRATE_2Y_ROLL | float64 | TTM 滚动一致预期两年净利润复合增速 |
| con_or_yoy_roll | CON_OR_YOY_ROLL | float64 | TTM 滚动一致预期营业收入同比 |
| con_np_yoy_roll | CON_NP_YOY_ROLL | float64 | TTM 滚动一致预期净利润同比 |

---

## cn_eq_barra_cne5/dret — Barra CNE5 每日个股因子收益 ⚠️ **已弃用**

缓存: ~~`.cache/mkt/cn_eq_barra_cne5/dret/{year}.parquet`~~ (已删除, 2026-04-21)
来源: MKT.T_BARRA_CNE5_LOCALID_DRET (Oracle)
主键: `(trade_code, trade_date)` (DDL 无 PK, 索引 v_date+v_zqdm)
搬运: ~~`scripts/mkt_barra_cne5_export.py --only dret`~~

**状态**: 源端表仅 2000~2001 两年有数据, 2002+ 无记录, 已确认无法用于日收益归因, 本地残余已删除. 字段定义保留如下仅作为 schema 参考, 未来若源端补齐数据再恢复。

| 列名 | 原始字段 | 类型 | 说明 |
|------|---------|------|------|
| trade_date | V_DATE | datetime | 交易日 |
| barrid | BARRID | string | Barra 内部 ID |
| sed_cus | SED_CUS | string | SEDOL / CUSIP 备用 ID |
| locid | LOCID | string | 本地交易所 ID |
| name | NAME | string | 证券简称 |
| return | RETURN | float64 | 日收益 (原始 VARCHAR, 导入时转 float) |
| trade_code | V_ZQDM | string | A 股代码 |
