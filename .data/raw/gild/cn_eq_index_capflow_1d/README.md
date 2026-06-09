---
matrix_schema:
  ann_date_col: trading_day
  biz_date_col: trading_day
  symbol_col: index_code
  form: OTV
  field_roles:
    ann_date: trading_day
    biz_date: trading_day
    symbol: index_code
---

# cn_eq_index_capflow_1d — 指数资金流向 (日频)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

指数维度的每日资金流向 (分档买卖金额)、融资融券余额/买入/偿还、港股通持股比例与日变动。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | Index_CapitalFlow (table_id=4219) |
| 导出脚本 | gild_export.py (key=idx_capflow) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 指定 5 个指数 (000985/000300/000905/000852/000688) |
| 时间 | 官方 2010-04 起, 本地 2024-11-11 起 (历史回填空白) |
| 频率 | 日频 |

## 3. 数据组织形式

OTV (指数 x 交易日 x 22 个指标列) — 资金流分档买卖 + 融资融券 + 港股通。每个指数每交易日一行。

## 5. 主键与唯一性

业务主键: `(index_code, trading_day)` — 每指数每交易日一行。

## 6. 注意事项

1. 历史深度浅 — 本地仅 2024-11 起, 长历史回测需补跑 gild_export.py --year-start 2010
2. 不含北交所 — 仅沪深二级市场, 不含大宗交易
3. HK_StockChangeRD / HK_MVChangeRD 本地 100% 空 (疑似上游断更)
4. HK_Holdratio 高空率 (~97-98%), 仅港股通标的指数 (000300/000905) 有值
5. 档位划分: 小单 [0,5w) / 中单 [5w,30w) / 大单 [30w,100w) / 超大单 [100w,+inf)

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~1,810 (2024-2026 三年合计) |
| 列数 | 22 |

## 字段定义

