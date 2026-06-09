---
matrix_schema:
  ann_date_col: trade_date
  biz_date_col: trade_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: trade_date
    biz_date: trade_date
    symbol: secu_code
---

# cn_eq_etf_quote_1d — ETF 日线 (iFinD 源)

> 导航: [[raw/ifind/README|← 同花顺]] · [[raw/ifind/FIELD_INDEX|字段索引]]

## 数据源
- iFinD THS_HQ `/cmd_history_quotation`
- 拉取时间: 2026-04-24 08:52:02

## 标的
- 510050.SH (50ETF): 2015-02-09 上市 — 对应 50ETF 期权 (SSE 上证50ETF 期权)
- 510300.SH (300ETF): 2019-12-23 (上交所期权) / 同时 159919.SZ 深交所 — 对应 300ETF 期权 (沪深300 期权)
- 510500.SH (500ETF): 2022-07-22 (中证500 期权) — 对应 500ETF 期权

## 字段
- trade_date, secu_code, exchange
- open/high/low/close (人民币元, 不复权)
- volume (份额), amount (元)

## 用途
- dim4 期权 BSM IV 反算的标的现货价 (替代原 `px_000016/1000` 代理)
- 期权 moneyness (xzz = strike / spot_close) 计算

## 校验
- 2015-02-09 close=2.331, 通过期权 put-call parity 反推真实 S=2.330, 偏差 +0.04%, 对齐良好
- 旧代理 `px_000016/1000` 2024-01-02 S=2.292 vs 真实 2.330, 偏差 +1.8%, 破坏 IV 曲面 put/call 对称性
