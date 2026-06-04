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

# cn_eq_stock_price_limit — A 股个股涨跌停价

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股个股每日涨停价和跌停价 (盘前提供), 来源聚源 QT_PriceLimit (主板) + LC_STIBPriceLimit (科创板), 导出端 UNION ALL 纵向合并, 按年分区.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | QT_PriceLimit (table_id=3305) + LC_STIBPriceLimit (table_id=3599) |
| 导出脚本 | gild_export.py (key=price_limit, _sql_price_limit + _sql_stib_price_limit) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股 (含科创板 688/689), 不含北交所 |
| 时间 | 1990-12-19 至今, 科创板 2019-07-22 起 |
| 频率 | 日频 (交易日, 盘前) |

## 3. 数据组织形式

OTV (Object x Time x Value) — 长格式, 按 (secu_code, trading_day) 唯一一行, 每行 3 个数值变量 (prev_close / up_limit / down_limit). 按年分区.

## 4. 目录结构

    cn_eq_stock_price_limit/
    ├── {year}.parquet      # 1990 ~ 2027, 按 trading_day 年份分区
    ├── incr.parquet        # 增量缓冲
    └── README.md

## 5. 主键与唯一性

业务主键: `(secu_code, trading_day)`

全局唯一, 主板与科创板 UNION ALL 后无重复.

## 6. 注意事项

1. 不含北交所 (SecuMarket=81), 需另接入时增加 SQL 过滤条件
2. up_limit / down_limit 可能 NaN (主板约 1.9%, 科创板约 0.5%) — IPO 首日不设涨跌幅、重大资产重组复牌、退市整理期等场景, 消费侧不能假设非空
3. prev_close 是聚源盘前发布口径, 除权除息日为交易所除权基准价
4. 涨跌幅规则: 主板 10% (ST 5%), 科创板/创业板 20%, 北交所 30% (不在本表)
5. 2027.parquet 为空占位
6. 官方 15 列, 本地导出 6 列 (核心三价 + 主键), 未导出 BuyNumUnit / SellNumUnit / LmtOrd / MktOrd 等申报数量字段
7. incr.parquet 与年文件可能重叠, 消费侧优先读年文件
8. 不含发布时间戳 (InsertTime / UpdateTime / JSID 均未导出)
9. 科创板覆盖起始 2019-07-22, 此前无数据 (开市前)

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 (总计) | ~18M |
| 行数 (2026 截至 05-13) | 430,874 |
| 列数 | 6 (secu_code, exchange, trading_day, prev_close, up_limit, down_limit) |
| 个股数 | 5,200+ |
| 科创板 (2025) | 142,966 行 / 600 只 |

## 4. 字段定义

字典官方两表均为 15 列 (结构完全一致, 含 ID / InnerCode / TradingDay / PrevClosePrice / PriceCeiling / PriceFloor / BuyNumUnit / SellNumUnit / LmtOrdMin / LmtOrdMax / MktOrdMin / MktOrdMax / InsertTime / UpdateTime / JSID) → 本地 6 列 (核心三价 + 主键). 字段表按 "本地视角" 排列, 主板/科创板字段对齐:

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | 否 | ID | — | 否 (系统列) |
| InnerCode | (→secu_code/exchange) | number(10) | 否 | 证券内部编码 | [注1] 与 SecuMain 关联得到证券代码 / 简称 / 交易所 | 否 (JOIN 后丢弃) |
| (SecuMain.SecuCode) | secu_code | object (str) | 否 | 证券代码 | JOIN SecuMain 取得; 仅沪深 A 股 (SecuCategory=1, SecuMarket ∈ {83,90}); 含科创板 (SH-688/689, 来自 LC_STIBPriceLimit UNION) | 是 |
| (SecuMain.SecuMarket) | exchange | object (str) | 否 | 交易所 | 83→SH, 90→SZ; STIB 分支固定 'SH' | 是 |
| TradingDay | trading_day | datetime64[us] | 否 | 交易日期 | 按年分区落盘 | 是 |
| PrevClosePrice | prev_close | float64 | 是 (字典 nullable, 本地实测无 NaN) | 前收盘(元) | number(19,4); 价值率 100% | 是 |
| PriceCeiling | up_limit | float64 | 是 | 涨停价(元) | number(19,4); 主板价值率 98.14%, 科创板 99.52%; NaN 主要出现在停牌 / IPO 首日无涨跌幅限制等场景 | 是 |
| PriceFloor | down_limit | float64 | 是 | 跌停价(元) | number(19,4); 主板价值率 98.09%, 科创板 99.52% | 是 |
| BuyNumUnit | — | number(12,0) | 是 | 买入数量单位 | 主板价值率 39.23%, 科创板 99.69%; 未导出 | 否 |
| SellNumUnit | — | number(12,0) | 是 | 卖出数量单位 | 主板价值率 39.23%, 科创板 99.69%; 未导出 | 否 |
| LmtOrdMin | — | number(12,0) | 是 | 单笔限价申报下限 | 主板价值率 39.23%, 科创板 99.69%; 未导出 | 否 |
| LmtOrdMax | — | number(12,0) | 是 | 单笔限价申报上限 | 主板价值率 39.23%, 科创板 99.69%; 未导出 | 否 |
| MktOrdMin | — | number(12,0) | 是 | 单笔市价申报下限 | 主板价值率 39.23%, 科创板 99.69%; 未导出 | 否 |
| MktOrdMax | — | number(12,0) | 是 | 单笔市价申报上限 | 主板价值率 39.23%, 科创板 99.69%; 未导出 | 否 |
| InsertTime | — | date | 否 | 发布时间 | 未导出 (运维列) | 否 |
| UpdateTime | — | date | 否 | 更新时间 | 未导出 (运维列) | 否 |
| JSID | — | number(19) | 否 | JSID | 聚源内部主键, 未导出 (运维列) | 否 |

注释原文 (字典 remark):
- **[注1] InnerCode (证券内部编码)**: 与 "证券主表(SecuMain)" 中的 "证券内部编码(InnerCode)" 关联, 得到证券的交易代码、简称等.

涨跌停幅度规则 (用于反算 / 检验, 非表内字段):

- 主板 (沪深, 60xxxx/000xxx/001xxx): 10% (ST 股 5%)
- 科创板 (688xxx/689xxx) / 创业板 (300xxx/301xxx): 20%
- 北交所 (43/83/87/92 段): 30% — **本表不含北交所** (导出 SQL 仅 `SecuMarket IN (83, 90)`)
- IPO 首日 / 重大资产重组复牌等特殊场景: 上下限可能放开, 字典字段 NaN 或不受 ±X% 约束, 以表值为准