官方 `Index_CapitalFlow` 共 **39 列** + JOIN `SecuMain` 取 `SecuCode` / `SecuAbbr` = 共 41 个候选列; 本地导出 22 列 (主键 + 资金流分档买卖金额 + 融资融券 + 港股通)。

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuMain.SecuCode` | `index_code` | str (varchar) | N | 指数代码 | JOIN SecuMain (SecuCategory=4) 取证券代码, 如 `000300` 沪深300 / `000905` 中证500 / `000852` 中证1000 / `000985` 中证全指 / `000688` 科创50 | 是 |
| `SecuMain.SecuAbbr` | `index_name` | str | N | 指数简称 | JOIN SecuMain 取证券简称 | 是 |
| `ID` | — | number(19) | N | ID | 行主键 (聚源内部) | 否 |
| `IndexCode` | (→`index_code`) | number(10) | N | 指数内码 | [注1] 指数内码 (IndexCode): 与"证券主表(SecuMain)"中的"证券内部编码(InnerCode)"关联, 得到指数的代码、简称等 — 已在 SQL 内 JOIN 替换为 SecuCode | 否 (替换) |
| `TradingDay` | `trading_day` | datetime64[us] (date) | N | 交易日期 | — | 是 |
| `FinanceValue` | `finance_value` | float64 (number(19,4)) | Y | 融资余额(元) | value_rate=96.18 | 是 |
| `FinanceBuyValue` | `finance_buy_value` | float64 | Y | 融资买入额(元) | value_rate=96.18 | 是 |
| `FinanceRefundValue` | `finance_refund_value` | float64 | Y | 融资偿还额(元) | value_rate=96.18 | 是 |
| `SecurityVolume` | — | number(18,2) | Y | 融券余量(股) | value_rate=96.18 | 否 |
| `SecuritySellVolume` | — | number(18,2) | Y | 融券卖出量(股) | value_rate=96.18 | 否 |
| `SecurityRefundVolume` | — | number(18,2) | Y | 融券偿还量(股) | value_rate=96.18 | 否 |
| `SecurityValue` | `security_value` | float64 | Y | 融券余额(元) | value_rate=96.18 — 注意: 本地列名 `security_value` 对应官方 "融券余额(元)", **不是融券净卖出额** (旧 README 描述误为"融券净卖出额"), 已更正 | 是 |
| `TradingValue` | — | number(19,4) | Y | 融资融券余额(元) | = FinanceValue + SecurityValue | 否 |
| `BuyValue` | `buy_value_total` | float64 | Y | 总流入金额(元) | value_rate=95.92, 旧 README 称"总买入金额" | 是 |
| `SellValue` | `sell_value_total` | float64 | Y | 总流出金额(元) | value_rate=95.92, 旧 README 称"总卖出金额" | 是 |
| `BuyVolume` | — | number(19,0) | Y | 总流入量(股) | value_rate=95.92 | 否 |
| `SellVolume` | — | number(19,0) | Y | 总流出量(股) | value_rate=95.92 | 否 |
| `NetBuyValue` | `net_buy_value` | float64 | Y | 净流入金额(元) | = BuyValue - SellValue | 是 |
| `NetBuyVolume` | `net_buy_volume` | int64 (number(19,0)) | Y | 净流入量(股) | = BuyVolume - SellVolume | 是 |
| `BuyValue_XL` | `buy_value_xl` | float64 | Y | 流入金额(超大单) | [注2] 小单/中单/大单/超大单: 按照个股单笔成交金额区间划分, [0, 5w)=小单, [5w, 30w)=中单, [30w, 100w)=大单, [100w, +∞)=超大单 | 是 |
| `SellValue_XL` | `sell_value_xl` | float64 | Y | 流出金额(超大单) | 见 [注2] | 是 |
| `BuyVolume_XL` | — | number(19,0) | Y | 流入量(超大单) | 见 [注2] | 否 |
| `SellVolume_XL` | — | number(19,0) | Y | 流出量(超大单) | 见 [注2] | 否 |
| `BuyValue_L` | `buy_value_l` | float64 | Y | 流入金额(大单) | 见 [注2] | 是 |
| `SellValue_L` | `sell_value_l` | float64 | Y | 流出金额(大单) | 见 [注2] | 是 |
| `BuyVolume_L` | — | number(19,0) | Y | 流入量(大单) | 见 [注2] | 否 |
| `SellVolume_L` | — | number(19,0) | Y | 流出量(大单) | 见 [注2] | 否 |
| `BuyValue_M` | `buy_value_m` | float64 | Y | 流入金额(中单) | 见 [注2] | 是 |
| `SellValue_M` | `sell_value_m` | float64 | Y | 流出金额(中单) | 见 [注2] | 是 |
| `BuyVolume_M` | — | number(19,0) | Y | 流入量(中单) | 见 [注2] | 否 |
| `SellVolume_M` | — | number(19,0) | Y | 流出量(中单) | 见 [注2] | 否 |
| `BuyValue_S` | `buy_value_s` | float64 | Y | 流入金额(小单) | 见 [注2] | 是 |
| `SellValue_S` | `sell_value_s` | float64 | Y | 流出金额(小单) | 见 [注2] | 是 |
| `BuyVolume_S` | — | number(19,0) | Y | 流入量(小单) | 见 [注2] | 否 |
| `SellVolume_S` | — | number(19,0) | Y | 流出量(小单) | 见 [注2] | 否 |
| `HK_Holdratio` | `hk_holdratio` | float64 (number(18,6)) | Y | 沪深港通持股比例(%) | [注3] HK_Holdratio = 100 * Σ(沪深港通持股占已发行股份百分比 * AB股流通市值) / ΣAB股流通市值 — value_rate=56.58, 仅 港股通标的指数 (沪深300/中证500) 有值 | 是 |
| `HK_StockChangeRD` | `hk_stock_change_rd` | object (number(19,2)) | Y | 沪深港通持股日变动股数(股) | [注4] HK_StockChangeRD = Σ(沪深港通持股量 - 前一交易日沪深港通持股量) — value_rate=53.01, **本地实测 100% 空** (2024-11 起所有行为 None, 疑似上游字段断更) | 是 (空) |
| `HK_MVChangeRD` | `hk_mv_change_rd` | object (number(19,2)) | Y | 沪深港通持股日变动市值(元) | [注5] HK_MVChangeRD = Σ沪深港通持股日变动股数 * 成份成交均价 = Σ((沪深港通持股量 - 前一交易日沪深港通持股量) * (成份成交金额 / 成交量)) — value_rate=52.98, **本地实测 100% 空** | 是 (空) |
| `InsertTime` | — | date | N | 发布时间 | — | 否 |
| `UpdateTime` | — | date | N | 更新时间 | — | 否 |
| `JSID` | — | number(19) | N | JSID | 聚源内部主键 | 否 |

## 备注汇总

- **[注1] IndexCode**: 与 `SecuMain.InnerCode` 关联, 得到指数的代码、简称等。本地 SQL 已直接 JOIN SecuMain 输出 SecuCode/SecuAbbr, 用户无需再 JOIN。
- **[注2] BuyValue_XL/L/M/S 分档定义**: 按个股单笔成交金额区间划分, `[0, 5w)`=小单, `[5w, 30w)`=中单, `[30w, 100w)`=大单, `[100w, +∞)`=超大单。指数级是其成份股分档之和。
- **[注3] HK_Holdratio 公式**: `100 * Σ(沪深港通持股占已发行股份百分比 × AB股流通市值) / ΣAB股流通市值`, 按成份股流通市值加权。
- **[注4] HK_StockChangeRD 公式**: `Σ(沪深港通持股量 - 前一交易日沪深港通持股量)`, 成份股日变动股数求和。
- **[注5] HK_MVChangeRD 公式**: `Σ沪深港通持股日变动股数 × 成份成交均价 = Σ((沪深港通持股量 - 前一交易日沪深港通持股量) × (成份成交金额 / 成交量))`。
