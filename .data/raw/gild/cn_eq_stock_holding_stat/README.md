---
matrix_schema:
  ann_date_col: ann_date
  biz_date_col: enddate
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: ann_date
    biz_date: enddate
    symbol: secu_code
---

# cn_eq_stock_holding_stat — A 股股东持股统计

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

## 数据来源

- 来源表: `LC_StockHoldingSt`
- 导出入口: `/auto-data:gild` 的 `stock_holding_stat`
- 本地路径: `.data/raw/gild/cn_eq_stock_holding_stat/{year}.parquet`
- 覆盖范围: 1991-2026 年度分区，933,346 行，4,927 只股票
- 统计截止日: `enddate` 覆盖 1991-12-31 至 2026-03-31
- 可见日: `ann_date = COALESCE(InsertTime, StatDate, UpdateTime, EndDate)`，覆盖 2022-04-21 至 2026-06-03

## 字段与主键

主键: `(secu_code, enddate, ann_date, source_table, source_jsid)`

核心字段:

| 列名 | 类型 | 说明 |
|------|------|------|
| secu_code | str | A 股证券代码，6 位数字 |
| exchange | str | 交易所，SH/SZ |
| ann_date | datetime | 构造 PIT 可见日 |
| source_jsid | int | 聚源源表 JSID |
| source_table | str | 来源表名，当前全为 LC_StockHoldingSt |
| enddate | date | 统计截止日 / 报告期 |
| qfiiholdingst | float | QFII 持股数量 T 口径 |
| fundsholdingst | float | 基金持股数量 T 口径 |
| institutionsholdingst | float | 机构持股数量 T 口径 |
| updatetime / inserttime / statdate | datetime | 聚源更新时间 / 入库时间 / 统计日期 |

## 使用限制

- 当前授权库查询 `LC_STIBStockHoldingSt` 返回 ORA-00942，因此本数据集是 `LC_StockHoldingSt` 主表-only。688/689 科创板覆盖不完整，不能据此判断科创板 QFII 持股真实为空。
- `qfiiholdingst` 是聚源机构持股统计字段，不是逐持有人明细二次聚合结果。
- 旧版因子名 `QFII_MKTCAP` 写作持仓金额，但旧实现只聚合 `quantity`，未乘价格；该 raw 只提供后续构建所需的供应商统计字段，不在 raw 层实现因子逻辑。
