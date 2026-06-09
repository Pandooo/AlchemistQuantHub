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

# cn_eq_stock_capflow_1d — A 股个股交易资金流向 (日频)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股个股每日按单笔成交金额分 4 档 (小/中/大/超大单) 的主买主卖金额与量, 仅含二级市场, 不含大宗交易。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | QT_TradingCapitalFlow (table_id=21) |
| 导出脚本 | gild_export.py (key=stock_capflow_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (SH/SZ/BJ) |
| 时间 | 2009 ~ 至今 (官方 2008-09-25 起) |
| 频率 | 日频 |

## 3. 数据组织形式

OTV — 每股票每交易日 1 行, 16 个分档资金流字段 (4 档 x {buy/sell} x {value/volume})。源表 4 行式 (ValueRange 1-4) 已在 SQL 端条件聚合展宽为单行。

## 4. 主键与唯一性

业务主键: `(secu_code, trading_day)` — 全局唯一。

## 5. 注意事项

1. 不含大宗交易 — 仅二级市场连续竞价 + 集合竞价资金流向
2. 北交所 2021-11-15 前无数据
3. 档位阈值: 小单 [0,5w) / 中单 [5w,30w) / 大单 [30w,100w) / 超大单 [100w,+inf)
4. dtype 不稳定 — 早期年份大单金额为 int64, 晚期因 NaN 升为 float64, 消费端按 float 处理
5. 展宽后不可逆 — 落盘后无法重构 ValueRange 原始 4 行式数据

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~1,094,627 (2024 年) |
| 列数 | 20 |

## 4. 字段定义

字典官方 11 列 (原表) → 本地 20 列 (展宽后). 字段表按 "本地视角" 排列:

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | 否 | ID | — | 否 (系统列) |
| InnerCode | (→secu_code/secu_abbr/exchange) | number(10) | 否 | 内部编码 | [注1] 与 SecuMain 关联得到证券代码 / 简称 / 交易所 | 否 (JOIN 后丢弃) |
| (SecuMain.SecuCode) | secu_code | object (str) | 否 | 证券代码 | JOIN SecuMain 取得; 沪深京 A 股 (SecuCategory=1, SecuMarket ∈ {83,90,81}) | 是 |
| (SecuMain.SecuAbbr) | secu_abbr | object (str) | 否 | 证券简称 | JOIN SecuMain 取得 | 是 |
| (SecuMain.SecuMarket) | exchange | object (str) | 否 | 交易所 | 83→SH, 90→SZ, 81→BJ | 是 |
| TradingDate | trading_day | datetime64[us] | 否 | 交易日期 | 按年分区落盘 | 是 |
| QuoteType | — | number(10) | 否 | 行情类别 | [注2] 固定 1=Level1 行情 (SQL `WHERE QuoteType=1` 过滤) | 否 (固定常量) |
| ValueRange | (→ 展宽为 _s/_m/_l/_xl) | number(10) | 否 | 单笔成交金额区间 | [注3] 1=[0,5w) 小单 / 2=[5w,30w) 中单 / 3=[30w,100w) 大单 / 4=[100w,+∞) 超大单 (单位:元) | 否 (条件聚合展宽) |
| BuyVolume (ValueRange=1) | buy_volume_s | int64 | 是 | 流入量(股) 小单 | 主动买 (外盘) | 是 |
| SellVolume (ValueRange=1) | sell_volume_s | int64 | 是 | 流出量(股) 小单 | 主动卖 (内盘) | 是 |
| BuyValue (ValueRange=1) | buy_value_s | int64/float64 | 是 | 流入金额(元) 小单 | — | 是 |
| SellValue (ValueRange=1) | sell_value_s | int64/float64 | 是 | 流出金额(元) 小单 | — | 是 |
| BuyVolume (ValueRange=2) | buy_volume_m | int64 | 是 | 流入量(股) 中单 | — | 是 |
| SellVolume (ValueRange=2) | sell_volume_m | int64 | 是 | 流出量(股) 中单 | — | 是 |
| BuyValue (ValueRange=2) | buy_value_m | int64/float64 | 是 | 流入金额(元) 中单 | — | 是 |
| SellValue (ValueRange=2) | sell_value_m | int64/float64 | 是 | 流出金额(元) 中单 | — | 是 |
| BuyVolume (ValueRange=3) | buy_volume_l | int64 | 是 | 流入量(股) 大单 | — | 是 |
| SellVolume (ValueRange=3) | sell_volume_l | int64 | 是 | 流出量(股) 大单 | — | 是 |
| BuyValue (ValueRange=3) | buy_value_l | float64 | 是 | 流入金额(元) 大单 | — | 是 |
| SellValue (ValueRange=3) | sell_value_l | float64 | 是 | 流出金额(元) 大单 | — | 是 |
| BuyVolume (ValueRange=4) | buy_volume_xl | int64/float64 | 是 | 流入量(股) 超大单 | — | 是 |
| SellVolume (ValueRange=4) | sell_volume_xl | int64/float64 | 是 | 流出量(股) 超大单 | — | 是 |
| BuyValue (ValueRange=4) | buy_value_xl | float64 | 是 | 流入金额(元) 超大单 | — | 是 |
| SellValue (ValueRange=4) | sell_value_xl | float64 | 是 | 流出金额(元) 超大单 | — | 是 |
| UpdateTime | — | date | 否 | 更新时间 | — | 否 (运维列) |
| JSID | — | number(19) | 否 | JSID | 聚源内部主键 | 否 (运维列) |

注释原文 (字典 remark):
- **[注1] InnerCode (内部编码)**: 与 "证券主表(SecuMain)" 中的 "证券内部编码(InnerCode)" 关联, 得到证券的交易代码、简称等.
- **[注2] QuoteType (行情类别)**: 该字段固定以下常量: 1-Level1 行情.
- **[注3] ValueRange (单笔成交金额区间)**: 该字段固定以下常量: 1-[0, 5w) 2-[5w, 30w) 3-[30w, 100w) 4-[100w, +∞).

档位划分 (与官方 ValueRange 严格对齐):

| 档位 (本地后缀) | ValueRange | 单笔成交额区间 (元) |
|---|---|---|
| s  小单  | 1 | [0, 50,000) |
| m  中单  | 2 | [50,000, 300,000) |
| l  大单  | 3 | [300,000, 1,000,000) |
| xl 超大单 | 4 | [1,000,000, +∞) |
