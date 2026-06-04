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

# cn_eq_index_mktinfo_1d — Wind 普通指数日行情

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游: [[matrix/CATALOG|matrix catalog]]

## 数据来源

Wind 金融终端 Oracle 落地库，源表 `AIndexEODPrices`。

接入方式: `agent/skills/data/wind/scripts/wind_export.py --only index_all` 远端导出，邮件搬运后用 `wind_import.py` 导入。

## 目录结构

```
cn_eq_index_mktinfo_1d/
├── README.md
└── {year}.parquet
```

## 覆盖

- 分区: 按 `trade_dt` 年份，1990~2026 共 37 文件
- 日期: 1990-12-19 ~ 2026-06-02
- 行数: 23,997,126
- 指数数: 6,824 个 `wind_code`
- 主键: `(wind_code, trade_dt)`

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| `wind_code` | str | 指数 Wind 代码 |
| `trade_dt` | str | 交易日期, YYYYMMDD |
| `crncy_code` | str | 货币代码 |
| `s_dq_preclose` | float | 前收盘价 |
| `s_dq_open` | float | 开盘价 |
| `s_dq_high` | float | 最高价 |
| `s_dq_low` | float | 最低价 |
| `s_dq_close` | float | 收盘价 |
| `s_dq_change` | float | 涨跌额 |
| `s_dq_pctchange` | float | 涨跌幅 (%) |
| `s_dq_volume` | float | 成交量 |
| `s_dq_amount` | float | 成交额 |

## 已知限制

- 这是普通指数行情表，不包含 `AIndexWindIndustriesEOD` 的 Wind 行业/自编指数全量行情；后者见 [[raw/wind/cn_eq_index_wind_industries_mktinfo_1d/README|cn_eq_index_wind_industries_mktinfo_1d]]。
- raw 层不可直接供因子/策略消费，需先转 matrix。
