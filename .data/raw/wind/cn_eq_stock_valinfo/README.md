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

# cn_eq_stock_valinfo — A股估值衍生指标

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游 matrix: [[matrix/wind_cn_eq_stock_valinfo_1d_s_dq_mv|s_dq_mv]] · [[matrix/CATALOG|Matrix CATALOG]]

## 概述

- **来源**: Wind 金融终端 Oracle 落地库, 表 `AShareEODDerivativeIndicator`
- **内容**: A 股日频估值衍生指标, 含总市值、流通市值、PE/PB/PS/PCF、换手率和若干 TTM/LYR 衍生字段
- **主键**: `(wind_code, trade_dt)`
- **分区**: 按 `trade_dt` 年份分区, `.data/raw/wind/cn_eq_stock_valinfo/{year}.parquet`
- **覆盖**: 1990-12-01 至 2026-06-03, 38 个年度文件, 27,499,917 行, 5,855 个股票 Wind 代码
- **TEAM 用途**: 严格复现时用于报告 Wind 口径总市值/流通市值对齐诊断；基础消费必须先转 matrix

## 关键字段

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | S_INFO_WINDCODE | string | 股票 Wind 代码 |
| trade_dt | TRADE_DT | string | 交易日期 |
| s_val_mv | S_VAL_MV | float64 | Wind 估值市值字段 |
| s_dq_mv | S_DQ_MV | float64 | Wind 日行情总市值字段, TEAM stock hotness 口径对齐候选 |
| s_val_pe | S_VAL_PE | object | PE |
| s_val_pb_new | S_VAL_PB_NEW | object | PB |
| s_val_pe_ttm | S_VAL_PE_TTM | object | PE TTM |
| s_dq_turn | S_DQ_TURN | float64 | 换手率 |
| s_dq_freeturnover | S_DQ_FREETURNOVER | float64 | 自由流通换手率 |
| tot_shr_today | TOT_SHR_TODAY | float64 | 当日总股本 |
| float_a_shr_today | FLOAT_A_SHR_TODAY | float64 | 当日流通 A 股股本 |
| free_shares_today | FREE_SHARES_TODAY | float64 | 当日自由流通股本 |

## 使用限制

- 行情/估值类数据 `ann_date == biz_date == trade_dt`; PIT 查询仍应通过 matrix 双 index。
- Wind 个股估值不是平台默认 A 股估值源；除严格复现或字段口径对齐外, 新研究优先用 RiceQuant。
- 原始 PE/PB/PS 等若干列落盘为 object, 转 matrix 前需显式数值化并记录字段口径。
- WHF 旧 `AShareEODDerivativeIndicatorDumper` 在日更时用 `TRADE_DT = dt - 1 calendar day`, 并写到 `previous_session_label(dt)` 的文件标签。严格复现 `VOLUME_MOMENTUM`、EV 类因子或 turnover 类旧口径时, 需要先核对旧日切文件标签与当前 `trade_dt` 是否同日, 不能仅因字段同名就直接替换。
