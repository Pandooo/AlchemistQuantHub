# cn_eq_stock_capflow_1d — 字段索引

**数据源**: QT_TradingCapitalFlow (table_id=21, 分类 136)
**覆盖范围**: A 股全市场 (沪深京主板/创业板/科创板/北交所)
**数据范围**: 2008-09-25 至今
**主键**: (secu_code, trading_day)
**分区**: 按年 `{year}.parquet`
**缓存路径**: `.cache/gild/cn_eq_stock_capflow_1d/`

## 字段说明

| 字段名 | 类型 | 说明 | 备注 |
|--------|------|------|------|
| secu_code | str | 证券代码 (6 位) | SecuCode from SecuMain |
| secu_abbr | str | 证券简称 | SecuAbbr from SecuMain |
| exchange | str | 交易所 (SH/SZ/BJ) | SecuMarket 83/90/81 映射 |
| trading_day | date | 交易日期 | 主键之一 |
| buy_value_s | float | 小单流入金额 (元) | ValueRange=1, 单笔<5万 |
| sell_value_s | float | 小单流出金额 (元) | |
| buy_volume_s | float | 小单流入量 (股) | |
| sell_volume_s | float | 小单流出量 (股) | |
| buy_value_m | float | 中单流入金额 (元) | ValueRange=2, 单笔5~30万 |
| sell_value_m | float | 中单流出金额 (元) | |
| buy_volume_m | float | 中单流入量 (股) | |
| sell_volume_m | float | 中单流出量 (股) | |
| buy_value_l | float | 大单流入金额 (元) | ValueRange=3, 单笔30~100万 |
| sell_value_l | float | 大单流出金额 (元) | |
| buy_volume_l | float | 大单流入量 (股) | |
| sell_volume_l | float | 大单流出量 (股) | |
| buy_value_xl | float | 超大单流入金额 (元) | ValueRange=4, 单笔>=100万 |
| sell_value_xl | float | 超大单流出金额 (元) | |
| buy_volume_xl | float | 超大单流入量 (股) | |
| sell_volume_xl | float | 超大单流出量 (股) | |

## 分档定义

| 档次 | ValueRange | 单笔金额区间 | 缩写 |
|------|-----------|------------|------|
| 小单 | 1 | [0, 5万) | S |
| 中单 | 2 | [5万, 30万) | M |
| 大单 | 3 | [30万, 100万) | L |
| 超大单 | 4 | [100万, +∞) | XL |

## 关联说明

- 原表主键字段 `InnerCode` JOIN `SecuMain.InnerCode`
- 导出时已 JOIN，`secu_code` 为 6 位可读代码
- `QuoteType=1` (Level1 行情) 为唯一值，已在 SQL 中过滤

## 已知限制

- 仅含沪深京二级市场，**不含大宗交易**资金流
- 北交所 (BJ) 股票: 2021-11-15 北交所成立前无数据
- 科创板 (688xxx) 与主板同在 `QT_TradingCapitalFlow` 中，无需额外处理
- 2009 年以前 (2008-09-25 ~ 2008-12-31) 数据仅约 3 个月，通常从 2009 年起拉取
- 与 `Index_CapitalFlow` 相比: 无融资融券余额字段、无港通持股字段；
  融资买入/融券等字段若需要，需另拉 `LC_Margin` 等表

## 字段对照 (vs Index_CapitalFlow)

| Index_CapitalFlow 字段 | 对应 cn_eq_stock_capflow_1d 字段 | 差异说明 |
|------------------------|--------------------------------|---------|
| BuyValue_XL | buy_value_xl | 个股级别，需按权重聚合得指数值 |
| BuyValue_L | buy_value_l | 同上 |
| BuyValue_M | buy_value_m | 同上 |
| BuyValue_S | buy_value_s | 同上 |
| SellValue_XL/L/M/S | sell_value_xl/l/m/s | 同上 |
| FinanceValue | (无) | 需另拉 LC_Margin / TRD_Seclend 表 |
| HK_Holdratio | (无) | 需另拉 HK_HoldShare 等表 |
| NetBuyValue | (无，需计算) | buy_value_total - sell_value_total |
