---
matrix_schema:
  ann_date_col: trading_day
  biz_date_col: trading_day
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: trading_day
    biz_date: trading_day
    symbol: secu_code
---

# cn_eq_stock_blocktrade_1d — A 股大宗交易成交明细 (日频)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股全市场 (沪深京) 大宗交易逐笔明细, 含成交价量金额、折价率及买卖营业部信息。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_BlockTrading (table_id=3655) |
| 导出脚本 | gild_export.py (key=blocktrade_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (SH/SZ/BJ) |
| 时间 | 2002 ~ 至今 |
| 频率 | 日频 (逐笔明细, 同一股票同日可多行) |

## 3. 数据组织形式

多记录 (MRR) — 一笔大宗交易 = 一行, 同一 (secu_code, trading_day) 可出现多笔, 由 serial_number 区分。

## 5. 主键与唯一性

业务主键: `(secu_code, trading_day, serial_number)` — 抽样验证唯一。

## 6. 注意事项

1. `pre_close_discount_rate` 符号约定与口语相反 — 正值=折价, 负值=溢价
2. 早期 (2002-2007) 行数稀疏, 披露颗粒度较粗
3. `buy_sales_dept` / `sell_sales_dept` 覆盖率 95.16%, 非 100%
4. 不含协议转让 — 仅交易所撮合大宗交易
5. 本地未导出 InsertTime/UpdateTime/JSID, 无 PIT 回溯能力

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~24,109 (2024 年) |
| 列数 | 18 |

## 3. 字段表 (本地 vs 官方)

> 列顺序按本地 parquet, 备注引用 §10 [注 N]. "导出" 列指出本地是否落盘.

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuMain.SecuCode` | `secu_code` | str (varchar2(30)) | TRUE | 证券代码 | JOIN SecuMain, 仅留 SecuCategory=1 (A股) + SecuMarket∈(83,90,81) | YES |
| `SecuMain.SecuAbbr` | `secu_abbr` | str (varchar2(100)) | TRUE | 证券简称 | JOIN SecuMain | YES |
| `SecuMain.SecuMarket` (decoded) | `exchange` | str | TRUE | 交易所 | 83→SH / 90→SZ / 81→BJ / 其他→OTHER, 本地 CASE 翻译 | YES |
| `TradingDay` | `trading_day` | date (us 精度 datetime64) | FALSE | 交易日期 | 大宗交易发生日 (T0) | YES |
| `SerialNumber` | `serial_number` | int (number(10)) | FALSE | 序号 | 单日同股票多笔交易顺序号, PK 组成 | YES |
| `TradingType` | `trading_type` | int (number(10)) | FALSE | 大宗交易方式 | [注 2] 1=协议交易, 2=盘后定价交易 | YES |
| `CT_SystemConst.MS` (LB=2258) | `trading_type_name` | str | TRUE | 大宗交易方式中文 | LEFT JOIN, 派生 | YES |
| `TurnoverPrice` | `turnover_price` | float (number(19,4)) | TRUE | 成交价格 (元) | — | YES |
| `TurnoverValue` | `turnover_value` | float (number(19,4)) | TRUE | 成交金额 (元) | — | YES |
| `TurnoverVolume` | `turnover_volume` | int (number(16,0)) | TRUE | 成交量 (股) | VolumeUnit 字段固定 2=股, 故本地未导出 | YES |
| `PreCloseDiscountRate` | `pre_close_discount_rate` | float (number(19,8)) | TRUE | 相对昨收折价率 (%) | [注 3] [1-(成交价/前收盘)]*100, 负值=溢价 / 正值=折价 (注意符号与口语相反) | YES |
| `CloseDiscountRate` | `close_discount_rate` | float (number(19,8)) | TRUE | 相对收盘折价率 (%) | [注 4] [1-(成交价/当日收盘)]*100 | YES |
| `TurnoverValueRatio` | `turnover_value_ratio` | float (number(19,8)) | TRUE | 成交额占比 (%) | [注 5] 沪深 / 北交所算法不同, 见 §10 | YES |
| `BuySalesDepartment` | `buy_sales_dept` | str (varchar2(200)) | TRUE | 买入营业部 | value_rate=95.16%, 早期/部分行可能空 | YES |
| `BuyBOCode` | `buy_bo_code` | int (number(10)) | TRUE | 买入营业部编码 | [注 7] 关联 LC_InstiArchive.CompanyCode | YES |
| `SellSalesDepartment` | `sell_sales_dept` | str (varchar2(200)) | TRUE | 卖出营业部 | value_rate=95.16% | YES |
| `SalesBOCode` | `sell_bo_code` | int (number(10)) | TRUE | 卖出营业部编码 | [注 8] 列名 Sales 而非 Sell, 本地 alias 为 sell_bo_code, 关联 LC_InstiArchive.CompanyCode | YES |
| `IfExclusiveTrading` | `if_exclusive_trading` | int (number(10)) | TRUE | 是否为专场 | [注 9] 1=是, 2=否 | YES |
| `ID` | — | number(19) | FALSE | ID | 主键 ID, 业务无用 | NO |
| `InnerCode` | — | number(10) | FALSE | 证券内部编码 | [注 1] 关联 SecuMain, JOIN 后丢弃 | NO |
| `InfoSource` | — | varchar2(100) | TRUE | 信息来源 | 不导出 | NO |
| `VolumeUnit` | — | number(10) | TRUE | 成交量单位 | [注 6] 固定值 2=股, 不导出 | NO |
| `InsertTime` | — | date | FALSE | 发布时间 | 落地时间元数据, 不导出 | NO |
| `UpdateTime` | — | date | FALSE | 更新时间 | 落地时间元数据, 不导出 | NO |
| `JSID` | — | number(19) | FALSE | JSID | 聚源内部 ID, 不导出 | NO |

字段统计:
- 官方 `LC_BlockTrading` 列: **21**
- 本地落盘列: **18** (15 来自 LC_BlockTrading + 2 来自 SecuMain (SecuCode/SecuAbbr) + 1 来自 SecuMarket CASE + 1 来自 CT_SystemConst.MS, 去除官方 6 列 ID/InfoSource/VolumeUnit/InsertTime/UpdateTime/JSID 与 1 JOIN key InnerCode)
- 缺列 (官方有, 本地未导出): **7** (`ID, InnerCode, InfoSource, VolumeUnit, InsertTime, UpdateTime, JSID`)
- 派生列 (本地有, 官方 LC_BlockTrading 无, 来自 JOIN): **4** (`secu_code, secu_abbr, exchange, trading_type_name`)


## 10. 备注 (官方 [注 1] ~ [注 9])

| 编号 | 字段 | 说明 |
|---|---|---|
| 注 1 | `InnerCode` | 证券内部编码, 关联 `SecuMain.InnerCode` 取交易代码 / 简称; 本地已 JOIN 丢弃 |
| 注 2 | `TradingType` | 大宗交易方式, 关联 `CT_SystemConst.DM` (LB=2258) 取 MS 中文: 1=协议交易, 2=盘后定价交易 |
| 注 3 | `PreCloseDiscountRate` | 相对昨收折价率 (%) = [1-(大宗交易成交价/当日前收盘价)]*100; **正=折价, 负=溢价** |
| 注 4 | `CloseDiscountRate` | 相对收盘折价率 (%) = [1-(大宗交易成交价/当日收盘价)]*100 |
| 注 5 | `TurnoverValueRatio` | 成交额占比 (%): **沪深**: 单笔大宗成交额 / (当日此股票大宗成交额总和 + 当日交易所公布成交额) * 100; **北交所**: 单笔大宗成交额 / 当日交易所公布成交额 * 100 (北交所公布成交额含大宗) |
| 注 6 | `VolumeUnit` | 成交量单位, 该字段固定为 2=股票(股), 本地未导出 |
| 注 7 | `BuyBOCode` | 买入营业部编码, 关联 `LC_InstiArchive.CompanyCode` 取营业部具体信息 |
| 注 8 | `SalesBOCode` | 卖出营业部编码 (注意官方列名 Sales, 本地 alias 为 `sell_bo_code`), 关联 `LC_InstiArchive.CompanyCode` |
| 注 9 | `IfExclusiveTrading` | 是否为专场, 固定 1=是 / 2=否 |
