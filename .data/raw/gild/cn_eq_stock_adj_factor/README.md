---
matrix_schema:
  ann_date_col: ex_divi_date
  biz_date_col: ex_divi_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: ex_divi_date
    biz_date: ex_divi_date
    symbol: secu_code
---

# cn_eq_stock_adj_factor — A 股股票复权因子 (稀疏除权日表)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股因除权除息行为产生的比例复权因子原始记录, 仅在除权除息日有记录 (稀疏快照). 来源聚源 QT_StockAdjustFactor (主板) + LC_STIBAdjustingFactor (科创板), 纵向合并为单一 all.parquet.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | QT_StockAdjustFactor (table_id=2627) + LC_STIBAdjustingFactor (table_id=2457) |
| 导出脚本 | gild_export.py (key=stock_adj_factor) + gild_starboard_backfill.py (STIB 补拉) + gild_starboard_merge.py (合并) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股 (含科创板), SecuCategory=1, SecuMarket IN (83, 90) |
| 时间 | 主板 1991-02-26 至今, 科创板 2020-05-07 至今 |
| 频率 | 事件触发 (仅除权除息日有记录, 非日频) |

## 3. 数据组织形式

OTV (Object x Time x Value), 稀疏除权日表 — Object=secu_code, Time=ex_divi_date (除权除息日, 非交易日历), Value=adj_factor. 与 cn_eq_stock_quote_1d 中已日频填充的 adj_factor 列不同, 本表只在除权事件日存在记录.

## 4. 目录结构

    cn_eq_stock_adj_factor/
    ├── all.parquet         # 全量快照, 主板 + 科创板纵向合并
    └── README.md

## 5. 主键与唯一性

业务主键: `(secu_code, ex_divi_date)`

实测 0 重复, 单只证券在某一除权除息日只有一条记录.

## 6. 注意事项

1. 稀疏快照, 非日频 — 不可直接 reindex 到交易日历, 需 forward-fill; 日频连续复权因子见 cn_eq_stock_quote_1d.adj_factor 列
2. 主板/科创板口径差异: 主板 AdjustingFactor = 比例复权因子, 科创板同名字段 = 精确复权因子 (含 AdjustingConst 常数项); 严格对齐主板应改取 RatioAdjustingFactor, 当前未做
3. 未导出科创板独有 4 列: AdjustingConst / RatioAdjustingFactor / AccuCashDivi / AccuBonusShareRatio
4. 不含 B 股 / 港股 / 北交所
5. adj_factor 区间 1.0 ~ 10,765.19, 首条记录通常为 1.0 (基准)
6. 后复权价 = 原始价 x adj_factor; 算法: E_t = X_0 * X_1 * ... * X_t, X_0=1, X_t=ClosePrice(t-1)/PrevClosePrice(t)
7. 官方 unique_key_raw 字段为空, 主键约束未在字典内声明, 但实测无重复
8. UpdateTime / InsertTime / JSID 未导出, 如需做 PIT 切片需扩展 SQL
9. 量化回测优先消费 cn_eq_stock_quote_1d.adj_factor (已填充); 本表保留作审计/派息事件研究的事实源

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 55,346 (SZ 29,627 + SH 25,719) |
| 列数 | 4 (secu_code, exchange, ex_divi_date, adj_factor) |
| 覆盖股票 | 5,397 只 (含科创板 536 只 / 2,141 行) |
| adj_factor 区间 | 1.0 ~ 10,765.19, 中位数 ~2.49 |
| 时间跨度 | 1991-02-26 ~ 2026-05-19 |

## 字段定义

### `QT_StockAdjustFactor` (主板, 官方 7 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | NOT NULL | ID | 主键 | 否 |
| InnerCode | (JOIN SecuMain → secu_code, exchange) | number(10) | NOT NULL | 证券内部编码 | [注1] 关联 SecuMain.InnerCode 得到证券代码 / 简称 | 否 (转换后导出) |
| ExDiviDate | ex_divi_date | date | NOT NULL | 除权除息日 | — | 是 |
| AdjustingFactor | adj_factor | number(19,6) | NOT NULL | 比例复权因子 | — | 是 |
| UpdateTime | — | date | NOT NULL | 更新时间 | 库内行更新时间, 非业务字段 | 否 |
| InsertTime | — | date | NOT NULL | 发布时间 | 库内行插入时间, 非业务字段 | 否 |
| JSID | — | number(19) | NOT NULL | JSID | 聚源内部序号 | 否 |

### `LC_STIBAdjustingFactor` (科创板, 官方 11 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | NOT NULL | ID | 主键 | 否 |
| InnerCode | (JOIN SecuMain → secu_code, 固定 exchange='SH') | number(10) | NOT NULL | 证券内部编码 | [注1] 关联 SecuMain.InnerCode | 否 (转换后导出) |
| ExDiviDate | ex_divi_date | date | NOT NULL | 除权除息日 | — | 是 |
| AdjustingFactor | adj_factor | number(19,6) | NOT NULL | **精确**复权因子 | ⚠ 字段语义与主板差异: 主板 AdjustingFactor 为"比例", 科创板同列名为"精确" | 是 (但**与主板口径不严格一致**, 见下方"已知限制") |
| AdjustingConst | — | number(19,6) | NULL | 精确复权常数 | 科创板独有 | 否 |
| RatioAdjustingFactor | — | number(19,6) | NULL | 比例复权因子 | 科创板独有, 与主板 AdjustingFactor 同口径 | 否 (⚠ 应改为该字段以严格对齐主板) |
| AccuCashDivi | — | number(19,6) | NULL | 累计分红 | 科创板独有 | 否 |
| AccuBonusShareRatio | — | number(19,6) | NULL | 累计送股 | 科创板独有 | 否 |
| UpdateTime | — | date | NOT NULL | 更新时间 | — | 否 |
| InsertTime | — | date | NOT NULL | 发布时间 | — | 否 |
| JSID | — | number(19) | NOT NULL | JSID | — | 否 |

### 本地补充字段

| 列名(本地) | 类型 | 说明 | 来源 |
|---|---|---|---|
| secu_code | object (6字符) | 证券代码 (如 `600519`, `688981`) | `SecuMain.SecuCode` |
| exchange | object | 上市市场 — 主板由 `SecuMain.SecuMarket` 映射 (83→SH, 90→SZ), 科创板直接固定 `'SH'` | derive |

## 备注汇总

- **[注1]** 证券内部编码(InnerCode): 与"证券主表(SecuMain)"中的"证券内部编码(InnerCode)"关联, 得到证券的交易代码、简称等. 本地导出已 JOIN SecuMain, 不再保留 InnerCode 列, 改用 `secu_code` (= SecuCode).

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
