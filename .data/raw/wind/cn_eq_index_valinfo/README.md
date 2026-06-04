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

# cn_eq_index_valinfo — Wind 指数估值

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游: [[matrix/CATALOG|matrix catalog]]

## 数据来源

Wind 金融终端 Oracle 落地库，源表 `AIndexValuation`。

接入方式: `agent/skills/data/wind/scripts/wind_export.py --only index_all` 远端导出，邮件搬运后用 `wind_import.py` 导入。

## 目录结构

```
cn_eq_index_valinfo/
├── README.md
└── {year}.parquet
```

## 覆盖

- 分区: 按 `trade_dt` 年份，1990~2026 共 37 文件
- 日期: 1990-01-01 ~ 2026-06-02
- 行数: 29,722,942
- 指数数: 6,547 个 `wind_code`
- 主键: `(wind_code, trade_dt)`

## 关键字段

`wind_code`, `trade_dt`, `con_num`, `pe_lyr`, `pe_ttm`, `pb_lf`, `pcf_lyr`, `pcf_ttm`, `ps_lyr`, `ps_ttm`, `mv_total`, `mv_float`, `dividend_yield`, `peg_his`, `turnover`, `turnover_free`, `est_net_profit_y1`, `est_net_profit_y2`, `est_eps_y1`, `est_eps_y2`, `est_pe_y1`, `est_pe_y2`

## 已知限制

- 估值字段对不同指数族覆盖度不同，尤其市值和预测类字段需按目标 `wind_code` 检查空值率。
- raw 层不可直接供因子/策略消费，需先转 matrix。
