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

# cn_eq_index_wind_industries_mktinfo_1d — Wind 行业/自编指数日行情

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游: [[matrix/CATALOG|matrix catalog]]

## 数据来源

Wind 金融终端 Oracle 落地库，源表 `AIndexWindIndustriesEOD`，并 LEFT JOIN `AIndexValuation` 补充 `mv_total`。

接入方式: `agent/skills/data/wind/scripts/wind_export.py --only index_all` 远端导出，邮件搬运后用 `wind_import.py` 导入。

## 目录结构

```
cn_eq_index_wind_industries_mktinfo_1d/
├── README.md
└── {year}.parquet
```

## 覆盖

- 分区: 按 `trade_dt` 年份，1990~2026 共 37 文件
- 日期: 1990-01-04 ~ 2026-06-02
- 行数: 21,343,502
- 指数数: 5,662 个 `wind_code`
- 主键: `(wind_code, trade_dt)`

## 字段定义

字段与 [[raw/wind/cn_eq_index_mktinfo_1d/README|cn_eq_index_mktinfo_1d]] 基本一致，额外包含:

| 字段 | 类型 | 说明 |
|------|------|------|
| `mv_total` | float | 来自 `AIndexValuation` 的总市值补充字段 |

## 已知限制

- `mv_total` 是 LEFT JOIN 补充字段，对 Wind 行业/自编指数覆盖稀疏，不能作为必备非空字段。
- 旧 [[raw/wind/cn_eq_index_wanda/README|cn_eq_index_wanda]] 是本表中过滤 `881001.WI` 的 legacy 专用包。
- raw 层不可直接供因子/策略消费，需先转 matrix。
