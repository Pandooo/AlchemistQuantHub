---
matrix_schema:
  symbol_col: secucode
  form: OV
  field_roles:
    symbol: secucode
---

# hk_eq_stock_adj_factor — 港股复权因子

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

港股股票复权因子稀疏除权日表, 来源聚源 `HK_AdjustingFactor`。仅在除权除息日产生记录, 含除净日与比例复权因子。用于推算前/后复权价格。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `HK_AdjustingFactor` (table_id=715) + `HK_SecuMain` |
| 导出脚本 | gild_export.py (key=hk_adj_factor) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港股全市场 (含 -W/-SW/-WR 等不同权后缀) |
| 时间 | 1999-05-18 ~ 2026-05-12 (仅除权日有记录) |
| 频率 | 事件触发 (非日频), 稀疏快照 |

## 3. 数据组织形式

**OTV (稀疏)** — 港股 (secucode) × 除净日 (exdate) × 比例复权因子 (ratioadjustingfactor)。非日频, 多数交易日缺行, 下游需 `merge_asof` 前向填充。

## 4. 主键与唯一性

业务主键: `(secucode, exdate)` — 37,690 行无重复。

## 5. 注意事项

1. 稀疏快照非日频, 与 A 股 `cn_eq_stock_quote_1d` 已内置日频 `adj_factor` 列不同, 港股侧需消费方自行 `merge_asof + fillna(1.0)`
2. 从未发生除权除息的港股在此表无记录, 合并时对 NaN 填充默认值 1.0
3. 仅"比例"口径 (RatioAdjustingFactor), 无 A 股科创板的"精确口径"双轨
4. `UpdateTime`/`JSID` 未导出, 无 PIT 切片能力

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 37,690 |
| 列数 | 4 |
| 覆盖股票数 | 3,076 |

## 字段定义

### `HK_AdjustingFactor` (官方 6 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | NOT NULL | ID | 主键 | 否 |
| InnerCode | (JOIN HK_SecuMain → secucode, secuabbr) | number(10) | NOT NULL | 证券内部编码 | [注1] 关联 HK_SecuMain.InnerCode 得到港股交易代码 / 简称 | 否 (转换后导出) |
| ExDate | exdate | date | NOT NULL | 除净日 | — | 是 |
| RatioAdjustingFactor | ratioadjustingfactor | float | NULL | 比例复权因子 | — | 是 |
| UpdateTime | — | date | NOT NULL | 更新时间 | 库内行更新时间, 非业务字段 | 否 |
| JSID | — | number(19) | NOT NULL | JSID | 聚源内部序号 | 否 |

### 本地补充字段 (来自 HK_SecuMain JOIN)

| 列名(本地) | 类型 | 说明 | 来源 |
|---|---|---|---|
| secucode | object (5字符) | 港股证券代码 (如 `00001`, `00700`, `89988`) | `HK_SecuMain.SecuCode` |
| secuabbr | object | 证券简称 (如 `长和`, `腾讯控股`, `阿里巴巴-WR`) | `HK_SecuMain.SecuAbbr` |

## 备注汇总

- **[注1]** 证券内部编码(InnerCode): 与"港股证券主表(HK_SecuMain)"中的"证券内部编码(InnerCode)"关联, 得到港股的交易代码、简称等. 本地导出已 JOIN HK_SecuMain, 不再保留 InnerCode 列, 改用 `secucode` (= SecuCode) + `secuabbr`.

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
