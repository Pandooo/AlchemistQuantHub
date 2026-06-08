---
matrix_schema:
  ann_date_col: trade_dt
  biz_date_col: trade_dt
  symbol_col: wind_code
  form: OTV
  field_roles:
    ann_date: trade_dt
    biz_date: trade_dt
    symbol: wind_code
---

# cn_eq_stock_mktinfo_1d — A 股日行情 (Wind)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游: [[matrix/CATALOG|Matrix CATALOG]]

## 概述

- 来源表: `AShareEODPrices`
- 当前覆盖: 2026
- 主键: `(wind_code, trade_dt)`
- 主要字段: `s_dq_open`, `s_dq_close`, `s_dq_preclose`, `s_dq_volume`, `s_dq_amount`, `s_dq_avgprice`, `s_dq_adjfactor`

## 使用限制

平台 A 股日行情默认使用 [[raw/ricequant/cn_cs_quote_1d/README|RQ cn_cs_quote_1d]]。Wind 本目录仅用于严格复现或字段口径排查。

当前本地 raw 仅覆盖 2026, 不能复原 `VOLUME_MOMENTUM` 等 F2 历史 smoke。旧 WHF 的有效价格池还依赖 Wind 涨跌停、成交量和前收/开收字段日切过滤；若要复原旧因子, 需要补历史 `AShareEODPrices` 并明确旧 `ValidPricePool` 规则。

